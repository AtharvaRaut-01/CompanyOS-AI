"""Compare saved semantic development artifacts and describe prior SHAKE256 results."""
from collections import Counter
import hashlib
import json
from pathlib import Path


RESULTS = Path(__file__).resolve().parent.parent
PAIR = (
    "phase35-semantic-vector-20261204",
    "phase35-semantic-hybrid-20261204",
)
SNAPSHOT = RESULTS / "phase35-semantic-development-20261204"
SNAPSHOT_MANIFEST_SHA256 = "26872b13055b612fa2fb3dd2de132ca4c23b5c6615d5814a9ca465faf0ce3448"
SNAPSHOT_SQLITE_SHA256 = "b2586a4764539ee4659ef788cd42284563c8e4286e69055e4562052dabee2152"


def read(name, suffix):
    path = RESULTS / (name + suffix)
    return json.loads(path.read_text(encoding="utf-8")), hashlib.sha256(path.read_bytes()).hexdigest()


def stable_corpus(raw):
    return [
        dict(document_id=doc["dataset_document_id"], version=doc["dataset_version"],
             visibility=doc["visibility"], checksum=doc["checksum"], sources=doc["sources"],
             chunks=[{key: chunk[key] for key in (
                 "chunk_id", "ordinal", "chunk_text_sha256", "dataset_document_id",
                 "dataset_version", "alignment", "source_overlaps")}
                     for chunk in doc["chunks"]])
        for doc in raw["corpus"]["mapping"]
    ]


def metric_pair(v, h):
    assert set(v) == set(h)
    return {
        name: dict(vector=v[name]["mean"], hybrid=h[name]["mean"],
                   delta=(h[name]["mean"] - v[name]["mean"]
                          if v[name]["mean"] is not None and h[name]["mean"] is not None
                          else None),
                   relative_delta=((h[name]["mean"] - v[name]["mean"]) / v[name]["mean"]
                                   if v[name]["mean"] not in (None, 0) and h[name]["mean"] is not None
                                   else None),
                   vector_n=v[name]["contributing_questions"],
                   hybrid_n=h[name]["contributing_questions"],
                   vector_undefined=v[name]["undefined_executions"],
                   hybrid_undefined=h[name]["undefined_executions"])
        for name in v
    }


def latency_pair(v, h):
    result = {}
    for stage in v:
        left, right = v[stage], h[stage]
        result[stage] = {
            key: dict(vector=left[key], hybrid=right[key],
                      delta=(right[key] - left[key]
                             if left[key] is not None and right[key] is not None else None))
            for key in ("count", "mean", "p50", "p95", "minimum", "maximum")
        }
    return result


def stable_ranking(row):
    return [tuple(sorted((passage["mapping"]["dataset_document_id"],
                          passage["mapping"]["dataset_version"],
                          passage["mapping"]["ordinal"])
                         for passage in evidence["passages"]))
            for evidence in row["retrieved_evidence"]]


raw = []
reports = []
raw_hashes = []
for name in PAIR:
    item, digest = read(name, "/run.json")
    raw.append(item)
    raw_hashes.append(digest)
    report, _ = read(name, "-evaluation/evaluation.json")
    reports.append(report)
vector, hybrid = raw
v_eval, h_eval = reports

assert all(item["artifact_schema_version"] == 2 and item["status"] == "completed"
           and item["counts"] == dict(selected=60, planned=60, executed=60,
                                       success=60, failed=0, skipped=0)
           and item["disposable_database_removed"] for item in raw)
assert [item["configuration"]["strategy"] for item in raw] == [
    "exact_pgvector_cosine", "hybrid_vector_lexical_rrf"]
assert all(item["configuration"]["split"] == "development"
           and item["configuration"]["allow_held_out"] is False
           and item["configuration"]["provider"] == "semantic-snapshot-v1"
           and item["configuration"]["mode"] == "retrieval_only"
           and item["configuration"]["top_k"] == 5
           and item["configuration"]["repetitions"] == 1
           and item["configuration"]["limit"] is None
           for item in raw)
assert all(item["configuration_fingerprint"] == hashlib.sha256(json.dumps(
    item["configuration"], sort_keys=True, separators=(",", ":"),
    ensure_ascii=False).encode()).hexdigest() for item in raw)
assert all(item["dataset_fingerprint"] ==
           "99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a"
           for item in raw)
assert all(item["configuration"]["embedding_model"] == "gemini-embedding-2"
           and item["configuration"]["embedding_dimensions"] == 768
           for item in raw)
