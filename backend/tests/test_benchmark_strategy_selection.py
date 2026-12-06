"""Offline strategy wiring over a fictional, disposable benchmark fixture."""
import hashlib
import json
import os
from pathlib import Path
import shutil
from unittest.mock import Mock

import pytest

from app.services import benchmark_runner as runner
from app.services.benchmark_dataset import DatasetManifest, dataset_fingerprint
from app.services.hybrid_retrieval_strategy import HybridRetrievalStrategy
from app.services.vector_retrieval_strategy import VectorRetrievalStrategy
from evaluation import run_benchmark as cli


PILOT = Path(__file__).resolve().parents[1] / "evaluation" / "pilot_dataset"


@pytest.fixture
def synthetic_dataset(tmp_path):
    target = tmp_path / "fixture"
    shutil.copytree(PILOT, target)
    manifest = target / "manifest.json"
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    for document in payload["documents"]:
        if "inline_content" in document:
            content = document.pop("inline_content")
            relative = f"corpus/{document['document_id']}.txt"
            (target / relative).write_text(content, encoding="utf-8")
            document["path"] = relative
            payload["source_file_checksums"][relative] = hashlib.sha256(content.encode()).hexdigest()
    payload["fingerprint"] = dataset_fingerprint(DatasetManifest.model_validate(payload))
    manifest.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return manifest, payload["fingerprint"]


def test_default_and_explicit_strategy_construction(synthetic_dataset, tmp_path):
    dataset, digest = synthetic_dataset
    base = dict(dataset=dataset, expected_fingerprint=digest, output=tmp_path / "runs" / "one")
    default = runner.BatchConfig(**base)
    hybrid = runner.BatchConfig(**base, strategy=HybridRetrievalStrategy.strategy_id,
                                hybrid_vector_depth=3, hybrid_lexical_depth=4, hybrid_rrf_k=31)
    provider = Mock()
    vector_strategy = runner.benchmark_strategy(default, provider, "offline-model")
    hybrid_strategy = runner.benchmark_strategy(hybrid, provider, "offline-model")
    assert default.strategy == vector_strategy.strategy_id == "exact_pgvector_cosine"
    assert isinstance(vector_strategy, VectorRetrievalStrategy)
    assert isinstance(hybrid_strategy, HybridRetrievalStrategy)
    assert hybrid_strategy.embedding_model == vector_strategy.embedding_model == "offline-model"
    assert hybrid_strategy.vector.embedding_service is provider
    assert hybrid_strategy.config.vector_depth == 3
    assert hybrid_strategy.config.lexical_depth == 4
    assert hybrid_strategy.config.k == 31


@pytest.mark.parametrize("options", [
    {"strategy": "unknown"}, {"hybrid_vector_depth": 20},
    {"strategy": "hybrid_vector_lexical_rrf", "hybrid_vector_depth": 0},
    {"strategy": "hybrid_vector_lexical_rrf", "hybrid_lexical_depth": 101},
    {"strategy": "hybrid_vector_lexical_rrf", "hybrid_rrf_k": 0},
])
def test_invalid_selection_and_configuration_fail_before_execution(synthetic_dataset, tmp_path, options):
    dataset, digest = synthetic_dataset
    with pytest.raises(ValueError):
        runner.BatchConfig(dataset=dataset, expected_fingerprint=digest,
                           output=tmp_path / "run", **options)


def test_cli_default_explicit_selection_and_invalid_identifier(synthetic_dataset, tmp_path, monkeypatch):
    dataset, digest = synthetic_dataset
    selected = []
    monkeypatch.setattr(cli, "run_batch", lambda config: selected.append(config) or "unused")
    base = ["--dataset", str(dataset), "--expected-fingerprint", digest,
            "--output", str(tmp_path / "run")]
    assert cli.main(base) == 0
    assert selected[-1].strategy == "exact_pgvector_cosine"
    assert cli.main(base + ["--strategy", "hybrid_vector_lexical_rrf",
                            "--hybrid-vector-depth", "7", "--hybrid-lexical-depth", "8",
                            "--hybrid-rrf-k", "45"]) == 0
    assert (selected[-1].hybrid_vector_depth, selected[-1].hybrid_lexical_depth,
            selected[-1].hybrid_rrf_k) == (7, 8, 45)
    with pytest.raises(SystemExit) as rejected:
        cli.main(base + ["--strategy", "unknown"])
    assert rejected.value.code == 2 and len(selected) == 2


