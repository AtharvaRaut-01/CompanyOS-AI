"""Versioned, file-backed benchmark dataset contracts; no execution or persistence."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path, PurePosixPath
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator


SCHEMA_VERSION = 1
_ID = re.compile(r"^[a-z][a-z0-9._:-]*$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_DATASET_VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
_ROLE_VISIBILITY = {
    "employee": {"COMPANY"},
    "hr": {"COMPANY", "HR_ONLY"},
    "admin": {"COMPANY", "HR_ONLY", "PRIVATE"},
}


class DatasetValidationError(ValueError):
    """Invalid or unsafe benchmark data; no partial dataset is returned."""


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def _nonblank(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("must contain text")
    return value


def _identifier(value: str) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError("must be a stable lowercase identifier")
    return value


def _checksum(value: str) -> str:
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        raise ValueError("must be a lowercase SHA-256 hex digest")
    return value


def _safe_relative_path(value: str) -> str:
    if not isinstance(value, str) or not value or "\\" in value or ":" in value:
        raise ValueError("unsafe source file path")
    parsed = PurePosixPath(value)
    if parsed.is_absolute() or parsed.as_posix() != value or any(
        part in ("", ".", "..") for part in value.split("/")
    ):
        raise ValueError("unsafe source file path")
    return value


def _unique(values: list[str], label: str) -> None:
    if len(values) != len(set(values)):
        raise DatasetValidationError(f"duplicate {label}")


class CorpusMetadata(_StrictModel):
    origin: Literal["synthetic", "approved_evaluation"]
    language: str
    description: str

    @field_validator("language", "description")
    @classmethod
    def require_text(cls, value: str) -> str:
        return _nonblank(value)


class SourceDocument(_StrictModel):
    document_id: str
    title: str
    path: str | None = None
    inline_content: str | None = None
    format: Literal["txt", "pdf", "docx"]
    version: str
    visibility: Literal["COMPANY", "HR_ONLY", "PRIVATE"]
    content_sha256: str

    @field_validator("document_id")
    @classmethod
    def valid_id(cls, value: str) -> str:
        return _identifier(value)

    @field_validator("title", "version")
    @classmethod
    def require_text(cls, value: str) -> str:
        return _nonblank(value)

    @field_validator("path")
    @classmethod
    def valid_path(cls, value: str | None) -> str | None:
        return _safe_relative_path(value) if value is not None else None

    @field_validator("content_sha256")
    @classmethod
    def valid_checksum(cls, value: str) -> str:
        return _checksum(value)

    @model_validator(mode="after")
    def exactly_one_content_source(self) -> SourceDocument:
        if (self.path is None) == (self.inline_content is None):
            raise ValueError("document requires exactly one path or inline_content")
        if self.inline_content is not None:
            _nonblank(self.inline_content)
            if self.format != "txt":
                raise ValueError("inline_content is supported only for txt documents")
        return self


class TextSpan(_StrictModel):
    start: int = Field(ge=0)
    end: int = Field(gt=0)

    @model_validator(mode="after")
    def ordered(self) -> TextSpan:
        if self.end <= self.start:
            raise ValueError("span end must exceed start")
        return self


class SourcePassageAnnotation(_StrictModel):
    source_id: str
    document_id: str
    document_version: str
    text: str | None = None
    span: TextSpan | None = None
    location: dict[str, str | int]
    provenance: Literal["synthetic", "approved_evaluation"]

    @field_validator("source_id", "document_id")
    @classmethod
    def valid_id(cls, value: str) -> str:
        return _identifier(value)

    @field_validator("document_version")
    @classmethod
    def valid_version(cls, value: str) -> str:
        return _nonblank(value)

    @model_validator(mode="after")
    def text_or_span(self) -> SourcePassageAnnotation:
        if self.text is None and self.span is None:
            raise ValueError("source requires text or a verifiable span")
        if self.text is not None:
            _nonblank(self.text)
        return self


class EvaluationQuestion(_StrictModel):
    question_id: str
    text: str
    category: Literal[
        "direct_fact", "semantic_paraphrase", "exact_identifier", "multi_source",
        "numerical", "unanswerable", "permission_sensitive", "conflict", "ambiguous",
    ]
    tags: list[str] = Field(default_factory=list)
    split: Literal["development", "test"]
    group_id: str | None = None
    role: Literal["employee", "hr", "admin"]
    answerability: Literal["answerable", "unanswerable", "conflicting", "ambiguous"]
    expected_answer: str | None = None
    expected_facts: list[str] = Field(default_factory=list)
    relevant_source_ids: list[str]
    forbidden_source_ids: list[str] = Field(default_factory=list)
    relevance: dict[str, int]
    rubric: str | None = None
    notes: str | None = None

    @field_validator("question_id", "group_id")
    @classmethod
    def valid_id(cls, value: str | None) -> str | None:
        return _identifier(value) if value is not None else None

    @field_validator("text")
    @classmethod
    def valid_text(cls, value: str) -> str:
        return _nonblank(value)

    @field_validator("expected_answer", "rubric", "notes")
    @classmethod
    def optional_text(cls, value: str | None) -> str | None:
        return _nonblank(value) if value is not None else None

    @field_validator("relevant_source_ids", "forbidden_source_ids", "tags", "expected_facts")
    @classmethod
    def valid_labels(cls, values: list[str]) -> list[str]:
        for value in values:
            _nonblank(value)
        if len(values) != len(set(values)):
            raise ValueError("duplicate labels")
        return values

    @field_validator("relevance")
    @classmethod
    def valid_grades(cls, grades: dict[str, int]) -> dict[str, int]:
        for source_id, grade in grades.items():
            _identifier(source_id)
            if type(grade) is not int or grade not in (0, 1, 2, 3):
                raise ValueError("relevance grade must be an integer from 0 to 3")
        return grades

    @model_validator(mode="after")
    def consistent_labels(self) -> EvaluationQuestion:
        relevant = set(self.relevant_source_ids)
        if relevant != {source_id for source_id, grade in self.relevance.items() if grade >= 2}:
            raise ValueError("relevant_source_ids must match relevance grades 2 and 3")
        if relevant.intersection(self.forbidden_source_ids):
            raise ValueError("relevant and forbidden source labels conflict")
        if self.answerability == "unanswerable":
            if self.expected_answer is not None or self.expected_facts or relevant:
                raise ValueError("unanswerable questions cannot have an answer, facts or relevant sources")
        elif self.answerability == "ambiguous":
            if self.rubric is None or not relevant:
                raise ValueError("ambiguous questions require relevant sources and a rubric")
        else:
            if not relevant or (self.expected_answer is None and self.rubric is None):
                raise ValueError("answerable or conflicting questions need relevant sources and an answer or rubric")
            if self.answerability == "conflicting" and (len(relevant) < 2 or self.rubric is None):
                raise ValueError("conflicting questions need two sources and a rubric")
        if self.category == "conflict" and self.answerability != "conflicting":
            raise ValueError("conflict category requires conflicting answerability")
        if self.category == "ambiguous" and self.answerability != "ambiguous":
            raise ValueError("ambiguous category requires ambiguous answerability")
        if self.category == "unanswerable" and self.answerability != "unanswerable":
            raise ValueError("unanswerable category requires unanswerable answerability")
        return self


class DatasetSplits(_StrictModel):
    development: list[str]
    test: list[str]

    @model_validator(mode="after")
    def nonempty_disjoint(self) -> DatasetSplits:
        if not self.development or not self.test:
            raise ValueError("development and test splits must both contain questions")
        for value in self.development + self.test:
            _identifier(value)
        if len(self.development + self.test) != len(set(self.development + self.test)):
            raise ValueError("duplicate or overlapping split question IDs")
        return self


class DatasetManifest(_StrictModel):
    schema_version: Literal[1]
    dataset_id: str
    dataset_version: str
    description: str
    corpus_metadata: CorpusMetadata
    source_file_checksums: dict[str, str]
    fingerprint: str
    splits: DatasetSplits
    documents: list[SourceDocument]
    sources: list[SourcePassageAnnotation]
    questions: list[EvaluationQuestion]

    @field_validator("dataset_id")
    @classmethod
    def valid_id(cls, value: str) -> str:
        return _identifier(value)

    @field_validator("dataset_version")
    @classmethod
    def valid_version(cls, value: str) -> str:
        if not _DATASET_VERSION.fullmatch(value):
            raise ValueError("dataset_version must use major.minor.patch")
        return value

    @field_validator("description")
    @classmethod
    def valid_description(cls, value: str) -> str:
        return _nonblank(value)

    @field_validator("fingerprint")
    @classmethod
    def valid_fingerprint(cls, value: str) -> str:
        return _checksum(value)

    @field_validator("source_file_checksums")
    @classmethod
    def valid_file_checksums(cls, values: dict[str, str]) -> dict[str, str]:
        for path, checksum in values.items():
            _safe_relative_path(path)
            _checksum(checksum)
        return values


def dataset_fingerprint(manifest: DatasetManifest) -> str:
    """SHA-256 of canonical validated data, excluding only the self-hash field."""
    payload = manifest.model_dump(mode="json", exclude={"fingerprint"})
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _read_document(root: Path, document: SourceDocument) -> bytes:
    if document.inline_content is not None:
        return document.inline_content.encode("utf-8")
    assert document.path is not None
    relative = PurePosixPath(document.path)
    current = root
    for segment in relative.parts:
        current = current / segment
        if current.is_symlink():
            raise DatasetValidationError(f"unsafe symlink in document path: {document.document_id}")
    if not current.resolve().is_relative_to(root.resolve()):
        raise DatasetValidationError(f"document path escapes dataset root: {document.document_id}")
    if not current.is_file():
        raise DatasetValidationError(f"source file missing: {document.path}")
    return current.read_bytes()


def _validate_references(manifest: DatasetManifest, root: Path) -> None:
    documents = {item.document_id: item for item in manifest.documents}
    sources = {item.source_id: item for item in manifest.sources}
    questions = {item.question_id: item for item in manifest.questions}
    _unique([item.document_id for item in manifest.documents], "document IDs")
    _unique([item.source_id for item in manifest.sources], "source IDs")
    _unique([item.question_id for item in manifest.questions], "question IDs")
    if not documents or not sources or not questions:
        raise DatasetValidationError("dataset requires documents, sources and questions")

    file_paths = {item.path for item in manifest.documents if item.path is not None}
    if set(manifest.source_file_checksums) != file_paths:
        raise DatasetValidationError("source_file_checksums must cover exactly the file documents")
    content_by_document: dict[str, str | None] = {}
    for document in manifest.documents:
        content = _read_document(root, document)
        actual = hashlib.sha256(content).hexdigest()
        if actual != document.content_sha256:
            raise DatasetValidationError(f"document checksum mismatch: {document.document_id}")
        if document.path is not None and actual != manifest.source_file_checksums[document.path]:
            raise DatasetValidationError(f"source file checksum mismatch: {document.path}")
        if document.format == "txt":
            try:
                content_by_document[document.document_id] = content.decode("utf-8")
            except UnicodeDecodeError as error:
                raise DatasetValidationError(f"txt source is not UTF-8: {document.document_id}") from error
        else:
            content_by_document[document.document_id] = None

    for source in manifest.sources:
        document = documents.get(source.document_id)
        if document is None:
            raise DatasetValidationError(f"source references unknown document: {source.source_id}")
        if source.document_version != document.version:
            raise DatasetValidationError(f"source document version mismatch: {source.source_id}")
        if source.provenance != manifest.corpus_metadata.origin:
            raise DatasetValidationError(f"source provenance mismatch: {source.source_id}")
        body = content_by_document[source.document_id]
        if source.span is not None:
            if body is None or source.span.end > len(body):
                raise DatasetValidationError(f"source span cannot be verified: {source.source_id}")
            if source.text is not None and body[source.span.start:source.span.end] != source.text:
                raise DatasetValidationError(f"source text does not match span: {source.source_id}")
        elif body is not None and source.text not in body:
            raise DatasetValidationError(f"source text absent from document: {source.source_id}")

    split_ids = {
        "development": set(manifest.splits.development),
        "test": set(manifest.splits.test),
    }
    if split_ids["development"] | split_ids["test"] != set(questions):
        raise DatasetValidationError("split definitions must list every question exactly once")
    group_splits: dict[str, str] = {}
    for question in manifest.questions:
        if question.question_id not in split_ids[question.split]:
            raise DatasetValidationError(f"question split mismatch: {question.question_id}")
        if question.group_id is not None:
            prior = group_splits.setdefault(question.group_id, question.split)
            if prior != question.split:
                raise DatasetValidationError(f"related-question split leakage: {question.group_id}")
        for source_id in set(question.relevance) | set(question.forbidden_source_ids):
            if source_id not in sources:
                raise DatasetValidationError(f"question references unknown source: {question.question_id}: {source_id}")
        for source_id in question.relevant_source_ids:
            source = sources[source_id]
            visibility = documents[source.document_id].visibility
            if visibility not in _ROLE_VISIBILITY[question.role]:
                raise DatasetValidationError(f"relevant source is inaccessible to role: {question.question_id}")


def load_dataset(path: Path | str) -> DatasetManifest:
    """Load one v1 manifest and verify references, files, splits and fingerprint."""
    manifest_path = Path(path)
    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise DatasetValidationError(f"cannot read dataset manifest: {type(error).__name__}") from error
    try:
        manifest = DatasetManifest.model_validate(raw)
    except ValidationError as error:
        first = error.errors()[0]
        location = ".".join(str(part) for part in first["loc"])
        raise DatasetValidationError(f"invalid dataset field {location}: {first['msg']}") from error
    _validate_references(manifest, manifest_path.parent)
    if dataset_fingerprint(manifest) != manifest.fingerprint:
        raise DatasetValidationError("dataset fingerprint mismatch")
    return manifest
