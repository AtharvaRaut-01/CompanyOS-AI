from types import SimpleNamespace
from unittest.mock import Mock
from contextlib import contextmanager
import json

import httpx
import pytest

from app.config import Settings
from app.services.benchmark_live_provider import BudgetedGeminiEmbeddingService
from app.services.benchmark_runner import BatchConfig
from app.services import benchmark_runner as runner
from app.services.embedding_service import EmbeddingServiceError
from test_benchmark_runner import DATASET, FINGERPRINT


def settings(**overrides):
    options=dict(DATABASE_URL=None, GEMINI_API_KEY='test-only',
                 DOCUMENT_EMBEDDING_MAX_RETRIES=1, DOCUMENT_EMBEDDING_RETRY_BACKOFF_SECONDS=0)
    options.update(overrides)
    return Settings(_env_file=None, **options)


def client(values=None, side_effect=None):
    response = SimpleNamespace(embeddings=[SimpleNamespace(values=values or [1.0]*768)])
    return SimpleNamespace(models=SimpleNamespace(embed_content=Mock(return_value=response, side_effect=side_effect)))


def test_live_requires_explicit_scope_budget_and_mode(tmp_path):
    base=dict(dataset=DATASET, expected_fingerprint=FINGERPRINT, output=tmp_path/'result', provider='gemini-live')
    for extras in ({}, {'live_opt_in':True}, {'live_opt_in':True,'maximum_requests':5},
                   {'live_opt_in':True,'maximum_requests':5,'smoke_document_ids':['strategy']}):
        with pytest.raises(ValueError):BatchConfig(**base,**extras)
    valid=dict(live_opt_in=True,maximum_requests=5,smoke_document_ids=['strategy'],
               question_ids=['veyra-q007','veyra-q004','veyra-q029'])
    assert BatchConfig(**base,**valid).provider=='gemini-live'
    with pytest.raises(ValueError):BatchConfig(**base,**valid,mode='retrieval_and_generation')


def test_full_development_requires_exact_frozen_scope(tmp_path):
    base=dict(dataset=DATASET,expected_fingerprint=FINGERPRINT,output=tmp_path/'full',
              provider='gemini-live',live_opt_in=True,full_development=True,maximum_requests=132)
    assert BatchConfig(**base).full_development
    for extra in (dict(maximum_requests=133),dict(maximum_requests=0),dict(limit=59),
                  dict(top_k=3),dict(question_ids=['veyra-q007']),dict(smoke_document_ids=['strategy']),
                  dict(mode='retrieval_and_generation'),dict(split='test',allow_held_out=True)):
        with pytest.raises(ValueError):BatchConfig(**(base|extra))


def test_132_attempt_shared_cap_with_mock_transport():
    c=client()
    p=BudgetedGeminiEmbeddingService(settings=settings(),client=c,maximum_requests=132)
    assert len(p.embed_texts(['chunk']*60,document_title='doc'))==60
    assert len(p.embed_texts(['query']*60,document_title='none'))==60
    assert len(p.embed_texts(['query']*12,document_title='none'))==12
    with pytest.raises(EmbeddingServiceError):p.embed_texts(['extra'],document_title='none')
    assert c.models.embed_content.call_count==132
    assert p.budget_metadata()['prevented']==1


def test_budget_reserved_before_each_dispatch_and_no_hidden_retry():
    c=client()
    p=BudgetedGeminiEmbeddingService(settings=settings(),client=c,maximum_requests=2,sleep=lambda _:None)
    assert len(p.embed_texts(['a','b'],document_title='doc'))==2
    with pytest.raises(EmbeddingServiceError,match='budget exhausted'):
        p.embed_texts(['c'],document_title='doc')
    assert c.models.embed_content.call_count==2
    assert p.budget_metadata()['attempted']==2
    assert p.budget_metadata()['prevented']==1


def test_missing_key_fails_before_dispatch():
    p=BudgetedGeminiEmbeddingService(settings=settings(GEMINI_API_KEY=None),maximum_requests=1)
    with pytest.raises(EmbeddingServiceError):p.embed_texts(['x'],document_title='doc')
    assert p.attempted==0


def test_retry_consumes_second_budget_unit():
    response=SimpleNamespace(embeddings=[SimpleNamespace(values=[1.0]*768)])
    c=client(side_effect=[httpx.ConnectError('mock transient'),response])
    p=BudgetedGeminiEmbeddingService(settings=settings(),client=c,maximum_requests=2,sleep=lambda _:None)
    assert len(p.embed_texts(['x'],document_title='doc')[0])==768
    assert p.budget_metadata()==dict(embedding_inputs=1,maximum_requests=2,attempted=2,
                                     successful=1,failed=1,prevented=0,retries=1)
    with pytest.raises(EmbeddingServiceError):p.embed_texts(['y'],document_title='doc')
    assert c.models.embed_content.call_count==2


def test_preparation_failure_preserves_request_counters(tmp_path, monkeypatch):
    monkeypatch.setenv('GEMINI_API_KEY','mock-only')
    monkeypatch.setattr(runner,'repository_metadata',lambda:{'commit':'mock'})
    class Connection:
        def scalar(self, query):return 'mock-version'
    @contextmanager
    def connect():yield Connection()
    @contextmanager
    def disposable():yield SimpleNamespace(connect=connect), {'isolation':'mock'}
    monkeypatch.setattr(runner,'disposable_database',disposable)
    def fail_prepare(engine,dataset,config,storage,on_provider=None):
        p=BudgetedGeminiEmbeddingService(settings=settings(),client=client(),maximum_requests=5)
        on_provider(p)
        p.embed_texts(['source'],document_title='strategy')
        raise RuntimeError('mock preparation failure')
    monkeypatch.setattr(runner,'prepare_corpus',fail_prepare)
    cfg=BatchConfig(dataset=DATASET,expected_fingerprint=FINGERPRINT,output=tmp_path/'run',
                    provider='gemini-live',live_opt_in=True,maximum_requests=5,
                    smoke_document_ids=['strategy'],question_ids=['veyra-q007','veyra-q004','veyra-q029'])
    with pytest.raises(RuntimeError,match='benchmark_run_incomplete'):
        runner.run_batch(cfg)
    artifact=json.loads((cfg.output/'run.json').read_text())
    assert artifact['provider_requests']==dict(embedding_inputs=1,maximum_requests=5,
        attempted=1,successful=1,failed=0,prevented=0,retries=0)


@pytest.mark.parametrize('values', [[1.0]*767,[float('nan')]*768,[0.0]*768])
def test_invalid_vectors_are_not_usable(values):
    c=client(values=values)
    p=BudgetedGeminiEmbeddingService(settings=settings(),client=c,maximum_requests=1)
    if values == [0.0]*768:
        with pytest.raises(EmbeddingServiceError):p.embed_texts(['x'],document_title='doc')
    else:
        with pytest.raises(EmbeddingServiceError):p.embed_texts(['x'],document_title='doc')