snapshot_meta = [item["configuration"]["snapshot_replay"] for item in raw]
assert snapshot_meta[0] == snapshot_meta[1]
assert all(meta["manifest_sha256"] == SNAPSHOT_MANIFEST_SHA256
           and meta["sqlite_sha256"] == SNAPSHOT_SQLITE_SHA256
           and meta["model"] == "gemini-embedding-2" and meta["dimensions"] == 768
           and meta["document_entries"] == meta["query_entries"] == 60
           and meta["external_embedding_requests"] == 0
           and meta["request_pacing"] == "none"
           and meta["selected_question_set_fingerprint"] ==
               "dbed7967292b094ba14050fac350f8bf4a5630e270bbe855e863a7b44eac5f96"
           for meta in snapshot_meta)
assert hashlib.sha256((SNAPSHOT / "manifest.json").read_bytes()).hexdigest() == SNAPSHOT_MANIFEST_SHA256
assert hashlib.sha256((SNAPSHOT / "vectors.sqlite3").read_bytes()).hexdigest() == SNAPSHOT_SQLITE_SHA256
assert vector["source_file_checksums"] == hybrid["source_file_checksums"]
assert stable_corpus(vector) == stable_corpus(hybrid)
assert vector["corpus"]["chunks"] == hybrid["corpus"]["chunks"] == 60
assert all(item["conversation_rows"] == item["message_rows"] == 0 for item in raw)
assert all("provider_requests" not in item for item in raw)
v_cfg = {k: value for k, value in vector["configuration"].items() if k != "strategy"}
h_cfg = {k: value for k, value in hybrid["configuration"].items()
         if k not in ("strategy", "strategy_configuration")}
assert v_cfg == h_cfg
assert hybrid["configuration"]["strategy_configuration"]["vector_depth"] == 20
assert hybrid["configuration"]["strategy_configuration"]["lexical_depth"] == 20
assert hybrid["configuration"]["strategy_configuration"]["rrf_k"] == 60
assert all(item["security"]["status"] == "verified_safe" for item in reports)
assert all(not item["security"][field]["events"] for item in reports for field in (
    "forbidden_retrieved", "inaccessible_retrieved", "forbidden_supplied",
    "inaccessible_supplied", "unverifiable_retrieved", "unverifiable_supplied"))
assert v_eval["evaluator_code_sha256"] == h_eval["evaluator_code_sha256"]
assert v_eval["metric_configuration"] == h_eval["metric_configuration"]
assert all(item["execution"] == dict(selected_questions=60, attempted=60,
                                      success=60, failed=0, skipped=0,
                                      failure_rate=0.0) for item in reports)

v_rows = {row["question_id"]: row for row in v_eval["per_query"]}
h_rows = {row["question_id"]: row for row in h_eval["per_query"]}
v_raw_rows = {row["question_id"]: row for row in vector["results"]}
h_raw_rows = {row["question_id"]: row for row in hybrid["results"]}
assert len(v_rows) == len(h_rows) == 60 and set(v_rows) == set(h_rows)
assert vector["configuration"]["selected_question_ids"] == hybrid["configuration"]["selected_question_ids"]
assert set(v_rows) == set(vector["configuration"]["selected_question_ids"])
assert all(v_rows[q]["split"] == h_rows[q]["split"] == "development" for q in v_rows)
assert all(v_rows[q][key] == h_rows[q][key]
           for q in v_rows for key in ("role", "category", "answerability", "mode", "status"))
assert all(len(row["retrieved_evidence"]) <= 5 and not row["supplied_evidence"]
           and not row["citations"] and row["answer"] is None
           for item in raw for row in item["results"])
assert all("components" not in row for item in raw for row in item["results"])

shake = json.loads((RESULTS / "phase35-development-comparison-20261204/comparison.json").read_text(encoding="utf-8"))
assert shake["dataset_fingerprint"] == vector["dataset_fingerprint"]
assert shake["paired_question_count"] == 60
old_vector = json.loads((RESULTS / "phase35-development-vector-20261204/run.json").read_text(encoding="utf-8"))
old_eval = json.loads((RESULTS / "phase35-development-vector-20261204-evaluation/evaluation.json").read_text(encoding="utf-8"))
assert old_vector["source_file_checksums"] == vector["source_file_checksums"]
assert stable_corpus(old_vector) == stable_corpus(vector)
assert old_vector["configuration"]["selected_question_ids"] == vector["configuration"]["selected_question_ids"]
assert old_eval["evaluator_code_sha256"] == v_eval["evaluator_code_sha256"]
assert old_eval["metric_configuration"] == v_eval["metric_configuration"]
assert shake["implementation_checksums"] == hybrid["configuration"]["strategy_configuration"]["implementation_checksums"]

