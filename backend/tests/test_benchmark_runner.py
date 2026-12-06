from contextlib import contextmanager
import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import uuid

import pytest

from app.services import benchmark_runner as runner
from app.services.benchmark_dataset import load_dataset
from app.services.benchmark_executor import BenchmarkAuthorizationError
from app.services.benchmark_isolation import IsolationError
from app.services.llm_service import LLMProviderError

DATASET = Path(__file__).resolve().parents[1] / 'evaluation/datasets/enterprise_v1/evaluation_manifest.json'
FINGERPRINT = '99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a'


def config(tmp_path, **kwargs):
    return runner.BatchConfig(dataset=DATASET, output=tmp_path/'result', expected_fingerprint=FINGERPRINT, **kwargs)


@pytest.mark.parametrize('options', [dict(top_k=0), dict(top_k=True), dict(repetitions=0),
    dict(limit=0), dict(provider='live'), dict(strategy='hybrid'), dict(split='test'),
    dict(allow_held_out=True), dict(roles=['superuser'])])
def test_invalid_config(tmp_path, options):
    with pytest.raises(ValueError):
        config(tmp_path, **options)


def test_fingerprint_required_and_corpus_output_refused(tmp_path):
    with pytest.raises(ValueError):
        runner.BatchConfig(dataset=DATASET, output=tmp_path)
    with pytest.raises(ValueError):
        runner.BatchConfig(dataset=DATASET, output=tmp_path, expected_fingerprint='wrong')
    with pytest.raises(ValueError):
        runner.BatchConfig(dataset=DATASET, output=DATASET.parent/'result', expected_fingerprint=FINGERPRINT)


def test_deterministic_selection_filters_limits_and_opt_in(tmp_path):
    data = load_dataset(DATASET)
    cfg = config(tmp_path, seed=23, limit=4, roles=['employee'])
    selected = runner.select_questions(data, cfg)
    assert len(selected) == 4
    assert selected == runner.select_questions(data, cfg)
    assert all(q.split == 'development' and q.role == 'employee' for q in selected)
    # Final protocol requires complete, explicitly authorized snapshot replay;
    # the earlier arbitrary held-out subset configuration must now fail closed.
    with pytest.raises(ValueError, match='explicit frozen test replay configuration required'):
        config(tmp_path, split='test', allow_held_out=True, limit=1)
    cat = runner.select_questions(data, config(tmp_path, categories=['numerical']))
    assert all(q.category == 'numerical' for q in cat)


@pytest.mark.parametrize('options', [dict(question_ids=['missing']), dict(categories=['missing']),
                                    dict(question_ids=['veyra-q001'])])
def test_invalid_filters_fail_before_run(tmp_path, options):
    with pytest.raises(ValueError):
        runner.select_questions(load_dataset(DATASET), config(tmp_path, **options))


def test_wrong_fingerprint_fails_before_container(tmp_path, monkeypatch):
    launch = Mock()
    monkeypatch.setattr(runner, 'disposable_database', launch)
    with pytest.raises(ValueError, match='fingerprint'):
        runner.run_batch(config(tmp_path).model_copy(update={'expected_fingerprint': '0'*64}))
    launch.assert_not_called()


def test_hash_vectors_are_deterministic_nonzero_and_finite():
    provider = runner.DeterministicProvider()
    a = provider.embed_texts(['source'], document_title='title')[0]
    assert a == provider.embed_texts(['source'], document_title='title')[0]
    assert len(a) == 768 and abs(sum(x*x for x in a)-1) < 1e-12
    assert a != provider.embed_texts(['another'], document_title='title')[0]


@pytest.mark.parametrize('changes', [dict(is_active=False), dict(is_verified=False), dict(must_change_password=True), dict(role=SimpleNamespace(name='admin'))])
def test_trusted_identity_state_is_checked(changes):
    user = SimpleNamespace(is_active=True, is_verified=True, must_change_password=False, role=SimpleNamespace(name='employee'))
    for key, value in changes.items():
        setattr(user, key, value)
    session = Mock()
    session.scalar.return_value = user
    with pytest.raises(BenchmarkAuthorizationError):
        runner.resolve_user(session, {'employee': uuid.uuid4()}, 'employee')


def test_failure_continuation_new_transactions_and_no_ground_truth(tmp_path, monkeypatch):
    sessions, queries, persisted = [], [], []
    user = SimpleNamespace(id=uuid.uuid4())
    monkeypatch.setattr(runner, 'resolve_user', lambda *args: user)
    monkeypatch.setattr(runner, 'BenchmarkExecutionRequest', lambda **kwargs: SimpleNamespace(**kwargs))
    monkeypatch.setattr(runner, 'serialize_result', lambda *args: dict(status='success', outcome='retrieved', answer=None, abstained=None))

    @contextmanager
    def factory():
        session = Mock()
        sessions.append(session)
        yield session

    class Executor:
        def execute(self, session, *, request):
            assert sessions[-1] is session
            assert all(s.rollback.call_count == 1 for s in sessions[:-1])
            assert set(vars(request)) == {'query', 'user', 'top_k', 'mode'}
            queries.append(request.query)
            if len(queries) == 1:
                raise LLMProviderError('do-not-expose-credential-canary')
            return object()

    questions = [SimpleNamespace(question_id=str(i), text='question ' + str(i), role='employee', split='development',
                                  category='direct_fact', expected_answer='GROUND_TRUTH_CANARY') for i in range(2)]
    rows = runner.execute_questions(factory, {}, questions, config(tmp_path), Executor(), [],
                                     lambda rows, status: persisted.append(json.dumps(rows)))
    assert [r['status'] for r in rows] == ['failed', 'success']
    assert queries == ['question 0', 'question 1']
    assert all(s.rollback.call_count == 1 for s in sessions)
    assert 'credential-canary' not in json.dumps(rows) and 'GROUND_TRUTH_CANARY' not in json.dumps(rows)


