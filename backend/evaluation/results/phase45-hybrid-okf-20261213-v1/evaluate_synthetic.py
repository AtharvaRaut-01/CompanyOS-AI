"""Run using the offline verifier and an explicitly named new output file."""
from collections import defaultdict
from contextlib import ExitStack
import hashlib
import json
import math
import os
from pathlib import Path
import platform
from statistics import median
from time import perf_counter
from unittest.mock import patch

from sqlalchemy import event, text
from sqlalchemy.orm import Session

from app.models import User
from app.services import hybrid_okf_experiment as hybrid
from app.services.hybrid_retrieval_strategy import OrHybridRetrievalStrategy
from app.services.okf_experimental_answer import bounded_context
from app.services.okf_experimental_catalog import DevelopmentCatalog
from app.services.okf_rank_fusion import Ranking
from app.services.okf_traversal import _Run, TraversalConfig
from app.services.retrieval_contracts import RetrievalRequest
from app.services.vector_retrieval_strategy import VectorRetrievalStrategy
from test_okf_graph_postgres import graph_db
from test_okf_reference_postgres import reference_db
from test_okf_hybrid_experiment_postgres import setup_corpus

HERE = Path(__file__).resolve().parent
GOLD = Path(__file__).resolve().parents[3] / "tests/fixtures/okf_traversal_v1.json"


def metrics(ranking, gold):
    base, final = ranking.baseline.evidence, ranking.final.evidence
    relevant = set(gold["relevant_passages"])
    ids = {e.evidence_id for e in base}
    graph = {p.item.evidence.evidence_id: p.item.evidence for p in ranking.paths}
    chosen = {e.evidence_id for e in final}
    new = [e for key, e in graph.items() if key not in ids]
    hits = sum(e.text in relevant for e in final)
    return dict(baseline_count=len(base), graph_count=len(graph), unique_pool=len(ids | graph.keys()),
                new_relevant=sum(e.text in relevant for e in new), new_irrelevant=sum(e.text not in relevant for e in new),
                final_relevant=hits, final_irrelevant=len(final)-hits, graph_retained=len(chosen & graph.keys()),
                graph_displaced=len(graph.keys() - chosen), baseline_displaced=len(ids - chosen),
                duplicates=len(ids & graph.keys()), relevant_baseline_displaced=sum(
                    e.text in relevant and e.evidence_id not in chosen for e in base),
                complete_sources=set(gold["known_source_titles"]) <= {
                    e.passages[0].source.document_title for e in final if e.text in relevant},
                mrr=next((1/e.rank for e in final if e.text in relevant), 0),
                ranks=[dict(passage=e.text.rstrip(), rank=e.rank, score=e.score.value) for e in final],
                **{f"recall_at_{k}":sum(e.text in relevant for e in final[:k])/len(relevant) for k in (1,3,5)},
                **{f"precision_at_{k}":sum(e.text in relevant for e in final[:k])/k for k in (1,3,5)})


def stats(values):
    ordered = sorted(values)
    return dict(p50=median(ordered), p95=ordered[math.ceil(.95*len(ordered))-1], maximum=max(ordered))


