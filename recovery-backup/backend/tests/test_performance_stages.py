from types import SimpleNamespace
from unittest.mock import Mock, patch
import pytest
from app.middleware.performance import request_id_var
from app.services import llm_service
from google.genai import types
import asyncio
import threading
import re
from starlette.requests import Request
from starlette.responses import Response
from app.middleware import performance as perf


def middleware_request(identifier):
    return Request({'type': 'http', 'method': 'POST', 'path': '/api/chat',
                    'headers': [(b'x-request-id', identifier.encode('latin-1')),
                                (b'authorization', b'Bearer CREDENTIAL_SENTINEL')]})


@pytest.mark.parametrize('identifier', ['safe-ID_123', 'a' * 64, '', 'a' * 65,
                                       'evil\r\nforged-log', 'evil\tvalue', 'é', 'a b', 'a"b'])
def test_correlation_id_validation(identifier, caplog):
    async def run():
        async def next_handler(request):
            return Response()
        return await perf.ChatPerformanceMiddleware(None).dispatch(middleware_request(identifier), next_handler)
    with caplog.at_level('INFO', logger='companyos.performance'):
        response = asyncio.run(run())
    actual = response.headers['x-request-id']
    if re.fullmatch(r'[A-Za-z0-9_-]{1,64}', identifier):
        assert actual == identifier
    else:
        assert re.fullmatch(r'[0-9a-f]{32}', actual)
    assert caplog.records[-1].request_id == actual
    assert 'CREDENTIAL_SENTINEL' not in str(caplog.records[-1].__dict__)


@pytest.mark.parametrize('fails', [False, True])
def test_overlapping_requests_are_isolated_and_cleaned_up(caplog, monkeypatch, fails):
    monkeypatch.setenv('COMPANYOS_PERFORMANCE_LOGGING', 'true')
    barrier = threading.Barrier(2)
    objects = []
    clocks = {'overlap-a': iter([0, 100, 300, 1000]),
              'overlap-b': iter([0, 500, 1500, 3000])}
    monkeypatch.setattr(perf.time, 'perf_counter_ns', lambda: next(clocks[perf.request_id_var.get()]))
    async def request(identifier, mode, count):
        original = (perf.request_id_var.get(), perf.metrics_var.get(), perf.mode_var.get())
        async def next_handler(req):
            def worker():
                objects.append(perf.metrics_var.get())
                perf.set_chat_mode(mode)
                if count is not None:
                    perf.record_retrieved_count(count)
                    perf.record_supplied_count(count - 1)
                with perf.stage('llm_generation', token_usage={**EMPTY_USAGE, 'total_tokens': count}):
                    barrier.wait(timeout=5)
                    if fails and identifier == 'overlap-b':
                        raise RuntimeError('FAILURE_SENTINEL')
                return Response()
            return await asyncio.to_thread(worker)
        try:
            await perf.ChatPerformanceMiddleware(None).dispatch(middleware_request(identifier), next_handler)
        except RuntimeError as error:
            assert fails and identifier == 'overlap-b'
            assert str(error) == 'FAILURE_SENTINEL'
        finally:
            assert (perf.request_id_var.get(), perf.metrics_var.get(), perf.mode_var.get()) == original
    async def run():
        await asyncio.gather(request('overlap-a', 'general', None), request('overlap-b', 'grounded', 3))
    with caplog.at_level('INFO', logger='companyos.performance'):
        asyncio.run(run())
    assert objects[0] is not objects[1]
    for identifier, mode, count, elapsed in [('overlap-a', 'general', None, .0002), ('overlap-b', 'grounded', 3, .001)]:
        records = [r for r in caplog.records if getattr(r, 'request_id', None) == identifier]
        assert len(records) == 2
        generation, total = records
        assert generation.duration_ms == pytest.approx(elapsed)
        assert all(r.mode == mode and r.retrieved_chunks == count for r in records)
        assert all(r.supplied_chunks == (None if count is None else count - 1) for r in records)
        assert generation.token_usage == {**EMPTY_USAGE, 'total_tokens': count}
        assert total.token_usage is None
        assert all(r.status_code == (500 if fails and count else 200) for r in records)
    assert 'FAILURE_SENTINEL' not in str([r.__dict__ for r in caplog.records])


@pytest.mark.parametrize('disabled', [False, True])
@pytest.mark.parametrize('fails', [False, True])
def test_disabled_or_broken_logging_preserves_results_and_cleanup(monkeypatch, caplog, disabled, fails):
    monkeypatch.setenv('COMPANYOS_PERFORMANCE_LOGGING', 'false' if disabled else 'true')
    sink = Mock(side_effect=RuntimeError('broken logging sink'))
    monkeypatch.setattr(perf.logger, 'info', sink)
    async def run():
        async def next_handler(request):
            with perf.stage('authorization'):
                if fails:
                    raise PermissionError('original denial')
            return Response(status_code=201)
        original = (perf.request_id_var.get(), perf.metrics_var.get(), perf.mode_var.get())
        try:
            if fails:
                with pytest.raises(PermissionError, match='original denial'):
                    await perf.ChatPerformanceMiddleware(None).dispatch(middleware_request('sink-test'), next_handler)
            else:
                response = await perf.ChatPerformanceMiddleware(None).dispatch(middleware_request('sink-test'), next_handler)
                assert response.status_code == 201
        finally:
            assert (perf.request_id_var.get(), perf.metrics_var.get(), perf.mode_var.get()) == original
    asyncio.run(run())
    assert sink.call_count == (0 if disabled else 2)
    assert not [r for r in caplog.records if r.name == 'companyos.performance']


