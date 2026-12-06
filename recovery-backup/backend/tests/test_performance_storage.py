import asyncio
from unittest.mock import Mock
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from starlette.requests import Request
from starlette.responses import Response
from app.config import get_settings
from app.middleware import performance as perf
from app.services import performance_storage as storage
from app.models.performance import ChatPerformanceMetric
from datetime import UTC, datetime, timedelta


@pytest.mark.parametrize('enabled', [False, True])
@pytest.mark.parametrize('fails', [False, True])
def test_collection_and_storage(monkeypatch, enabled, fails):
    monkeypatch.setenv('METRICS_PERSISTENCE_ENABLED', str(enabled))
    monkeypatch.setenv('COMPANYOS_PERFORMANCE_LOGGING', 'false')
    get_settings.cache_clear()
    captured = []
    monkeypatch.setattr(storage, 'submit', captured.append)
    async def run():
        async def handler(request):
            perf.set_chat_mode('general')
            with perf.stage('llm_generation', token_usage={'input_tokens': None, 'output_tokens': 0}):
                if fails:
                    raise RuntimeError('SECRET')
            return Response('SECRET')
        request = Request({'type': 'http', 'method': 'POST', 'path': '/api/chat', 'headers': [(b'x-request-id', b'PRIVATE-ID')]})
        try:
            await perf.ChatPerformanceMiddleware(None).dispatch(request, handler)
        except RuntimeError:
            assert fails
    try:
        asyncio.run(run())
        assert len(captured) == int(enabled)
        if enabled:
            payload = captured[0]
            assert payload['status_code'] == (500 if fails else 200)
            assert payload['stages'][0]['token_usage'] == {'input_tokens': None, 'output_tokens': 0}
            assert 'SECRET' not in str(payload) and 'PRIVATE-ID' not in str(payload)
            engine = create_engine('sqlite://')
            ChatPerformanceMetric.__table__.create(engine)
            factory = sessionmaker(engine)
            storage.persist(payload, factory)
            with factory() as session:
                row = session.scalar(select(ChatPerformanceMetric))
                assert row.mode == 'general' and row.model is None
                assert row.stages[0]['token_usage']['input_tokens'] is None
            engine.dispose()
    finally:
        get_settings.cache_clear()


def test_storage_failure_is_contained():
    storage.persist({}, Mock(side_effect=RuntimeError('sensitive storage failure')))


def test_retention_preserves_recent_rows():
    engine = create_engine('sqlite://')
    ChatPerformanceMetric.__table__.create(engine)
    factory = sessionmaker(engine)
    try:
        for age in (0, 400):
            storage.persist(dict(created_at=datetime.now(UTC)-timedelta(days=age),
                mode='unknown', status_code=401, outcome='error', stages=[]), factory)
        assert storage.prune(factory) == 1
        with factory() as session:
            assert len(session.scalars(select(ChatPerformanceMetric)).all()) == 1
    finally:
        engine.dispose()


def test_submission_failure_preserves_response(monkeypatch):
    monkeypatch.setenv('METRICS_PERSISTENCE_ENABLED', 'true')
    get_settings.cache_clear()
    monkeypatch.setattr(storage, 'submit', Mock(side_effect=RuntimeError('sink unavailable')))
    async def run():
        async def handler(request):
            return Response(status_code=200)
        return await perf.ChatPerformanceMiddleware(None).dispatch(
            Request({'type': 'http', 'method': 'POST', 'path': '/api/chat', 'headers': []}), handler)
    try:
        assert asyncio.run(run()).status_code == 200
    finally:
        get_settings.cache_clear()


def test_disabled_submission_does_not_schedule(monkeypatch):
    monkeypatch.setenv('METRICS_PERSISTENCE_ENABLED', 'false')
    get_settings.cache_clear()
    submit = Mock()
    monkeypatch.setattr(storage._writer, 'submit', submit)
    try:
        storage.submit({})
        submit.assert_not_called()
    finally:
        get_settings.cache_clear()


def test_only_chat_requests_submit_one_row(monkeypatch):
    monkeypatch.setenv('METRICS_PERSISTENCE_ENABLED', 'true')
    get_settings.cache_clear()
    captured = []
    monkeypatch.setattr(storage, 'submit', captured.append)
    async def run():
        async def handler(request):
            return Response(status_code=422 if request.url.path == '/api/chat' else 200)
        middleware = perf.ChatPerformanceMiddleware(None)
        for path, method in (('/api/admin/analytics/overview', 'GET'),
                             ('/api/chat', 'OPTIONS'), ('/api/chat', 'POST')):
            await middleware.dispatch(Request({'type':'http', 'method':method,
                'path':path, 'headers':[]}), handler)
    try:
        asyncio.run(run())
        assert len(captured) == 1
        assert all(row['status_code'] == 422 for row in captured)
        assert all(len([s for s in row['stages'] if s['operation'] == 'http_total']) == 1 for row in captured)
    finally:
        get_settings.cache_clear()
