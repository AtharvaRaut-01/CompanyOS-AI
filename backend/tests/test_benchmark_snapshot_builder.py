"""Synthetic-only tests for bounded semantic snapshot construction."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from app.config import Settings
from app.services.benchmark_embedding_snapshot import SnapshotError, SnapshotReplayProvider
from app.services.benchmark_live_provider import BudgetedGeminiEmbeddingService
from app.services.benchmark_snapshot_builder import (
    SnapshotBuilderConfig, SnapshotBuildError, plan_snapshot, run_snapshot_builder,
)
from app.services.embedding_service import GeminiEmbeddingService
from evaluation import build_semantic_snapshot as cli
from test_benchmark_runner import DATASET, FINGERPRINT
from test_benchmark_snapshot_integration import synthetic_dataset


MODEL = Settings(_env_file=None, DATABASE_URL=None, GEMINI_API_KEY=None).GEMINI_EMBEDDING_MODEL


def prepared_vector(content):
    result = [0.0] * 768
    result[int(hashlib.sha256(content.encode()).hexdigest()[:8], 16) % 768] = 1.0
    return result


def client(*, side_effect=None):
    def embed_content(**kwargs):
        if side_effect is not None:
            override = side_effect(**kwargs)
            if override is not None:
                return override
        return SimpleNamespace(embeddings=[SimpleNamespace(values=prepared_vector(kwargs["contents"]))])
    return SimpleNamespace(models=SimpleNamespace(embed_content=Mock(side_effect=embed_content)))


def budgeted_factory(fake_client):
    return lambda **kwargs: BudgetedGeminiEmbeddingService(
        client=fake_client, sleep=lambda _: None, **kwargs)


@pytest.fixture
def config(tmp_path, synthetic_dataset):
    dataset, digest = synthetic_dataset
    # Derive fixture sizes through the shared preflight; no held-out input is embedded.
    from app.services.benchmark_dataset import load_dataset
    from app.services.benchmark_runner import build_snapshot_plan
    manifest = load_dataset(dataset)
    selected = [question for question in manifest.questions if question.split == "development"]
    inputs = build_snapshot_plan(manifest, selected, dataset, MODEL)
    return SnapshotBuilderConfig(dataset=dataset, expected_fingerprint=digest,
                                 output=tmp_path / "snapshot", split="development", model=MODEL,
                                 expected_document_embeddings=len(inputs.documents),
                                 expected_query_embeddings=len(inputs.queries),
                                 maximum_requests=len(inputs.documents) + len(inputs.queries) + 2,
                                 request_interval_seconds=0, execute_live=True)


def test_frozen_development_request_plan_is_60_plus_60(tmp_path, monkeypatch):
    monkeypatch.setattr(GeminiEmbeddingService, "_configured_client",
                        Mock(side_effect=AssertionError("provider must not start")))
    config = SnapshotBuilderConfig(dataset=DATASET, expected_fingerprint=FINGERPRINT,
                                   output=tmp_path / "snapshot", split="development",
                                   model=MODEL, dry_run=True)
    result = run_snapshot_builder(config)
    assert result["status"] == "dry_run"
    assert result["request_plan"] == dict(document_embeddings=60, query_embeddings=60,
                                           base_requests=120, maximum_attempts=132,
                                           retry_allowance=12, expected_cache_hits=0)
    assert not config.output.exists()


def test_dry_run_needs_no_credential_and_never_constructs_provider(config, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    dry = config.model_copy(update={"execute_live": False, "dry_run": True})
    called = Mock(side_effect=AssertionError("provider must not start"))
    result = run_snapshot_builder(dry, provider_factory=called)
    assert result["request_plan"]["base_requests"] == (
        config.expected_document_embeddings + config.expected_query_embeddings)
    assert result["request_plan"]["retry_allowance"] == 2
    assert not config.output.exists()
    called.assert_not_called()


def test_complete_snapshot_exact_inputs_identities_and_replay(config, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-test-key")
    historical_cache = Path(__file__).resolve().parents[1] / "evaluation/cache/gemini-embeddings.sqlite3"
    cache_before = ((hashlib.sha256(historical_cache.read_bytes()).hexdigest(),
                     historical_cache.stat().st_mtime_ns) if historical_cache.exists() else None)
    fake = client()
    report = run_snapshot_builder(config, provider_factory=budgeted_factory(fake))
    plan = plan_snapshot(config.model_copy(update={"output": config.output / "unused"}))
    assert report["status"] == "complete"
    assert report["validated_documents"] == len(plan.inputs.documents)
    assert report["validated_queries"] == len(plan.inputs.queries)
    assert report["provider_requests"] == dict(
        embedding_inputs=plan.request_plan["base_requests"],
        maximum_requests=config.maximum_requests,
        attempted=plan.request_plan["base_requests"],
        successful=plan.request_plan["base_requests"], failed=0, prevented=0, retries=0)
    expected_contents = [f"title: {title or 'none'} | text: {text}"
                         for _, text, title in plan.inputs.documents]
    expected_contents += [f"title: none | text: {text}" for _, text in plan.inputs.queries]
    actual_contents = [call.kwargs["contents"] for call in fake.models.embed_content.call_args_list]
    assert actual_contents == expected_contents
    assert all(call.kwargs["model"] == MODEL for call in fake.models.embed_content.call_args_list)
    assert all(call.kwargs["config"].output_dimensionality == 768
               for call in fake.models.embed_content.call_args_list)
    replay = SnapshotReplayProvider(config.output, spec=plan.inputs.spec)
    assert replay.document_count == len(plan.inputs.documents)
    assert replay.query_count == len(plan.inputs.queries)
    for identity, text, title in plan.inputs.documents:
        assert identity.input_sha256 == hashlib.sha256(
            f"title: {title or 'none'} | text: {text}".encode()).hexdigest()
        assert replay.embed_texts([text], document_title=title) == [
            prepared_vector(f"title: {title or 'none'} | text: {text}")]
    replay.stage = "query"
    for identity, text in plan.inputs.queries:
        assert identity.input_sha256 == hashlib.sha256(
            f"title: none | text: {text}".encode()).hexdigest()
        assert replay.embed_texts([text], document_title="") == [
            prepared_vector(f"title: none | text: {text}")]
    assert b"synthetic-test-key" not in (config.output / "build-report.json").read_bytes()
    assert b"synthetic-test-key" not in (config.output / "manifest.json").read_bytes()
    metadata_bytes = ((config.output / "build-report.json").read_bytes()
                      + (config.output / "manifest.json").read_bytes())
    assert all(text.encode() not in metadata_bytes for _, text in plan.inputs.queries)
    cache_after = ((hashlib.sha256(historical_cache.read_bytes()).hexdigest(),
                    historical_cache.stat().st_mtime_ns) if historical_cache.exists() else None)
    assert cache_before == cache_after


@pytest.mark.parametrize("change", ["fingerprint", "model", "scope", "budget", "existing"])
def test_preflight_rejects_before_provider_or_output(config, monkeypatch, change):
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-test-key")
    updates = {
        "fingerprint": {"expected_fingerprint": "0" * 64},
        "model": {"model": "incompatible-model"},
        "scope": {"expected_query_embeddings": config.expected_query_embeddings + 1},
        "budget": {"maximum_requests": config.expected_document_embeddings +
                   config.expected_query_embeddings - 1},
        "existing": {},
    }
    if change == "existing":
        config.output.mkdir()
    candidate = config.model_copy(update=updates[change])
    factory = Mock(side_effect=AssertionError("provider must not start"))
    with pytest.raises(ValueError):
        run_snapshot_builder(candidate, provider_factory=factory)
    factory.assert_not_called()
    if change != "existing":
        assert not config.output.exists()


def test_retry_accounting_and_global_cap(config, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-test-key")
    first = True

    def transient(**kwargs):
        nonlocal first
        if first:
            first = False
            raise httpx.ConnectError("transient synthetic error")
    fake = client(side_effect=transient)
    report = run_snapshot_builder(config, provider_factory=budgeted_factory(fake))
    base = report["request_plan"]["base_requests"]
    assert fake.models.embed_content.call_count == base + 1
    assert report["provider_requests"] == dict(
        embedding_inputs=base, maximum_requests=config.maximum_requests,
        attempted=base + 1, successful=base, failed=1, prevented=0, retries=1)


def test_budget_exhaustion_leaves_incomplete_snapshot(config, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-test-key")
    base = config.expected_document_embeddings + config.expected_query_embeddings
    exact_cap = config.model_copy(update={"maximum_requests": base})
    first = True

    def transient(**kwargs):
        nonlocal first
        if first:
            first = False
            raise httpx.ConnectError("transient synthetic error")
    fake = client(side_effect=transient)
    with pytest.raises(SnapshotBuildError, match="incomplete"):
        run_snapshot_builder(exact_cap, provider_factory=budgeted_factory(fake))
    report = json.loads((config.output / "build-report.json").read_text())
    assert report["status"] == "incomplete"
    assert report["provider_requests"]["attempted"] == base
    assert report["provider_requests"]["failed"] == 1
    assert report["provider_requests"]["retries"] == 1
    assert report["provider_requests"]["prevented"] == 1
    assert fake.models.embed_content.call_count == base
    with pytest.raises(SnapshotError, match="incomplete"):
        SnapshotReplayProvider(config.output,
                               spec=plan_snapshot(exact_cap.model_copy(update={"output": config.output / "unused"})).inputs.spec)


@pytest.mark.parametrize("failure", ["provider", "interrupt", "invalid_dimension", "zero_vector"])
def test_provider_failures_interrupts_and_invalid_vectors_are_incomplete(config, monkeypatch, failure):
    secret = "never-print-this-credential"
    monkeypatch.setenv("GEMINI_API_KEY", secret)

    def fail(**kwargs):
        if failure == "provider":
            raise RuntimeError(secret)
        if failure == "interrupt":
            raise KeyboardInterrupt()
        values = [0.0] * (767 if failure == "invalid_dimension" else 768)
        return SimpleNamespace(embeddings=[SimpleNamespace(values=values)])

    factory = budgeted_factory(client(side_effect=fail))
    with pytest.raises(KeyboardInterrupt if failure == "interrupt" else SnapshotBuildError):
        run_snapshot_builder(config, provider_factory=factory)
    report_bytes = (config.output / "build-report.json").read_bytes()
    manifest_bytes = (config.output / "manifest.json").read_bytes()
    assert secret.encode() not in report_bytes + manifest_bytes
    report = json.loads(report_bytes)
    assert report["status"] == "incomplete" and report["validated_documents"] == 0
    assert report["provider_requests"]["attempted"] == 1
    if failure == "interrupt":
        assert report["unresolved_attempts"] == 1
    with pytest.raises(SnapshotError):
        SnapshotReplayProvider(config.output,
                               spec=plan_snapshot(config.model_copy(update={"output": config.output / "unused"})).inputs.spec)


def test_post_finalize_verification_failure_revokes_manifest(config, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-test-key")
    monkeypatch.setattr("app.services.benchmark_snapshot_builder.SnapshotReplayProvider",
                        Mock(side_effect=SnapshotError("synthetic verification failure")))
    with pytest.raises(SnapshotBuildError):
        run_snapshot_builder(config, provider_factory=budgeted_factory(client()))
    assert json.loads((config.output / "manifest.json").read_text())["status"] == "incomplete"
    assert json.loads((config.output / "build-report.json").read_text())["status"] == "incomplete"


def test_cli_explicit_scope_and_redacted_errors(config, monkeypatch, capsys):
    args = ["--dataset", str(config.dataset), "--expected-fingerprint", config.expected_fingerprint,
            "--output", str(config.output), "--split", "development", "--model", MODEL,
            "--expected-document-embeddings", str(config.expected_document_embeddings),
            "--expected-query-embeddings", str(config.expected_query_embeddings),
            "--maximum-requests", str(config.maximum_requests)]
    monkeypatch.setenv("GEMINI_API_KEY", "")
    assert cli.main(args + ["--dry-run"]) == 0
    assert '"base_requests"' in capsys.readouterr().out
    assert not config.output.exists()
    with pytest.raises(SystemExit) as missing:
        cli.main([option for option in args if option != "development"] + ["--dry-run"])
    assert missing.value.code == 2
    with pytest.raises(SystemExit):
        cli.main(args + ["--dry-run", "--api-key", "secret-on-command-line"])
    assert "secret-on-command-line" not in capsys.readouterr().err
    monkeypatch.setattr(cli, "run_snapshot_builder", Mock(side_effect=RuntimeError("secret-from-provider")))
    # The builder itself wraps provider failures. A CLI failure must never print them.
    with pytest.raises(SystemExit):
        cli.main(args + ["--execute-live"])
    output = capsys.readouterr()
    assert "secret-from-provider" not in output.out + output.err
