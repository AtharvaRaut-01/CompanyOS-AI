"""Synthetic snapshot preflight and offline benchmark replay integration."""
import hashlib
import json
import os
from pathlib import Path
import shutil
from unittest.mock import Mock

import pytest

from app.services import benchmark_runner as runner
from app.services.benchmark_dataset import DatasetManifest, dataset_fingerprint, load_dataset
from app.services.benchmark_embedding_snapshot import SnapshotError, SnapshotReplayProvider, SnapshotWriter
from app.services.embedding_service import GeminiEmbeddingService
from evaluation import run_benchmark as cli


PILOT = Path(__file__).resolve().parents[1] / "evaluation" / "pilot_dataset"
MODEL = "synthetic-semantic-snapshot-test"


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


def vector(value):
    result = [0.0] * 768
    result[int(hashlib.sha256(value.encode()).hexdigest()[:8], 16) % 768] = 1.0
    return result


def snapshot_fixture(tmp_path, synthetic_dataset, *, question_ids=("q01-ops-code", "q05-private-employee")):
    manifest, digest = synthetic_dataset
    dataset = load_dataset(manifest)
    config = runner.BatchConfig(dataset=manifest, expected_fingerprint=digest,
                                output=tmp_path / "unused", question_ids=question_ids)
    selected = runner.select_questions(dataset, config)
    plan = runner.build_snapshot_plan(dataset, selected, manifest, MODEL)
    path = tmp_path / "snapshot"
    writer = SnapshotWriter(path, spec=plan.spec)
    for identity, text, title in plan.documents:
        writer.add_document(identity, text=text, title=title, vector=vector(identity.input_sha256))
    for identity, text in plan.queries:
        writer.add_query(identity, text=text, vector=vector(identity.input_sha256))
    writer.finalize()
    return path, plan


def snapshot_config(tmp_path, synthetic_dataset, snapshot, **overrides):
    manifest, digest = synthetic_dataset
    options = dict(dataset=manifest, expected_fingerprint=digest, output=tmp_path / "run",
                   provider=runner.SNAPSHOT_PROVIDER, embedding_snapshot=snapshot, snapshot_model=MODEL,
                   question_ids=("q01-ops-code", "q05-private-employee"), top_k=2)
    options.update(overrides)
    return runner.BatchConfig(**options)


@pytest.mark.parametrize("options", [
    {"embedding_snapshot": None}, {"snapshot_model": None},
    {"snapshot_model": " "}, {"split": "test", "allow_held_out": True},
    {"mode": "retrieval_and_generation"}, {"live_opt_in": True},
    {"maximum_requests": 1}, {"request_interval_seconds": 0},
])
def test_snapshot_invalid_modes_rejected(synthetic_dataset, tmp_path, options):
    baseline = dict(dataset=synthetic_dataset[0], expected_fingerprint=synthetic_dataset[1],
                    output=tmp_path / "run", provider=runner.SNAPSHOT_PROVIDER,
                    embedding_snapshot=tmp_path / "snapshot", snapshot_model=MODEL)
    baseline.update(options)
    with pytest.raises(ValueError):
        runner.BatchConfig(**baseline)


def test_snapshot_cli_requires_explicit_provider_and_options(synthetic_dataset, tmp_path, monkeypatch):
    captured = []
    monkeypatch.setattr(cli, "run_batch", lambda config: captured.append(config) or "unused")
    manifest, digest = synthetic_dataset
    base = ["--dataset", str(manifest), "--expected-fingerprint", digest,
            "--output", str(tmp_path / "run")]
    assert cli.main(base) == 0
    assert captured[-1].provider == runner.PROVIDER
    assert cli.main(base + ["--provider", runner.SNAPSHOT_PROVIDER,
                            "--embedding-snapshot", str(tmp_path / "snapshot"),
                            "--snapshot-model", MODEL]) == 0
    assert captured[-1].embedding_snapshot == tmp_path / "snapshot"
    assert captured[-1].snapshot_model == MODEL
    with pytest.raises(SystemExit):
        cli.main(base + ["--embedding-snapshot", str(tmp_path / "snapshot")])


@pytest.mark.parametrize("change", ["missing", "model", "query", "corpus", "sqlite", "incomplete"])
def test_snapshot_preflight_rejects_before_docker(tmp_path, synthetic_dataset, monkeypatch, change):
    path, plan = snapshot_fixture(tmp_path, synthetic_dataset)
    config = snapshot_config(tmp_path, synthetic_dataset, path)
    if change == "missing":
        config = config.model_copy(update={"embedding_snapshot": tmp_path / "absent"})
    elif change == "model":
        config = config.model_copy(update={"snapshot_model": "different-model"})
    elif change == "query":
        config = config.model_copy(update={"question_ids": ("q01-ops-code",)})
    elif change == "corpus":
        manifest, digest = synthetic_dataset
        payload = json.loads(manifest.read_text(encoding="utf-8"))
        document = payload["documents"][0]
        document["title"] += " altered"
        payload["fingerprint"] = dataset_fingerprint(DatasetManifest.model_validate(payload))
        manifest.write_text(json.dumps(payload), encoding="utf-8")
        config = config.model_copy(update={"expected_fingerprint": payload["fingerprint"]})
    elif change == "sqlite":
        with (path / "vectors.sqlite3").open("ab") as stream:
            stream.write(b"tampered")
    else:
        metadata = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
        metadata["status"] = "incomplete"
        (path / "manifest.json").write_text(json.dumps(metadata), encoding="utf-8")
    db = Mock(side_effect=AssertionError("Docker must not start"))
    monkeypatch.setattr(runner, "disposable_database", db)
    monkeypatch.setattr(runner, "repository_metadata", Mock(side_effect=AssertionError("preflight must precede metadata")))
    with pytest.raises((SnapshotError, ValueError)):
        runner.run_batch(config)
    db.assert_not_called()
    assert not config.output.exists()