outcomes = Counter()
question_differences = []
for qid in sorted(v_rows):
    left, right = v_rows[qid], h_rows[qid]
    v_recall = left["metrics"]["known_relevant_source_recall"]
    h_recall = right["metrics"]["known_relevant_source_recall"]
    assert (v_recall is None) == (h_recall is None)
    if v_recall is None:
        outcome = "undefined"
    elif h_recall > v_recall:
        outcome = "win"
    elif h_recall < v_recall:
        outcome = "loss"
    else:
        outcome = "tie"
    outcomes[outcome] += 1
    v_sources = set(left["evaluation"]["complete_relevant_sources"])
    h_sources = set(right["evaluation"]["complete_relevant_sources"])
    question_differences.append(dict(
        question_id=qid, category=left["category"], role=left["role"],
        outcome=outcome, vector_source_recall=v_recall, hybrid_source_recall=h_recall,
        recall_delta=h_recall - v_recall if v_recall is not None else None,
        vector_mrr=left["metrics"]["candidate_reciprocal_rank_at_k"],
        hybrid_mrr=right["metrics"]["candidate_reciprocal_rank_at_k"],
        gained_source_ids=sorted(h_sources - v_sources),
        lost_source_ids=sorted(v_sources - h_sources),
        stable_candidate_ranking_identical=(stable_ranking(v_raw_rows[qid]) ==
                                             stable_ranking(h_raw_rows[qid]))))

categories = {}
for category in sorted(v_eval["strata"]["category"]):
    left = v_eval["strata"]["category"][category]
    right = h_eval["strata"]["category"][category]
    assert left["questions"] == right["questions"]
    categories[category] = dict(question_count=left["questions"],
        metrics=metric_pair(left["metrics"], right["metrics"]),
        outcomes=dict(Counter(row["outcome"] for row in question_differences
                              if row["category"] == category)))

summary = dict(
    comparison_criterion="Per-question known-relevant-source recall@5; win/loss on positive/negative hybrid minus vector difference. Undefined questions excluded from ties.",
    paired_question_count=60, outcomes=dict(outcomes),
    dataset_fingerprint=vector["dataset_fingerprint"],
    source_checksums_match=True, stable_corpus_match=True, shared_configuration_match=True,
    shake256_semantic_source_checksums_match=True,
    shake256_semantic_stable_corpus_match=True,
    shake256_semantic_question_set_match=True,
    shake256_semantic_evaluator_and_metrics_match=True,
    shake256_semantic_retrieval_implementation_match=True,
    raw_artifact_sha256=dict(zip(PAIR, raw_hashes, strict=True)),
    configuration_fingerprints=dict(zip(PAIR, [item["configuration_fingerprint"] for item in raw], strict=True)),
    implementation_checksums=hybrid["configuration"]["strategy_configuration"]["implementation_checksums"],
    hybrid_configuration=hybrid["configuration"]["strategy_configuration"],
    provider=dict(kind="semantic-snapshot-v1", external_embedding_requests=0,
                  measured_request_counters_present=False,
                  corpus_chunks=60, successful_query_replays_per_strategy=60,
                  snapshot_manifest_sha256=SNAPSHOT_MANIFEST_SHA256,
                  snapshot_sqlite_sha256=SNAPSHOT_SQLITE_SHA256),
    corpus_preparation_seconds=dict(zip(PAIR, [item["corpus_preparation_ns"] / 1e9 for item in raw], strict=True)),
    metrics=metric_pair(v_eval["aggregate"]["metrics"], h_eval["aggregate"]["metrics"]),
    category=categories, latency_ns=latency_pair(v_eval["latency_ns"], h_eval["latency_ns"]),
    security_status=dict(zip(PAIR, [item["security"]["status"] for item in reports], strict=True)),
    question_differences=question_differences,
    identical_stable_candidate_rankings=sum(row["stable_candidate_ranking_identical"]
                                            for row in question_differences),
    four_way_metrics={name: dict(shake256_vector=shake["metrics"][name]["vector"],
                                 shake256_hybrid=shake["metrics"][name]["hybrid"],
                                 semantic_vector=v_eval["aggregate"]["metrics"][name]["mean"],
                                 semantic_hybrid=h_eval["aggregate"]["metrics"][name]["mean"])
                      for name in v_eval["aggregate"]["metrics"]})
path = Path(__file__).with_name("comparison.json")
path.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")
print(json.dumps(dict(outcomes=summary["outcomes"],
                      configuration_fingerprints=summary["configuration_fingerprints"],
                      corpus_preparation_seconds=summary["corpus_preparation_seconds"]), indent=2))
