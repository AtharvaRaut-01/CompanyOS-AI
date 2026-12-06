"""Versioned, identity-bound offline embedding snapshots and read-only replay.

The provider interface passes text/title but no stable question or document ID.
SnapshotSpec binds every stable identity to its prepared-input hash; later runner
preflight must construct this spec from the selected dataset before replay.
Runtime lookups use the stage and exact prepared-input hash. No provider call or
fallback exists in this module. Integrity hashes assume a trusted snapshot path;
they are not signatures.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from types import MappingProxyType
from typing import Literal, Sequence

from app.services.benchmark_embedding_cache import (
    EmbeddingCache, canonical, embedding_config, embedding_config_from_hash,
    valid_vector,
)
from app.services.embedding_service import EMBEDDING_DIMENSIONS


SNAPSHOT_SCHEMA_VERSION = 1
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
_IDENTIFIER = re.compile(r"[a-z][a-z0-9._:-]*\Z")
_MANIFEST = "manifest.json"
_VECTORS = "vectors.sqlite3"


class SnapshotError(ValueError):
    """Invalid, incomplete, or incompatible snapshot; no partial replay."""


def _digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _file_digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _hash_value(value: str) -> bool:
    return type(value) is str and _SHA256.fullmatch(value) is not None


def _nonblank(value: str) -> bool:
    return type(value) is str and bool(value.strip())


def _identity(value: str) -> bool:
    return type(value) is str and _IDENTIFIER.fullmatch(value) is not None


@dataclass(frozen=True, order=True)
class DocumentSnapshotInput:
    document_id: str
    version: str
    ordinal: int
    input_sha256: str

    @classmethod
    def from_text(cls, document_id: str, version: str, ordinal: int,
                  text: str, title: str, model: str) -> DocumentSnapshotInput:
        if not _nonblank(text) or type(title) is not str:
            raise SnapshotError("invalid document snapshot input")
        return cls(document_id, version, ordinal,
                   embedding_config(text, title, model, "document")["input_sha256"])

    def __post_init__(self) -> None:
        if (not _identity(self.document_id) or not _nonblank(self.version)
                or type(self.ordinal) is not int or self.ordinal < 0
                or not _hash_value(self.input_sha256)):
            raise SnapshotError("invalid document snapshot identity")

    @property
    def identity(self) -> tuple[str, str, int]:
        return self.document_id, self.version, self.ordinal


@dataclass(frozen=True, order=True)
class QuerySnapshotInput:
    question_id: str
    input_sha256: str

    @classmethod
    def from_text(cls, question_id: str, text: str, model: str) -> QuerySnapshotInput:
        if not _nonblank(text):
            raise SnapshotError("invalid query snapshot input")
        return cls(question_id, embedding_config(text, "", model, "query")["input_sha256"])

    def __post_init__(self) -> None:
        if not _identity(self.question_id) or not _hash_value(self.input_sha256):
            raise SnapshotError("invalid query snapshot identity")


@dataclass(frozen=True, kw_only=True)
class SnapshotSpec:
    dataset_fingerprint: str
    corpus_fingerprint: str
    embedding_model: str
    documents: tuple[DocumentSnapshotInput, ...]
    queries: tuple[QuerySnapshotInput, ...]
    implementation_fingerprints: dict[str, str]
    split: Literal["development"] = "development"

    def __post_init__(self) -> None:
        documents, queries = tuple(self.documents), tuple(self.queries)
        implementations = dict(self.implementation_fingerprints)
        if (not _hash_value(self.dataset_fingerprint)
                or not _hash_value(self.corpus_fingerprint)
                or not _nonblank(self.embedding_model)
                or self.split != "development"
                or not documents or not queries
                or any(not isinstance(item, DocumentSnapshotInput) for item in documents)
                or any(not isinstance(item, QuerySnapshotInput) for item in queries)
                or len({item.identity for item in documents}) != len(documents)
                or len({item.question_id for item in queries}) != len(queries)
                or not implementations
                or any(not _nonblank(name) or not _hash_value(digest)
                       for name, digest in implementations.items())):
            raise SnapshotError("invalid snapshot specification")
        object.__setattr__(self, "documents", tuple(sorted(documents)))
        object.__setattr__(self, "queries", tuple(sorted(queries)))
        object.__setattr__(self, "implementation_fingerprints", MappingProxyType(implementations))


def _expected_embedding(model: str) -> dict:
    return dict(provider="gemini", model=model, dimensions=EMBEDDING_DIMENSIONS,
                task_type=None, input_format="title-prefix-v1")


def _base_manifest(spec: SnapshotSpec) -> dict:
    return dict(schema_version=SNAPSHOT_SCHEMA_VERSION, status="incomplete",
                dataset_fingerprint=spec.dataset_fingerprint,
                corpus_fingerprint=spec.corpus_fingerprint, split=spec.split,
                embedding=_expected_embedding(spec.embedding_model),
                implementation_fingerprints=dict(spec.implementation_fingerprints),
                expected_documents=[asdict(item) for item in spec.documents],
                expected_queries=[asdict(item) for item in spec.queries],
                documents=[], queries=[], sqlite_sha256=None)


def _write_manifest(path: Path, value: dict) -> None:
    pending = path.with_suffix(".pending")
    pending.write_text(json.dumps(value, sort_keys=True, indent=2,
                                  allow_nan=False) + "\n", encoding="utf-8")
    pending.replace(path)


class SnapshotWriter:
    """Create a new snapshot; publish only after every planned identity is filled."""

    def __init__(self, directory: Path, *, spec: SnapshotSpec) -> None:
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=False)
        self.spec = spec
        self._documents: dict[tuple[str, str, int], dict] = {}
        self._queries: dict[str, dict] = {}
        self._planned_documents = {item.identity: item for item in spec.documents}
        self._planned_queries = {item.question_id: item for item in spec.queries}
        self._finalized = False
        self._cache = EmbeddingCache(self.directory / _VECTORS)
        _write_manifest(self.directory / _MANIFEST, _base_manifest(spec))

    def _store(self, *, stage: str, input_sha256: str,
               vector: list[float]) -> str:
        if not valid_vector(vector, EMBEDDING_DIMENSIONS):
            raise SnapshotError("invalid snapshot vector")
        config = embedding_config_from_hash(input_sha256, self.spec.embedding_model, stage)
        with self._cache.connect() as db:
            key = _digest(canonical(config).encode())
            existing_row = db.execute("SELECT 1 FROM embeddings WHERE key=?", (key,)).fetchone()
        if existing_row:
            existing = self._cache.get(config)
            if existing is None or existing != vector:
                raise SnapshotError("conflicting snapshot vector for prepared input")
        else:
            self._cache.put(config, vector)
        return _digest(canonical(vector).encode())

    def add_document(self, identity: DocumentSnapshotInput, *, text: str,
                     title: str, vector: list[float]) -> None:
        if self._finalized:
            raise SnapshotError("snapshot already finalized")
        if not isinstance(identity, DocumentSnapshotInput) or not _nonblank(text) or type(title) is not str:
            raise SnapshotError("invalid document snapshot input")
        planned = self._planned_documents.get(identity.identity)
        actual_hash = embedding_config(text, title, self.spec.embedding_model,
                                       "document")["input_sha256"]
        if planned != identity or actual_hash != identity.input_sha256:
            raise SnapshotError("document identity or input hash mismatch")
        vector_hash = self._store(stage="document", input_sha256=actual_hash,
                                  vector=vector)
        record = {**asdict(identity), "vector_sha256": vector_hash}
        previous = self._documents.get(identity.identity)
        if previous is not None and previous != record:
            raise SnapshotError("conflicting duplicate document identity")
        self._documents[identity.identity] = record

    def add_query(self, identity: QuerySnapshotInput, *, text: str,
                  vector: list[float]) -> None:
        if self._finalized:
            raise SnapshotError("snapshot already finalized")
        if not isinstance(identity, QuerySnapshotInput) or not _nonblank(text):
            raise SnapshotError("invalid query snapshot input")
        planned = self._planned_queries.get(identity.question_id)
        actual_hash = embedding_config(text, "", self.spec.embedding_model,
                                       "query")["input_sha256"]
        if planned != identity or actual_hash != identity.input_sha256:
            raise SnapshotError("query identity or input hash mismatch")
        vector_hash = self._store(stage="query", input_sha256=actual_hash,
                                  vector=vector)
        record = {**asdict(identity), "vector_sha256": vector_hash}
        previous = self._queries.get(identity.question_id)
        if previous is not None and previous != record:
            raise SnapshotError("conflicting duplicate query identity")
        self._queries[identity.question_id] = record

    def finalize(self) -> Path:
        if self._finalized:
            raise SnapshotError("snapshot already finalized")
        if (set(self._documents) != set(self._planned_documents)
                or set(self._queries) != set(self._planned_queries)):
            raise SnapshotError("snapshot is incomplete")
        manifest = _base_manifest(self.spec)
        manifest.update(status="complete",
                        documents=[self._documents[item.identity]
                                   for item in self.spec.documents],
                        queries=[self._queries[item.question_id]
                                 for item in self.spec.queries],
                        sqlite_sha256=_file_digest(self.directory / _VECTORS))
        _write_manifest(self.directory / _MANIFEST, manifest)
        self._finalized = True
        return self.directory / _MANIFEST

    def invalidate(self) -> None:
        """Revoke a completed manifest if post-finalization verification fails."""
        path = self.directory / _MANIFEST
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest["status"] = "incomplete"
        _write_manifest(path, manifest)


class SnapshotReplayProvider:
    """Verify a complete snapshot, then serve copied vectors without writes."""

    def __init__(self, directory: Path, *, spec: SnapshotSpec) -> None:
        directory = Path(directory)
        manifest_path, vector_path = directory / _MANIFEST, directory / _VECTORS
        try:
            manifest_bytes = manifest_path.read_bytes()
            manifest = json.loads(manifest_bytes)
            if not isinstance(manifest, dict):
                raise ValueError("invalid manifest")
            expected = _base_manifest(spec)
            for name in ("schema_version", "dataset_fingerprint", "corpus_fingerprint",
                         "split", "embedding", "implementation_fingerprints",
                         "expected_documents", "expected_queries"):
                if manifest.get(name) != expected[name]:
                    raise SnapshotError("snapshot configuration or identity mismatch")
            if manifest.get("status") != "complete":
                raise SnapshotError("snapshot is incomplete")
            if set(manifest) != set(expected):
                raise SnapshotError("unsupported snapshot manifest fields")
            document_records = manifest.get("documents")
            query_records = manifest.get("queries")
            if (not isinstance(document_records, list)
                    or not isinstance(query_records, list)
                    or len(document_records) != len(spec.documents)
                    or len(query_records) != len(spec.queries)):
                raise SnapshotError("snapshot entry count mismatch")
            for planned, actual in zip(spec.documents, document_records, strict=True):
                if (not isinstance(actual, dict)
                        or set(actual) != {*asdict(planned), "vector_sha256"}
                        or any(actual[name] != value for name, value in asdict(planned).items())
                        or not _hash_value(actual["vector_sha256"])):
                    raise SnapshotError("invalid document snapshot entry")
            for planned, actual in zip(spec.queries, query_records, strict=True):
                if (not isinstance(actual, dict)
                        or set(actual) != {*asdict(planned), "vector_sha256"}
                        or any(actual[name] != value for name, value in asdict(planned).items())
                        or not _hash_value(actual["vector_sha256"])):
                    raise SnapshotError("invalid query snapshot entry")
            sqlite_hash = manifest.get("sqlite_sha256")
            if not _hash_value(sqlite_hash) or _file_digest(vector_path) != sqlite_hash:
                raise SnapshotError("snapshot SQLite checksum mismatch")
            cache = EmbeddingCache(vector_path, read_only=True)
            vectors: dict[tuple[str, str], tuple[float, ...]] = {}
            keys = set()
            for stage, records in (("document", document_records), ("query", query_records)):
                for record in records:
                    config = embedding_config_from_hash(record["input_sha256"],
                                                        spec.embedding_model, stage)
                    keys.add(_digest(canonical(config).encode()))
                    vector = cache.get(config)
                    if vector is None or _digest(canonical(vector).encode()) != record["vector_sha256"]:
                        raise SnapshotError("snapshot vector checksum or content mismatch")
                    lookup = (stage, record["input_sha256"])
                    if lookup in vectors and vectors[lookup] != tuple(vector):
                        raise SnapshotError("conflicting snapshot input")
                    vectors[lookup] = tuple(vector)
            with cache.connect() as db:
                if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise SnapshotError("snapshot SQLite integrity failure")
                stored_keys = {row[0] for row in db.execute("SELECT key FROM embeddings")}
            if stored_keys != keys or _file_digest(vector_path) != sqlite_hash:
                raise SnapshotError("snapshot SQLite entries or checksum changed")
        except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, AttributeError) as error:
            if isinstance(error, SnapshotError):
                raise
            raise SnapshotError("snapshot could not be verified") from None
        self._vectors = vectors
        self._manifest_path = manifest_path
        self._vector_path = vector_path
        self._stage: Literal["document", "query"] = "document"
        self.embedding_model = spec.embedding_model
        self.manifest_sha256 = _digest(manifest_bytes)
        self.sqlite_sha256 = sqlite_hash
        self.document_count = len(spec.documents)
        self.query_count = len(spec.queries)

    def verify_unchanged(self) -> None:
        """Fail if either snapshot file changed since verified replay loading."""
        try:
            if (_file_digest(self._manifest_path) != self.manifest_sha256
                    or _file_digest(self._vector_path) != self.sqlite_sha256):
                raise SnapshotError("snapshot changed during replay")
        except OSError:
            raise SnapshotError("snapshot files are unavailable") from None

    @property
    def stage(self) -> Literal["document", "query"]:
        return self._stage

    @stage.setter
    def stage(self, value: Literal["document", "query"]) -> None:
        if value not in ("document", "query"):
            raise SnapshotError("invalid snapshot replay stage")
        self._stage = value

    @staticmethod
    def count_tokens(value: str) -> int:
        return len(value.split())

    def embed_texts(self, texts: Sequence[str], *, document_title: str) -> list[list[float]]:
        if (not isinstance(texts, Sequence) or isinstance(texts, (str, bytes))
                or type(document_title) is not str
                or (self._stage == "query" and document_title)):
            raise SnapshotError("invalid snapshot embedding request")
        result = []
        for value in texts:
            if not _nonblank(value):
                raise SnapshotError("invalid snapshot embedding input")
            digest = embedding_config(value, document_title, self.embedding_model,
                                      self._stage)["input_sha256"]
            vector = self._vectors.get((self._stage, digest))
            if vector is None:
                raise SnapshotError("snapshot embedding input is missing")
            result.append(list(vector))
        return result
