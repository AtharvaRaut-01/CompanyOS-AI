"""Real vector, OR lexical, published graph and original-passage integration."""
from dataclasses import replace
from uuid import UUID

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import DocumentChunk
from app.services.hybrid_okf_experiment import ExperimentConfig, HybridOkfExperiment, OfflineQuery
from app.services.okf_experimental_catalog import DevelopmentCatalog
from app.services.okf_traversal import TraversalConfig
from app.services.retrieval_contracts import RetrievalRequest
from test_okf_graph_postgres import graph_db
from test_okf_reference_postgres import reference_db
from test_okf_traversal_postgres import fixture, reader


def setup_corpus(s, visibility="COMPANY"):
    admin, cat = fixture(s, visibility)
    # Fixed artificial cosine order for exercising rank fusion. No model work.
    preferred = [cat[0].chunks[i] for i in (0, 1, 3, 5)] + [cat[1].chunks[0]]
    rest = [a for source in cat for a in source.chunks if a not in preferred]
    for i, anchor in enumerate(preferred + rest):
        s.get(DocumentChunk, UUID(anchor.chunk_id)).embedding = [1.0, i / 10] + [0.0] * 766
    employee = reader(s, "employee")
    s.flush()
    return admin, employee, cat


def strategy(cat, *, depth=1, contains="none", references="outgoing", seed_passages=1,
             weight="equal", **limits):
    query = OfflineQuery("Alpha", (1.0,) + (0.0,) * 767)
    config = ExperimentConfig(TraversalConfig(depth=depth, contains=contains, references=references,
                                              **limits), seed_passages, weight)
    return HybridOkfExperiment(query, DevelopmentCatalog(cat) if cat is not None else None,
                               experimental=True, config=config)


def request(user):
    return RetrievalRequest(query="Alpha", user=user, top_k=5)


@pytest.mark.parametrize("depth,contains,refs", [
    (1, "none", "outgoing"), (2, "none", "outgoing"), (1, "outgoing", "none"),
    (2, "outgoing", "none"), (1, "outgoing", "outgoing"), (2, "outgoing", "outgoing"),
    (1, "none", "incoming"), (2, "both", "both"),
])
def test_real_ranked_expansion(reference_db, depth, contains, refs):
    with Session(reference_db[0]) as s, s.begin():
        _, u, cat = setup_corpus(s)
        exp = strategy(cat, depth=depth, contains=contains, references=refs)
        result = exp.retrieve(s, request=request(u))
        assert result.state == "expanded", result.state
        base, final = result.ranking.baseline, result.ranking.final
        assert base.strategy_id == "hybrid_vector_lexical_or_rrf_v1"
        assert len(final.evidence) == len({e.evidence_id for e in final.evidence}) == 5
        assert result.ranking.paths and all(p.builds for p in result.ranking.paths)
        assert all(len(p.directions) == len(p.item.path.edge_ids) for p in result.ranking.paths)
        assert len(result.work["passes"]) == 2
        assert exp.refresh(s, request=request(u), previous=result).ranking == result.ranking


@pytest.mark.parametrize("case", ["disabled", "catalog", "max_documents", "max_queries", "no_edges"])
def test_graph_fallback_is_exact_control(reference_db, case):
    with Session(reference_db[0]) as s, s.begin():
        _, u, cat = setup_corpus(s)
        opts = {"disabled": {"enabled": False}, "max_documents": {"max_documents": 1},
                "max_queries": {"max_queries": 1}, "no_edges": {"references": "none"}}
        exp = strategy(None if case == "catalog" else cat, **opts.get(case, {}))
        result = exp.retrieve(s, request=request(u))
        assert result.ranking.final is result.ranking.baseline
        assert result.ranking.paths == result.ranking.origins == ()
        assert result.ranking.final == exp._baseline.retrieve(s, request=request(u))
        assert s.scalar(text("SELECT 1")) == 1


def test_clean_transaction_and_no_implicit_commit(reference_db):
    with Session(reference_db[0]) as s:
        _, u, cat = setup_corpus(s)
        exp = strategy(cat)
        exp.retrieve(s, request=request(u))
        u.name = "Pending"
        with pytest.raises(ValueError):
            exp.retrieve(s, request=request(u))
        assert u in s.dirty
        s.rollback()
        assert s.scalar(select(DocumentChunk.id).limit(1)) is None