@pytest.mark.skipif(not os.getenv("DOCUMENT_RETRIEVAL_TEST_DATABASE_URL"),
                    reason="isolated integration verification not enabled")
def test_synthetic_vector_and_hybrid_runs_share_settings_and_artifact_schema(
        synthetic_dataset, tmp_path, monkeypatch):
    from app.services.embedding_service import GeminiEmbeddingService

    monkeypatch.setattr(GeminiEmbeddingService, "_configured_client",
                        Mock(side_effect=AssertionError("live provider forbidden")))
    monkeypatch.setattr(runner, "repository_metadata",
                        lambda: {"commit": "synthetic-fixture", "tracked_dirty": False})
    dataset, digest = synthetic_dataset
    common = dict(dataset=dataset, expected_fingerprint=digest, top_k=1,
                  question_ids=("q05-private-employee",), provider="shake256-offline-v1")
    vector = runner.BatchConfig(**common, output=tmp_path / "vector")
    hybrid = runner.BatchConfig(**common, output=tmp_path / "hybrid",
                                strategy="hybrid_vector_lexical_rrf")
    artifacts = [json.loads(runner.run_batch(config).read_text(encoding="utf-8"))
                 for config in (vector, hybrid)]
    left, right = artifacts
    assert all(a["status"] == "completed" and a["counts"]["success"] == 1
               and a["disposable_database_removed"] for a in artifacts)
    assert all(a["conversation_rows"] == a["message_rows"] == 0 for a in artifacts)
    assert left["dataset_fingerprint"] == right["dataset_fingerprint"] == digest
    assert left["artifact_schema_version"] == right["artifact_schema_version"] == 2
    assert left["source_file_checksums"] == right["source_file_checksums"]
    for vector_document, hybrid_document in zip(left["corpus"]["mapping"],
                                                 right["corpus"]["mapping"], strict=True):
        assert vector_document["dataset_document_id"] == hybrid_document["dataset_document_id"]
        assert vector_document["dataset_version"] == hybrid_document["dataset_version"]
        assert vector_document["sources"] == hybrid_document["sources"]
        assert [c["chunk_id"] for c in vector_document["chunks"]] == [
            c["chunk_id"] for c in hybrid_document["chunks"]]
    assert set(left["results"][0]) == set(right["results"][0])
    shared_left = {k: v for k, v in left["configuration"].items() if k != "strategy"}
    shared_right = {k: v for k, v in right["configuration"].items()
                    if k not in ("strategy", "strategy_configuration")}
    assert shared_left == shared_right
    assert "strategy_configuration" not in left["configuration"]
    strategy_config = right["configuration"]["strategy_configuration"]
    checksums = strategy_config.pop("implementation_checksums")
    assert checksums == {name: hashlib.sha256((Path(runner.__file__).parent / name).read_bytes()).hexdigest()
                         for name in runner.HYBRID_IMPLEMENTATION_FILES}
    assert strategy_config == {
        "lexical_query_mode": "english_plainto_tsquery_and",
        "vector_depth": 20, "lexical_depth": 20,
        "effective_vector_depth": 20, "effective_lexical_depth": 20,
        "rrf_k": 60, "weights": {"vector": 1, "lexical": 1}}
    strategy_config["implementation_checksums"] = checksums
    assert left["configuration_fingerprint"] != right["configuration_fingerprint"]
    for artifact in artifacts:
        assert artifact["configuration_fingerprint"] == runner.fingerprint(artifact["configuration"])
        row = artifact["results"][0]
        assert row["strategy_id"] == artifact["configuration"]["strategy"]
        assert len(row["retrieved_evidence"]) <= 1
        assert "components" not in json.dumps(row)
        for item in row["retrieved_evidence"]:
            for passage in item["passages"]:
                source = passage["runtime_source"]
                mapping = passage["mapping"]
                assert mapping["runtime_document_id"] == source["document_id"]
                assert mapping["runtime_version_id"] == source["document_version_id"]
                documents = {d["runtime_document_id"]: d for d in artifact["corpus"]["mapping"]}
                assert documents[source["document_id"]]["visibility"] == "COMPANY"
