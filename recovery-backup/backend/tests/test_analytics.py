from datetime import UTC, datetime
import pytest
from sqlalchemy import text
from app.config import get_settings
from app.models.performance import ChatPerformanceMetric as Metric
from app.models import User
from app.routes import analytics
import test_rbac


@pytest.fixture
def harness(monkeypatch):
    monkeypatch.setenv('METRICS_PERSISTENCE_ENABLED', 'true')
    case = test_rbac.RoleBasedAccessTests()
    case.setUp()
    try:
        yield case
    finally:
        case.tearDown()


@pytest.mark.parametrize('endpoint', ['overview', 'latency', 'tokens', 'retrieval'])
def test_access_and_empty(harness, endpoint):
    url = '/api/admin/analytics/'+endpoint
    assert harness.client.get(url).status_code == 401
    for role in ('hr', 'employee'):
        assert harness.get_as(url, role).status_code == 403
    response = harness.get_as(url, 'admin')
    assert response.status_code == 200
    assert response.json()['requests'] == 0
    assert response.json()['availability'] == 'available'
    with harness.session_factory() as session:
        user = session.get(User, harness.user_ids['admin'])
        user.role_id = harness.role_ids['employee']
        session.commit()
    assert harness.get_as(url, 'admin').status_code == 403


def seed(harness):
    with harness.session_factory() as session:
        for i, duration in enumerate((10, 20, 90)):
            session.add(Metric(created_at=datetime(2026, 11, 20, 12, tzinfo=UTC),
                mode='general' if i == 0 else 'grounded', status_code=500 if i == 2 else 200,
                outcome='error' if i == 2 else 'success', retrieved_chunks=None if i == 0 else i,
                supplied_chunks=None if i == 0 else 1,
                retrieval_config={'strategy':'authorized_exact_cosine_v1', 'top_k':5},
                stages=[{'operation':'http_total', 'duration_ms':duration},
                        {'operation':'llm_generation', 'duration_ms':duration/2,
                         'token_usage': {'input_tokens': 0 if i == 0 else 10 if i == 1 else None}},
                        {'operation':'PRIVATE_SENTINEL', 'duration_ms':99}]))
        session.commit()


RANGE = '?start=2026-11-20T00:00:00Z&end=2026-11-21T00:00:00Z'


def test_math_nulls_filters_and_privacy(harness):
    seed(harness)
    def get(endpoint, suffix=''):
        response = harness.get_as('/api/admin/analytics/'+endpoint+RANGE+suffix, 'admin')
        assert response.status_code == 200
        assert 'PRIVATE_SENTINEL' not in response.text
        assert 'request_id' not in response.text and 'user_id' not in response.text
        return response.json()
    overview = get('overview')
    assert overview['requests'] == 3 and overview['successes'] == 2 and overview['failures'] == 1
    assert overview['client_errors'] == 0 and overview['server_errors'] == 1
    assert overview['success_rate'] == pytest.approx(2/3)
    assert overview['latency_ms']['average'] == 40 and overview['latency_ms']['p95'] == 90
    assert get('overview', '&mode=general')['requests'] == 1
    tokens = get('tokens')
    assert tokens['generation_invocations'] == 3
    assert tokens['input_tokens']['observed'] == 2 and tokens['input_tokens']['total'] == 10
    assert tokens['output_tokens']['observed'] == 0 and tokens['output_tokens']['total'] is None
    latency = get('latency')
    assert latency['daily'][0]['latency_ms']['average'] == 40
    assert len(latency['stages']) == 2
    assert next(s for s in latency['stages'] if s['stage'] == 'http_total')['requests'] == 3
    group, = get('retrieval')['groups']
    assert group['requests'] == 2 and group['retrieved_chunks']['average'] == 1.5
    assert group['supplied_chunks']['total'] == 2


