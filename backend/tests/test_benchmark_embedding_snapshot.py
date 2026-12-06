"""Synthetic-only storage and replay tests; no dataset or provider access."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sqlite3
from unittest.mock import Mock

import pytest

from app.services.benchmark_embedding_snapshot import (
    DocumentSnapshotInput, QuerySnapshotInput, SnapshotError,
    SnapshotReplayProvider, SnapshotSpec, SnapshotWriter,
)
from app.services.benchmark_embedding_cache import (
    canonical, embedding_config, embedding_config_from_hash,
)
from app.services.embedding_service import GeminiEmbeddingService


MODEL = "synthetic-model-for-storage-tests"


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def vector(position):
    result = [0.0] * 768
    result[position] = 1.0
    return result


def test_reconstructed_cache_configuration_matches_existing_key_contract():
    for stage, title in (("document", "Policy Title"), ("query", "")):
        original = embedding_config("same text", title, MODEL, stage)
        assert embedding_config_from_hash(original["input_sha256"], MODEL, stage) == original


@pytest.fixture
def plan():
    document = DocumentSnapshotInput.from_text("doc-a", "1", 0, "same text", "", MODEL)
    query = QuerySnapshotInput.from_text("dev-q1", "same text", MODEL)
    spec = SnapshotSpec(dataset_fingerprint=digest("dataset"),
                        corpus_fingerprint=digest("corpus"), embedding_model=MODEL,
                        documents=(document,), queries=(query,),
                        implementation_fingerprints={"embedding_service.py": digest("code")})
    return spec, document, query


def make_snapshot(tmp_path, plan):
    spec, document, query = plan
    path = tmp_path / "snapshot"
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = SnapshotWriter(path, spec=spec)
    writer.add_document(document, text="same text", title="", vector=vector(0))
    writer.add_query(query, text="same text", vector=vector(1))
    writer.finalize()
    return path


def update_manifest(path, change):
    manifest_path = path / "manifest.json"
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    change(payload)
    manifest_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def test_round_trip_identity_binding_namespaces_and_copies(tmp_path, plan):
    path = make_snapshot(tmp_path, plan)
    spec, _, _ = plan
    assert b"same text" not in (path / "manifest.json").read_bytes()
    with pytest.raises(TypeError):
        spec.implementation_fingerprints["new.py"] = digest("new")
    replay = SnapshotReplayProvider(path, spec=spec)
    assert replay.document_count == replay.query_count == 1
    assert len(replay.manifest_sha256) == len(replay.sqlite_sha256) == 64
    assert replay.count_tokens("two words") == 2
    doc = replay.embed_texts(["same text"], document_title="")[0]
    assert doc == vector(0)
    doc[0] = 0.0
    assert replay.embed_texts(["same text"], document_title="")[0] == vector(0)
    replay.stage = "query"
    assert replay.embed_texts(["same text"], document_title="")[0] == vector(1)
    with pytest.raises(SnapshotError, match="request"):
        replay.embed_texts(["same text"], document_title="not empty")
    with pytest.raises(SnapshotError, match="stage"):
        replay.stage = "other"


def test_missing_input_and_no_partial_batch_result(tmp_path, plan):
    replay = SnapshotReplayProvider(make_snapshot(tmp_path, plan), spec=plan[0])
    with pytest.raises(SnapshotError, match="missing"):
        replay.embed_texts(["same text", "missing text"], document_title="")
    replay.stage = "query"
    with pytest.raises(SnapshotError, match="missing"):
        replay.embed_texts(["missing text"], document_title="")


def test_exact_input_and_expected_identity_hashes(tmp_path, plan):
    spec, document, query = plan
    writer = SnapshotWriter(tmp_path / "new", spec=spec)
    with pytest.raises(SnapshotError, match="hash mismatch"):
        writer.add_document(document, text="altered", title="", vector=vector(0))
    with pytest.raises(SnapshotError, match="hash mismatch"):
        writer.add_query(query, text="altered", vector=vector(1))
    path = make_snapshot(tmp_path / "finished", plan)
    other = replace(spec, queries=(QuerySnapshotInput.from_text(
        "dev-q1", "different text", MODEL),))
    with pytest.raises(SnapshotError, match="identity mismatch"):
        SnapshotReplayProvider(path, spec=other)
    with pytest.raises(SnapshotError, match="identity"):
        QuerySnapshotInput.from_text("raw query words", "same text", MODEL)
    with pytest.raises(SnapshotError, match="specification"):
        replace(spec, split="test")


def test_document_title_is_part_of_exact_input_and_existing_output_is_refused(tmp_path, plan):
    spec, _, query = plan
    document = DocumentSnapshotInput.from_text("doc-a", "1", 0,
                                                "same text", "Policy Title", MODEL)
    titled = replace(spec, documents=(document,))
    path = tmp_path / "titled"
    writer = SnapshotWriter(path, spec=titled)
    with pytest.raises(FileExistsError):
        SnapshotWriter(path, spec=titled)
    with pytest.raises(SnapshotError, match="hash mismatch"):
        writer.add_document(document, text="same text", title="Different Title",
                            vector=vector(0))
    writer.add_document(document, text="same text", title="Policy Title",
                        vector=vector(0))
    writer.add_query(query, text="same text", vector=vector(1))
    writer.finalize()
    replay = SnapshotReplayProvider(path, spec=titled)
    assert replay.embed_texts(["same text"], document_title="Policy Title") == [vector(0)]
    with pytest.raises(SnapshotError, match="missing"):
        replay.embed_texts(["same text"], document_title="Other Title")


def test_model_dimension_and_code_compatibility(tmp_path, plan):
    path = make_snapshot(tmp_path, plan)
    spec = plan[0]
    with pytest.raises(SnapshotError, match="configuration"):
        SnapshotReplayProvider(path, spec=replace(spec, embedding_model="other-model"))
    with pytest.raises(SnapshotError, match="configuration"):
        SnapshotReplayProvider(path, spec=replace(
            spec, implementation_fingerprints={"embedding_service.py": digest("other-code")}))
    update_manifest(path, lambda value: value["embedding"].__setitem__("dimensions", 384))
    with pytest.raises(SnapshotError, match="configuration"):
        SnapshotReplayProvider(path, spec=spec)


@pytest.mark.parametrize("invalid", [
    [0.0] * 768,
    [1.0] * 767,
    [float("nan")] + [0.0] * 767,
    [float("inf")] + [0.0] * 767,
    [True] + [0.0] * 767,
])
def test_invalid_vectors_are_rejected_before_storage(tmp_path, plan, invalid):
    writer = SnapshotWriter(tmp_path / "invalid", spec=plan[0])
    with pytest.raises(SnapshotError, match="invalid snapshot vector"):
        writer.add_document(plan[1], text="same text", title="", vector=invalid)
    with pytest.raises(SnapshotError, match="incomplete"):
        writer.finalize()


def test_vector_checksum_and_sqlite_file_checksum(tmp_path, plan):
    path = make_snapshot(tmp_path, plan)
    spec = plan[0]
    update_manifest(path, lambda value: value["documents"][0].__setitem__(
        "vector_sha256", digest("wrong vector")))
    with pytest.raises(SnapshotError, match="vector checksum"):
        SnapshotReplayProvider(path, spec=spec)
    path2 = make_snapshot(tmp_path / "second", plan)
    with (path2 / "vectors.sqlite3").open("ab") as stream:
        stream.write(b"tamper")
    with pytest.raises(SnapshotError, match="SQLite checksum"):
        SnapshotReplayProvider(path2, spec=spec)


def test_corrupt_cache_row_is_rejected_even_if_file_hash_is_updated(tmp_path, plan):
    path = make_snapshot(tmp_path, plan)
    with sqlite3.connect(path / "vectors.sqlite3") as db:
        db.execute("UPDATE embeddings SET checksum=? WHERE key=(SELECT key FROM embeddings LIMIT 1)",
                   (digest("wrong"),))
    file_hash = hashlib.sha256((path / "vectors.sqlite3").read_bytes()).hexdigest()
    update_manifest(path, lambda value: value.__setitem__("sqlite_sha256", file_hash))
    with pytest.raises(SnapshotError, match="vector checksum"):
        SnapshotReplayProvider(path, spec=plan[0])


def test_replay_rejects_invalid_stored_vector_even_with_matching_hashes(tmp_path, plan):
    path = make_snapshot(tmp_path, plan)
    encoded = canonical([0.0] * 768)
    vector_hash = hashlib.sha256(encoded.encode()).hexdigest()
    with sqlite3.connect(path / "vectors.sqlite3") as db:
        db.execute("UPDATE embeddings SET vector=?, checksum=? WHERE config LIKE '%document%'",
                   (encoded, vector_hash))
    sqlite_hash = hashlib.sha256((path / "vectors.sqlite3").read_bytes()).hexdigest()
    def changed(value):
        value["documents"][0]["vector_sha256"] = vector_hash
        value["sqlite_sha256"] = sqlite_hash
    update_manifest(path, changed)
    with pytest.raises(SnapshotError, match="vector checksum"):
        SnapshotReplayProvider(path, spec=plan[0])


def test_conflicting_duplicate_identities_and_inputs(tmp_path, plan):
    spec, document, query = plan
    writer = SnapshotWriter(tmp_path / "duplicates", spec=spec)
    writer.add_document(document, text="same text", title="", vector=vector(0))
    writer.add_document(document, text="same text", title="", vector=vector(0))
    with pytest.raises(SnapshotError, match="conflicting"):
        writer.add_document(document, text="same text", title="", vector=vector(2))
    writer.add_query(query, text="same text", vector=vector(1))
    with pytest.raises(SnapshotError, match="conflicting"):
        writer.add_query(query, text="same text", vector=vector(3))
    writer.finalize()
    with pytest.raises(SnapshotError, match="specification"):
        replace(spec, documents=(document, document))


def test_incomplete_snapshot_never_replays(tmp_path, plan):
    spec, document, _ = plan
    writer = SnapshotWriter(tmp_path / "partial", spec=spec)
    writer.add_document(document, text="same text", title="", vector=vector(0))
    with pytest.raises(SnapshotError, match="incomplete"):
        writer.finalize()
    with pytest.raises(SnapshotError, match="incomplete"):
        SnapshotReplayProvider(tmp_path / "partial", spec=spec)


def test_read_only_replay_and_no_external_provider_calls(tmp_path, plan, monkeypatch):
    path = make_snapshot(tmp_path, plan)
    forbidden = Mock(side_effect=AssertionError("external provider forbidden"))
    monkeypatch.setattr(GeminiEmbeddingService, "embed_texts", forbidden)
    before = {name: ((path / name).read_bytes(), (path / name).stat().st_mtime_ns)
              for name in ("manifest.json", "vectors.sqlite3")}
    replay = SnapshotReplayProvider(path, spec=plan[0])
    assert replay.embed_texts(["same text"], document_title="") == [vector(0)]
    replay.stage = "query"
    assert replay.embed_texts(["same text"], document_title="") == [vector(1)]
    after = {name: ((path / name).read_bytes(), (path / name).stat().st_mtime_ns)
             for name in before}
    assert before == after
    forbidden.assert_not_called()
    assert not hasattr(replay, "put")