def test_predeclared_integration(reference_db):
    engine, _ = reference_db
    gold = json.loads(GOLD.read_bytes())
    settings = json.loads((HERE/"experiment-config.json").read_bytes())
    with Session(engine) as s, s.begin():
        _, employee, cat = setup_corpus(s)
        uid = employee.id
        pg = s.scalar(text("SHOW server_version"))
    query = hybrid.OfflineQuery(gold["question"], (1.0,) + (0.0,) * 767)
    registry = DevelopmentCatalog(cat)
    cases, plans, queries = {}, {}, {}
    calls = []
    def count(conn, cursor, stmt, params, context, many):
        calls.append(1)
        if not stmt.lstrip().upper().startswith("SELECT"):
            return
        for label, marker in (("admission", "okf_graph_builds.created_at, documents.title"),
                              ("provenance", "FROM okf_concept_sources"),
                              ("reference", "FROM okf_references JOIN okf_reference_batches")):
            if marker in stmt:
                queries.setdefault(label, (stmt, params))
    event.listen(engine, "before_cursor_execute", count)
    try:
        for name in settings["ablations"]:
            reports = []
            expected = None
            base = name in ("vector", "hybrid_or")
            if base:
                cls = VectorRetrievalStrategy if name == "vector" else OrHybridRetrievalStrategy
                service = cls(query, embedding_model=query.model)
            else:
                key = name.removesuffix("_equal")
                options = {k:v for k,v in gold["cases"][key].items() if k != "expected_additional"}
                config = hybrid.ExperimentConfig(TraversalConfig(**options), 5,
                                                 "equal" if name.endswith("_equal") else "half")
                service = hybrid.HybridOkfExperiment(query, registry, experimental=True, config=config)
            for rep in range(settings["warmups"] + settings["repetitions"]):
                calls.clear()
                stages = defaultdict(float)
                def measured(fn, label):
                    def observed(*a, **kw):
                        n = len(calls)
                        start = perf_counter()
                        value = fn(*a, **kw)
                        stages[label+"_ms"] += (perf_counter()-start)*1000
                        stages[label+"_sql"] += len(calls)-n
                        if label == "graph_admission":
                            stages["materialized_concepts"] += len(a[0].nodes)
                        return value
                    return observed
                with ExitStack() as stack:
                    for cls, method, label in ((_Run, "load", "graph_admission"), (_Run, "seeds", "seed_mapping"),
                                                  (_Run,"resolve","resolution"), (hybrid,"fuse","fusion"),
                                                  (hybrid,"revalidate_expansion","traversal_recheck")):
                        stack.enter_context(patch.object(cls, method, measured(getattr(cls,method),label)))
                    with Session(engine) as s:
                        req = RetrievalRequest(query=query.query, user=s.get(User,uid), top_k=5)
                        calls.clear()
                        start = perf_counter()
                        selection = service.retrieve(s, request=req)
                        elapsed = (perf_counter()-start)*1000
                        if base:
                            ranks = Ranking(selection, selection)
                            passes, baseline_ms, state = [], elapsed, "baseline"
                        else:
                            ranks = selection.ranking
                            passes, baseline_ms, state = selection.work["passes"],selection.work["baseline_ms"],selection.state
                            assert state in ("expanded","empty")
                        count_sql = len(calls)
                    read_tx_ms = (perf_counter()-start)*1000
                # Measure the next use boundary separately from retrieval.
                with Session(engine) as s:
                    req = RetrievalRequest(query=query.query, user=s.get(User, uid), top_k=5)
                    calls.clear()
                    now = perf_counter()
                    if base:
                        checked = service.retrieve(s, request=req)
                        ready = Ranking(checked, checked)
                    else:
                        ready = service.refresh(s, request=req, previous=selection).ranking
                    refresh_ms = (perf_counter()-now)*1000
                    assert ready == ranks
                    now = perf_counter()
                    supplied, prompt, size = bounded_context(ready)
                    context_ms = (perf_counter()-now)*1000
                    assert all(any(item.source_id == a.chunk_id and item.text == src.text[a.start:a.end]
                                   and src.visibility == "COMPANY" for src in cat for a in src.chunks)
                               for item in prompt)
                    stages["context_revalidation_sql"] = len(calls)
                    stages["context_revalidation_ms"] = refresh_ms
                result = metrics(ranks, gold)
                assert expected is None or result == expected
                expected = result
                if rep < settings["warmups"]:
                    continue
                reports.append(dict(total_retrieval_ms=elapsed,baseline_ms=baseline_ms,context_ms=context_ms,
                    transaction_ms=read_tx_ms, catalog_ms=sum(p["catalog_ms"] for p in passes),
                    traversal_ms=sum(p["traversal_ms"] for p in passes),
                    dependency_revalidation_ms=sum(p["pass_ms"] for p in passes[1:]),
                    sql=count_sql, catalog_reconstructions=len(passes), expansions=len(passes),
                    examined_edges=sum(p["examined_edges"] for p in passes),
                    peak_frontier=max((max(p["frontier_sizes"]) for p in passes),default=0),
                    returned_graph_chunks=len(ranks.paths),supplied_chunks=len(supplied),
                    context_characters=size, budget_exhaustion=int(state=="budget_exhausted"),
                    fallback=int(state not in ("baseline","expanded","empty")), **stages))
            cases[name]=dict(ranking=expected, operations={k:stats([s[k] for s in reports]) for k in reports[0]},
                             observations=reports)
        with Session(engine) as s:
            for key,(stmt,params) in queries.items():
                plan=s.connection().exec_driver_sql("EXPLAIN (FORMAT JSON) "+stmt,params).scalar()[0]["Plan"]
                def nodes(p):
                    yield {k:p[k] for k in ("Node Type","Relation Name","Index Name","Plan Rows") if k in p}
                    for child in p.get("Plans",[]):yield from nodes(child)
                plans[key]=list(nodes(plan))
    finally:
        event.remove(engine,"before_cursor_execute",count)
    assert set(plans)=={"admission","provenance","reference"}
    output=dict(scope="Synthetic ranking integration, offline fixed vectors",gold_sha256=hashlib.sha256(GOLD.read_bytes()).hexdigest(),
                warmups=settings["warmups"],repetitions=settings["repetitions"],documents=len(cat),
                chunks=sum(len(s.chunks) for s in cat),questions=1,postgres=pg,host=platform.system(),
                architecture=platform.machine(),logical_cpus=os.cpu_count(),python=platform.python_version(),
                p95="nearest rank",cases=cases,plans=plans)
    with Path(os.environ["PHASE45_RESULT"]).open("x",encoding="utf-8") as f:
        json.dump(output,f,indent=2,allow_nan=False)
        f.write("\n")