def test_chat_attempt_classification_and_stage_invocations(harness):
    with harness.session_factory() as session:
        for status, mode, stages, config in (
            (200, 'general', [{'operation':'http_total','duration_ms':10},
                              {'operation':'authorization','duration_ms':2},
                              {'operation':'authorization','duration_ms':3}], None),
            (422, 'unknown', [{'operation':'http_total','duration_ms':20}], None),
            (429, 'grounded', [{'operation':'http_total','duration_ms':30},
                               {'operation':'authorization','duration_ms':4}], None),
            (502, 'grounded', [{'operation':'http_total','duration_ms':40},
                               {'operation':'query_embedding','duration_ms':5}],
             {'strategy':'authorized_exact_cosine_v1'}),
        ):
            session.add(Metric(created_at=datetime(2026, 11, 20, 12, tzinfo=UTC),
                mode=mode, status_code=status, outcome='error' if status >= 400 else 'success',
                stages=stages, retrieval_config=config))
        session.commit()
    def get(name, suffix=''):
        response = harness.get_as('/api/admin/analytics/'+name+RANGE+suffix, 'admin')
        assert response.status_code == 200
        return response.json()
    overview = get('overview')
    assert (overview['requests'], overview['successes'], overview['client_errors'], overview['server_errors']) == (4, 1, 2, 1)
    assert overview['latency_ms']['average'] == 25
    assert overview['latency_ms']['p50'] == 20
    assert overview['latency_ms']['p95'] == 40
    auth = next(s for s in get('latency')['stages'] if s['stage'] == 'authorization')
    assert auth['requests'] == 2 and auth['latency_ms']['observed'] == 3
    retrieval = get('retrieval')
    assert retrieval['not_attempted_requests'] == 1
    assert len(retrieval['groups']) == 1 and retrieval['groups'][0]['requests'] == 1
    assert get('overview', '&mode=general')['requests'] == 1


def test_retrieval_results_without_strategy_are_unknown_not_unattempted(harness):
    with harness.session_factory() as session:
        session.add(Metric(created_at=datetime(2026, 11, 20, 12, tzinfo=UTC),
            mode='grounded', status_code=200, outcome='success', retrieved_chunks=0,
            retrieval_config=None, stages=[{'operation':'http_total','duration_ms':3}]))
        session.commit()
    response = harness.get_as('/api/admin/analytics/retrieval'+RANGE, 'admin')
    assert response.status_code == 200
    result = response.json()
    assert result['not_attempted_requests'] == 0
    assert result['groups'][0]['configuration']['strategy'] is None
    assert result['groups'][0]['retrieved_chunks']['total'] == 0


@pytest.mark.parametrize('query', ['?start=invalid', '?mode=admin',
    '?start=2026-11-20T00:00:00&end=2026-11-21T00:00:00Z',
    '?start=2026-11-21T00:00:00Z&end=2026-11-20T00:00:00Z',
    '?start=2026-01-01T00:00:00Z&end=2026-11-20T00:00:00Z'])
def test_invalid_filters(harness, query):
    assert harness.get_as('/api/admin/analytics/overview'+query, 'admin').status_code == 422


def test_disabled_unavailable_and_row_bound(harness, monkeypatch):
    seed(harness)
    monkeypatch.setattr(analytics, 'MAX_ROWS', 2)
    assert harness.get_as('/api/admin/analytics/overview'+RANGE, 'admin').status_code == 422
    monkeypatch.setenv('METRICS_PERSISTENCE_ENABLED', 'false')
    get_settings.cache_clear()
    assert harness.get_as('/api/admin/analytics/overview', 'admin').json()['availability'] == 'disabled'
    monkeypatch.setenv('METRICS_PERSISTENCE_ENABLED', 'true')
    get_settings.cache_clear()
    Metric.__table__.drop(harness.engine)
    response = harness.get_as('/api/admin/analytics/tokens', 'admin')
    assert response.status_code == 200 and response.json()['availability'] == 'unavailable'
    assert response.json()['input_tokens']['total'] is None


def test_timestamp_query_plan_uses_index(harness):
    with harness.engine.connect() as connection:
        plan = connection.execute(text("EXPLAIN QUERY PLAN SELECT created_at FROM chat_performance_metrics WHERE created_at >= '2026-11-20' AND created_at < '2026-11-21' ORDER BY created_at LIMIT 10001")).all()
    assert 'ix_chat_performance_metrics_created_at' in str(plan)