def test_incomplete_artifact_no_overwrite_and_no_credentials(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, 'repository_metadata', lambda: {'commit': 'test', 'tracked_dirty': False})

    @contextmanager
    def blocked():
        raise IsolationError('SECRET_CONNECTION_STRING')
        yield

    monkeypatch.setattr(runner, 'disposable_database', blocked)
    cfg = config(tmp_path, limit=1)
    with pytest.raises(RuntimeError):
        runner.run_batch(cfg)
    path = cfg.output/'run.json'
    before = path.read_bytes()
    artifact = json.loads(before)
    assert artifact['status'] == 'incomplete' and artifact['counts']['skipped'] == 1
    assert b'SECRET_CONNECTION_STRING' not in before
    with pytest.raises(FileExistsError):
        runner.run_batch(cfg)
    assert path.read_bytes() == before


def test_configuration_hash_is_canonical():
    assert runner.fingerprint({'a': 1, 'b': 2}) == runner.fingerprint({'b': 2, 'a': 1})
    assert runner.fingerprint({'a': 1}) != runner.fingerprint({'a': 2})


@pytest.mark.skipif(not os.getenv('DOCUMENT_RETRIEVAL_TEST_DATABASE_URL'), reason='isolated integration verification not enabled')
def test_real_offline_batches_provision_mapping_authorization_and_artifacts(tmp_path, monkeypatch):
    # Still creates its OWN disposable container; the integration URL is only an opt-in flag.
    from google import genai
    monkeypatch.setattr(genai, 'Client', Mock(side_effect=AssertionError('external provider forbidden')))
    from app.services.embedding_service import GeminiEmbeddingService
    monkeypatch.setattr(GeminiEmbeddingService, '_configured_client', Mock(side_effect=AssertionError('live embedding forbidden')))
    artifacts = []
    for iteration, mode in enumerate(('retrieval_only', 'retrieval_only', 'retrieval_and_generation')):
        cfg = runner.BatchConfig(dataset=DATASET, expected_fingerprint=FINGERPRINT, output=tmp_path/str(iteration),
                                 question_ids=['veyra-q007', 'veyra-q004', 'veyra-q029'], mode=mode)
        path = runner.run_batch(cfg)
        artifact = json.loads(path.read_text())
        artifacts.append(artifact)
        assert artifact['status'] == 'completed' and artifact['counts']['success'] == 3
        assert artifact['counts']['failed'] == artifact['counts']['skipped'] == 0
        assert artifact['corpus']['documents'] == 30 and artifact['corpus']['words'] == 30695
        assert artifact['corpus']['chunks'] > 30
        assert artifact['conversation_rows'] == artifact['message_rows'] == 0
        assert artifact['disposable_database_removed']
        docs = {d['runtime_document_id']: d for d in artifact['corpus']['mapping']}
        assert len({s for d in docs.values() for s in d['sources']}) == 181
        assert all(d['dataset_version'] == '2' for d in docs.values())
        allowed = {'employee': {'COMPANY'}, 'hr': {'COMPANY','HR_ONLY'}, 'admin': {'COMPANY','HR_ONLY','PRIVATE'}}
        for row in artifact['results']:
            assert row['status'] == 'success'
            for item in row['retrieved_evidence']:
                assert item['score']['score_type'] == 'cosine_distance'
                for passage in item['passages']:
                    assert docs[passage['runtime_source']['document_id']]['visibility'] in allowed[row['role']]
                    assert passage['mapping']['source_overlaps']
            if mode == 'retrieval_only':
                assert row['answer'] is None and row['abstained'] is None and row['supplied_evidence'] == []
                assert row['latency_ns']['generation_ns'] is None
            else:
                assert row['citations'] and row['supplied_evidence'] and row['abstained'] is False
        raw = path.read_text()
        for forbidden in ('postgresql+psycopg://', 'POSTGRES_PASSWORD', 'GEMINI_API_KEY', 'expected_answer', 'relevant_source_ids', 'password_hash'):
            assert forbidden not in raw
    assert artifacts[0]['run_id'] != artifacts[1]['run_id']
    assert artifacts[0]['configuration_fingerprint'] == artifacts[1]['configuration_fingerprint']
    assert artifacts[0]['configuration_fingerprint'] != artifacts[2]['configuration_fingerprint']
