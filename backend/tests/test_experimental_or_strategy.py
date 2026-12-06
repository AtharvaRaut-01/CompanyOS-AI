"""Explicit OR selection, synthetic snapshot replay and frozen snapshot compatibility."""
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
from unittest.mock import Mock

import pytest

from app.services import benchmark_runner as runner
from app.services.benchmark_embedding_snapshot import (
    DocumentSnapshotInput, QuerySnapshotInput, SnapshotSpec, SnapshotError, SnapshotReplayProvider,
)
from app.services.hybrid_retrieval_strategy import HybridRetrievalStrategy, OrHybridRetrievalStrategy
from app.services.embedding_service import GeminiEmbeddingService
from evaluation import run_benchmark as cli
from test_benchmark_snapshot_integration import synthetic_dataset, snapshot_fixture, snapshot_config


def test_explicit_cli_selection_and_original_defaults(synthetic_dataset, tmp_path, monkeypatch):
    dataset, digest = synthetic_dataset
    captured = []
    monkeypatch.setattr(cli, 'run_batch', lambda c: captured.append(c) or 'unused')
    base = ['--dataset', str(dataset), '--expected-fingerprint', digest, '--output', str(tmp_path/'run')]
    assert cli.main(base) == 0
    assert captured[-1].strategy == 'exact_pgvector_cosine'
    assert cli.main(base + ['--strategy', OrHybridRetrievalStrategy.strategy_id]) == 0
    strategy = runner.benchmark_strategy(captured[-1], Mock(), 'test-model')
    assert isinstance(strategy, HybridRetrievalStrategy)
    assert strategy.strategy_id == 'hybrid_vector_lexical_or_rrf_v1'
    assert strategy.lexical.strategy_id == 'postgres_english_ts_rank_or_v1'
    assert strategy.config.vector_depth == strategy.config.lexical_depth == 20
    assert strategy.config.k == 60
    original = runner.benchmark_strategy(captured[-1].model_copy(update={
        'strategy': 'hybrid_vector_lexical_rrf'}), Mock(), 'test-model')
    assert original.strategy_id == 'hybrid_vector_lexical_rrf'
    assert original.lexical.strategy_id == 'postgres_english_ts_rank'


@pytest.mark.skipif(not os.getenv('DOCUMENT_RETRIEVAL_TEST_DATABASE_URL'), reason='isolated PostgreSQL required')
def test_synthetic_snapshot_or_benchmark_artifact(synthetic_dataset, tmp_path, monkeypatch):
    snapshot, _ = snapshot_fixture(tmp_path, synthetic_dataset)
    before = {p.name: p.read_bytes() for p in snapshot.iterdir()}
    monkeypatch.setattr(GeminiEmbeddingService, '_configured_client',
                        Mock(side_effect=AssertionError('live provider forbidden')))
    monkeypatch.setattr(runner, 'repository_metadata', lambda: {'commit': 'synthetic-fixture'})
    config = snapshot_config(tmp_path, synthetic_dataset, snapshot,
                             strategy=OrHybridRetrievalStrategy.strategy_id)
    artifact = json.loads(runner.run_batch(config).read_text(encoding='utf-8'))
    assert artifact['status'] == 'completed'
    assert artifact['counts']['success'] == 2 and artifact['counts']['failed'] == 0
    assert artifact['disposable_database_removed']
    assert artifact['configuration']['strategy_configuration']['lexical_query_mode'] == 'english_plain_or_v1'
    assert artifact['configuration']['snapshot_replay']['external_embedding_requests'] == 0
    assert artifact['conversation_rows'] == artifact['message_rows'] == 0
    assert all(row['strategy_id'] == config.strategy for row in artifact['results'])
    assert all('components' not in row for row in artifact['results'])
    assert before == {p.name: p.read_bytes() for p in snapshot.iterdir()}


def test_exact_frozen_snapshot_compatibility_and_fail_closed_inputs():
    # Read only the finalized manifest (stable IDs and hashes), never dataset questions/labels.
    directory = Path(__file__).resolve().parents[1]/'evaluation/results/phase35-semantic-development-20261204'
    if not (directory/'manifest.json').exists():
        pytest.skip('optional finalized local snapshot not available')
    manifest = json.loads((directory/'manifest.json').read_text(encoding='utf-8'))
    implementations = dict(manifest['implementation_fingerprints'])
    implementations['benchmark_runner.py'] = hashlib.sha256(Path(runner.__file__).read_bytes()).hexdigest()
    spec = SnapshotSpec(dataset_fingerprint=manifest['dataset_fingerprint'],
        corpus_fingerprint=manifest['corpus_fingerprint'], embedding_model=manifest['embedding']['model'],
        documents=tuple(DocumentSnapshotInput(**x) for x in manifest['expected_documents']),
        queries=tuple(QuerySnapshotInput(**x) for x in manifest['expected_queries']),
        implementation_fingerprints=implementations)
    with pytest.raises(SnapshotError):
        SnapshotReplayProvider(directory, spec=spec)
    compatible = runner.snapshot_replay_spec(directory, spec)
    provider = SnapshotReplayProvider(directory, spec=compatible)
    assert provider.document_count == provider.query_count == 60
    provider.verify_unchanged()
    for altered in (replace(spec, corpus_fingerprint='0'*64),
                    replace(spec, queries=spec.queries[:-1]),
                    replace(spec, embedding_model='wrong')):
        with pytest.raises(SnapshotError):
            SnapshotReplayProvider(directory, spec=runner.snapshot_replay_spec(directory, altered))


def test_unrecognized_snapshot_does_not_get_legacy_compatibility(tmp_path):
    (tmp_path/'manifest.json').write_text('{}', encoding='utf-8')
    spec = Mock()
    assert runner.snapshot_replay_spec(tmp_path, spec) is spec