def test_snapshot_replay_is_read_only_and_detects_change(tmp_path, synthetic_dataset):
    path, plan = snapshot_fixture(tmp_path, synthetic_dataset)
    before = {name: hashlib.sha256((path / name).read_bytes()).hexdigest()
              for name in ("manifest.json", "vectors.sqlite3")}
    provider = SnapshotReplayProvider(path, spec=plan.spec)
    identity, text = plan.queries[0]
    provider.stage = "query"
    assert provider.embed_texts([text], document_title="") == [vector(identity.input_sha256)]
    provider.verify_unchanged()
    assert before == {name: hashlib.sha256((path / name).read_bytes()).hexdigest() for name in before}
    (path / "manifest.json").write_bytes((path / "manifest.json").read_bytes() + b" ")
    with pytest.raises(SnapshotError, match="changed"):
        provider.verify_unchanged()


@pytest.mark.skipif(not os.getenv("DOCUMENT_RETRIEVAL_TEST_DATABASE_URL"),
                    reason="isolated integration verification not enabled")
def test_paired_snapshot_vector_hybrid_runs_share_vectors_and_evidence(
        tmp_path, synthetic_dataset, monkeypatch):
    path, plan = snapshot_fixture(tmp_path, synthetic_dataset)
    before = {name: hashlib.sha256((path / name).read_bytes()).hexdigest()
              for name in ("manifest.json", "vectors.sqlite3")}
    monkeypatch.setattr(GeminiEmbeddingService, "_configured_client",
                        Mock(side_effect=AssertionError("network provider forbidden")))
    monkeypatch.setattr(runner, "repository_metadata",
                        lambda: {"commit": "synthetic-fixture", "tracked_dirty": False})
    calls = []
    original = SnapshotReplayProvider.embed_texts

    def recording_embed(self, texts, *, document_title):
        result = original(self, texts, document_title=document_title)
        calls.append((self.stage, tuple(texts), document_title, result))
        return result

    monkeypatch.setattr(SnapshotReplayProvider, "embed_texts", recording_embed)
    configs = [snapshot_config(tmp_path, synthetic_dataset, path, output=tmp_path / label,
                               strategy=strategy)
               for label, strategy in (("vector", "exact_pgvector_cosine"),
                                       ("hybrid", "hybrid_vector_lexical_rrf"))]
    artifacts = [json.loads(runner.run_batch(config).read_text(encoding="utf-8")) for config in configs]
    left, right = artifacts
    assert all(item["status"] == "completed" and item["counts"]["success"] == 2
               and item["counts"]["failed"] == 0 and item["disposable_database_removed"]
               for item in artifacts)
    assert before == {name: hashlib.sha256((path / name).read_bytes()).hexdigest() for name in before}
    query_calls = [item for item in calls if item[0] == "query"]
    assert len(query_calls) == 4
    assert query_calls[:2] == query_calls[2:]
    assert left["configuration"]["snapshot_replay"] == right["configuration"]["snapshot_replay"]
    assert left["configuration"]["snapshot_replay"]["external_embedding_requests"] == 0
    assert left["configuration"]["snapshot_replay"]["document_entries"] == len(plan.documents)
    assert left["configuration"]["snapshot_replay"]["query_entries"] == len(plan.queries)
    assert left["artifact_schema_version"] == right["artifact_schema_version"] == 2
    assert left["source_file_checksums"] == right["source_file_checksums"]
    assert [doc["dataset_document_id"] for doc in left["corpus"]["mapping"]] == [
        doc["dataset_document_id"] for doc in right["corpus"]["mapping"]]
    assert [row["question_id"] for row in left["results"]] == [row["question_id"] for row in right["results"]]
    assert all(row["status"] == "success" and row["strategy_id"] == artifact["configuration"]["strategy"]
               for artifact in artifacts for row in artifact["results"])
    for artifact in artifacts:
        assert artifact["configuration_fingerprint"] == runner.fingerprint(artifact["configuration"])
        assert artifact["conversation_rows"] == artifact["message_rows"] == 0
        visibility_by_document = {doc["runtime_document_id"]: doc["visibility"]
                                  for doc in artifact["corpus"]["mapping"]}
        for row in artifact["results"]:
            if row["question_id"] == "q05-private-employee":
                assert all(visibility_by_document[passage["runtime_source"]["document_id"]] != "PRIVATE"
                           for evidence in row["retrieved_evidence"] for passage in evidence["passages"])


@pytest.mark.skipif(not os.getenv("DOCUMENT_RETRIEVAL_TEST_DATABASE_URL"),
                    reason="isolated integration verification not enabled")
def test_snapshot_changed_during_run_never_yields_successful_artifact(
        tmp_path, synthetic_dataset, monkeypatch):
    path, _ = snapshot_fixture(tmp_path, synthetic_dataset)
    config = snapshot_config(tmp_path, synthetic_dataset, path)
    monkeypatch.setattr(runner, "repository_metadata", lambda: {"commit": "synthetic-fixture"})
    original = runner.execute_questions

    def mutate_after_retrieval(*args):
        rows = original(*args)
        (path / "manifest.json").write_bytes((path / "manifest.json").read_bytes() + b" ")
        return rows

    monkeypatch.setattr(runner, "execute_questions", mutate_after_retrieval)
    with pytest.raises(RuntimeError, match="benchmark_run_incomplete"):
        runner.run_batch(config)
    artifact = json.loads((config.output / "run.json").read_text(encoding="utf-8"))
    assert artifact["status"] == "incomplete"
    assert artifact["failure_class"] == "SnapshotError"
    assert artifact["results"] == []