EMPTY_USAGE = dict(input_tokens=None, output_tokens=None, total_tokens=None,
                   cached_tokens=None, reasoning_tokens=None)


@pytest.mark.parametrize('grounded', [False, True])
@pytest.mark.parametrize('metadata, expected', [
    (types.GenerateContentResponseUsageMetadata(
        prompt_token_count=100, candidates_token_count=20, total_token_count=127,
        cached_content_token_count=40, thoughts_token_count=7),
     dict(input_tokens=100, output_tokens=20, total_tokens=127, cached_tokens=40, reasoning_tokens=7)),
    (types.GenerateContentResponseUsageMetadata(
        prompt_token_count=0, candidates_token_count=0, total_token_count=0,
        cached_content_token_count=0, thoughts_token_count=0),
     dict.fromkeys(EMPTY_USAGE, 0)),
    (None, EMPTY_USAGE),
    (types.GenerateContentResponseUsageMetadata(prompt_token_count=12, candidates_token_count=3),
     {**EMPTY_USAGE, 'input_tokens': 12, 'output_tokens': 3}),
    (SimpleNamespace(prompt_token_count=True, candidates_token_count=-1,
                     total_token_count='private metadata', thoughts_token_count=1.5), EMPTY_USAGE),
])
def test_provider_usage_metadata(caplog, monkeypatch, grounded, metadata, expected):
    monkeypatch.setenv('COMPANYOS_PERFORMANCE_LOGGING', 'true')
    response = SimpleNamespace(text='{"answer":"synthetic","citation_ids":[]}' if grounded else 'synthetic', usage_metadata=metadata)
    generate = Mock(return_value=response)
    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate))
    token = request_id_var.set('usage-test')
    try:
        with patch.object(llm_service, '_get_client', return_value=client), caplog.at_level('INFO', logger='companyos.performance'):
            if grounded:
                llm_service.generate_grounded_response('private prompt', [])
            else:
                llm_service.generate_response('private prompt')
        records = [r for r in caplog.records if r.name == 'companyos.performance']
        generation, = [r for r in records if r.operation == 'llm_generation']
        assert generation.token_usage == expected
        assert generation.request_id == 'usage-test'
        assert all(r.token_usage is None for r in records if r.operation != 'llm_generation')
        assert 'private' not in str([r.__dict__ for r in records])
        generate.assert_called_once()
    finally:
        request_id_var.reset(token)


@pytest.mark.parametrize('grounded', [False, True])
def test_usage_is_local_to_each_generation_attempt(caplog, monkeypatch, grounded):
    import httpx
    monkeypatch.setenv('COMPANYOS_PERFORMANCE_LOGGING', 'true')
    content = '{"answer":"synthetic","citation_ids":[]}' if grounded else 'synthetic'
    generate = Mock(side_effect=[
        SimpleNamespace(text=content, usage_metadata=types.GenerateContentResponseUsageMetadata(total_token_count=42)),
        httpx.ReadTimeout('private failure'),
        SimpleNamespace(text=content),
    ])
    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate))
    token = request_id_var.set('attempt-test')
    try:
        with patch.object(llm_service, '_get_client', return_value=client), caplog.at_level('INFO', logger='companyos.performance'):
            def call():
                return llm_service.generate_grounded_response('private prompt', []) if grounded else llm_service.generate_response('private prompt')
            call()
            with pytest.raises(llm_service.LLMProviderError):
                call()
            call()
        records = [r for r in caplog.records if getattr(r, 'operation', None) == 'llm_generation']
        assert [r.token_usage for r in records] == [{**EMPTY_USAGE, 'total_tokens': 42}, EMPTY_USAGE, EMPTY_USAGE]
        assert [r.status_code for r in records] == [200, 500, 200]
        assert all(r.request_id == 'attempt-test' for r in records)
        assert generate.call_count == 3  # No implicit retries or token-count calls.
        assert 'private' not in str([r.__dict__ for r in records])
    finally:
        request_id_var.reset(token)

@pytest.mark.parametrize('grounded', [False, True])
@pytest.mark.parametrize('fails', [False, True])
def test_real_generation_stages(caplog, grounded, fails):
    import httpx
    client = SimpleNamespace(models=SimpleNamespace(generate_content=Mock()))
    client.models.generate_content.return_value = SimpleNamespace(text='{"answer":"synthetic","citation_ids":[]}' if grounded else 'synthetic')
    if fails:
        client.models.generate_content.side_effect = httpx.ReadTimeout('sensitive')
    token = request_id_var.set('stage-test')
    try:
        with patch.object(llm_service, '_get_client', return_value=client), caplog.at_level('INFO', logger='companyos.performance'):
            operation = lambda: llm_service.generate_grounded_response('private prompt', []) if grounded else llm_service.generate_response('private prompt')
            if fails:
                with pytest.raises(llm_service.LLMProviderError): operation()
            else:
                operation()
        records = [r for r in caplog.records if r.name == 'companyos.performance']
        assert {r.operation for r in records} == {'prompt_construction', 'llm_generation'}
        assert all(r.request_id == 'stage-test' and r.duration_ms >= 0 for r in records)
        assert all(r.mode == ('grounded' if grounded else 'general') for r in records)
        assert records[-1].status_code == (500 if fails else 200)
        assert 'private prompt' not in caplog.text and 'sensitive' not in caplog.text
    finally:
        request_id_var.reset(token)
