"""Development-only snapshot preparation with a bounded Gemini embedding provider.

The CLI is the live entry point. Tests inject a deterministic client into the
same budgeted provider; this module never uses the historical embedding cache.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.config import Settings
from app.services.benchmark_dataset import load_dataset
from app.services.benchmark_embedding_snapshot import SnapshotReplayProvider, SnapshotWriter
from app.services.benchmark_live_provider import BudgetedGeminiEmbeddingService
from app.services.benchmark_runner import SnapshotPlan, build_snapshot_plan
from app.services.embedding_service import EmbeddingServiceError


class SnapshotBuildError(ValueError):
    """A build failed without exposing provider or credential details."""


class SnapshotBuilderConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    dataset: Path
    expected_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    output: Path
    split: Literal["development", "test"]
    protocol: Path | None = None
    expected_protocol_sha256: str | None = None
    readiness_receipt: Path | None = None
    expected_readiness_sha256: str | None = None
    authorize_test_preparation: bool = False
    model: str = Field(min_length=1)
    expected_document_embeddings: int = Field(default=60, ge=1, le=132, strict=True)
    expected_query_embeddings: int = Field(default=60, ge=1, le=140, strict=True)
    maximum_requests: int = Field(default=132, ge=1, le=220, strict=True)
    request_interval_seconds: float = Field(default=1.0, ge=0, le=60)
    dry_run: bool = False
    execute_live: bool = False

    @model_validator(mode="after")
    def safe_options(self):
        if self.split=='test':
            if (not self.authorize_test_preparation or not self.protocol or not self.expected_protocol_sha256
                    or not self.readiness_receipt or not self.expected_readiness_sha256
                    or self.expected_document_embeddings!=60 or self.expected_query_embeddings!=140
                    or self.maximum_requests!=220 or self.request_interval_seconds!=1.0
                    or self.model!='gemini-embedding-2'):
                raise ValueError('explicit frozen test preparation configuration required')
        elif (self.maximum_requests>132 or self.expected_query_embeddings>132 or any((self.authorize_test_preparation,
                self.protocol,self.expected_protocol_sha256,self.readiness_receipt,self.expected_readiness_sha256))):
            raise ValueError('development scope and budget remain unchanged')
        if self.dry_run == self.execute_live:
            raise ValueError("choose exactly one of dry run or explicit live execution")
        if not self.model.strip():
            raise ValueError("embedding model is required")
        if self.output.resolve().is_relative_to(self.dataset.resolve().parent):
            raise ValueError("snapshot output must be outside the dataset directory")
        if self.output.exists():
            raise ValueError("snapshot output directory already exists")
        return self


@dataclass(frozen=True)
class SnapshotBuildPlan:
    inputs: SnapshotPlan
    request_plan: dict[str, int]

    def summary(self) -> dict:
        spec = self.inputs.spec
        return dict(status="dry_run", split=spec.split,
                    dataset_fingerprint=spec.dataset_fingerprint,
                    corpus_fingerprint=spec.corpus_fingerprint,
                    embedding_model=spec.embedding_model, dimensions=768,
                    request_plan=self.request_plan)


def plan_snapshot(config: SnapshotBuilderConfig) -> SnapshotBuildPlan:
    """Validate the complete development scope before creating a provider."""
    if config.split=='test':
        config=SnapshotBuilderConfig.model_validate(config.model_dump())
    if config.output.exists():
        raise ValueError("snapshot output directory already exists")
    configured_model = Settings(_env_file=None, DATABASE_URL=None,
                                GEMINI_API_KEY=None).GEMINI_EMBEDDING_MODEL
    if config.model != configured_model:
        raise ValueError("embedding model differs from the configured application model")
    access = None
    if config.split=='test':
        from app.services.benchmark_heldout import config_access, project_inputs
        access=config_access(config,'prepare')
        if config.expected_fingerprint!=access.protocol['dataset']['fingerprint']:
            raise ValueError('expected_fingerprint_mismatch')
        dataset=project_inputs(config.dataset,access)
    else:
        dataset = load_dataset(config.dataset)
    if dataset.fingerprint != config.expected_fingerprint:
        raise ValueError("expected_fingerprint_mismatch")
    if dataset.corpus_metadata.origin != "synthetic":
        raise ValueError("only_synthetic_artifacts_approved")
    if any(document.format != "txt" or document.path is None
           or not re.fullmatch(r"[1-9][0-9]*", document.version)
           for document in dataset.documents):
        raise ValueError("snapshot builder requires file-backed text and positive integer versions")
    selected = sorted((question for question in dataset.questions if question.split == config.split),
                      key=lambda question: question.question_id)
    inputs = build_snapshot_plan(dataset, selected, config.dataset, config.model, held_out_access=access)
    document_count, query_count = len(inputs.documents), len(inputs.queries)
    base_requests = document_count + query_count  # No cache or input deduplication.
    if (document_count != config.expected_document_embeddings
            or query_count != config.expected_query_embeddings):
        raise ValueError("development snapshot scope differs from expected counts")
    if base_requests > config.maximum_requests:
        raise ValueError("planned embeddings exceed outbound request budget")
    return SnapshotBuildPlan(inputs, dict(document_embeddings=document_count,
                                          query_embeddings=query_count,
                                          base_requests=base_requests,
                                          maximum_attempts=config.maximum_requests,
                                          retry_allowance=config.maximum_requests-base_requests,
                                          expected_cache_hits=0))


def _write_report(path: Path, report: dict) -> None:
    pending = path.with_suffix(".pending")
    pending.write_text(json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n",
                       encoding="utf-8")
    pending.replace(path)


def run_snapshot_builder(config: SnapshotBuilderConfig, *,
                         provider_factory=BudgetedGeminiEmbeddingService) -> dict:
    """Dry run without credentials, or build and verify an all-or-nothing snapshot."""
    plan = plan_snapshot(config)
    if config.dry_run:
        return plan.summary()
    settings = Settings(_env_file=None, DATABASE_URL=None,
                        GEMINI_EMBEDDING_MODEL=config.model,
                        **(dict(DOCUMENT_EMBEDDING_MAX_RETRIES=3,DOCUMENT_EMBEDDING_RETRY_BACKOFF_SECONDS=1.0,
                                DOCUMENT_EMBEDDING_MAX_RETRY_BACKOFF_SECONDS=30.0) if config.split=='test' else {}))
    key = settings.GEMINI_API_KEY
    if key is None or not key.get_secret_value().strip():
        raise SnapshotBuildError("embedding credential is unavailable")
    if config.output.exists():
        raise ValueError("snapshot output directory already exists")
    writer = SnapshotWriter(config.output, spec=plan.inputs.spec)
    report_path = config.output / "build-report.json"
    report = dict(status="incomplete", split=config.split,
                  dataset_fingerprint=plan.inputs.spec.dataset_fingerprint,
                  corpus_fingerprint=plan.inputs.spec.corpus_fingerprint,
                  embedding_model=config.model, dimensions=768,
                  request_plan=plan.request_plan,
                  validated_documents=0, validated_queries=0,
                  provider_requests=None)
    provider = None
    access = None
    if config.split=='test':
        from app.services.benchmark_heldout import config_access
        access=config_access(config,'prepare')
        _write_report(config.output/'preparation_binding.json',access.binding | dict(status='incomplete'))
    try:
        _write_report(report_path, report)
        provider = provider_factory(settings=settings,
                                    maximum_requests=config.maximum_requests,
                                    request_interval_seconds=config.request_interval_seconds,
                                    cache_path=None, **(dict(held_out_scope=True) if access else {}))
        if not isinstance(provider, BudgetedGeminiEmbeddingService) or provider.cache is not None:
            raise SnapshotBuildError("incompatible snapshot embedding provider")
        for identity, text, title in plan.inputs.documents:
            vector = provider.embed_texts([text], document_title=title)[0]
            writer.add_document(identity, text=text, title=title, vector=vector)
            report["validated_documents"] += 1
            report["provider_requests"] = provider.budget_metadata()
            _write_report(report_path, report)
        provider.stage = "query"
        for identity, text in plan.inputs.queries:
            vector = provider.embed_texts([text], document_title="")[0]
            writer.add_query(identity, text=text, vector=vector)
            report["validated_queries"] += 1
            report["provider_requests"] = provider.budget_metadata()
            _write_report(report_path, report)
        counters = provider.budget_metadata()
        if (counters["embedding_inputs"] != plan.request_plan["base_requests"]
                or counters["successful"] != plan.request_plan["base_requests"]
                or counters["attempted"] > config.maximum_requests):
            raise SnapshotBuildError("snapshot request accounting mismatch")
        writer.finalize()
        replay = SnapshotReplayProvider(config.output, spec=plan.inputs.spec)
        replay.verify_unchanged()
        report.update(status="complete", provider_requests=counters,
                      snapshot=dict(manifest_sha256=replay.manifest_sha256,
                                    sqlite_sha256=replay.sqlite_sha256,
                                    document_entries=replay.document_count,
                                    query_entries=replay.query_count))
        _write_report(report_path, report)
        if access:
            _write_report(config.output/'preparation_binding.json',access.binding | dict(status='complete',
                manifest_sha256=replay.manifest_sha256,sqlite_sha256=replay.sqlite_sha256))
        return report
    except BaseException as error:
        try:
            writer.invalidate()
        except (OSError, ValueError):
            pass
        report.update(status="incomplete", failure_class=type(error).__name__,
                      provider_requests=provider.budget_metadata() if provider is not None else None)
        if isinstance(error, EmbeddingServiceError):
            report["failure_code"] = error.code
        report["unresolved_attempts"] = (0 if provider is None else max(
            0, provider.attempted - provider.successful - provider.failed))
        try:
            _write_report(report_path, report)
        except OSError:
            pass
        if isinstance(error, KeyboardInterrupt):
            raise
        raise SnapshotBuildError("semantic snapshot build incomplete") from None
