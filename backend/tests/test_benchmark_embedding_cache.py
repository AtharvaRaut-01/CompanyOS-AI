import json
from types import SimpleNamespace
from unittest.mock import Mock
import httpx
import pytest

from app.services.benchmark_embedding_cache import EmbeddingCache
from app.services.benchmark_live_provider import BudgetedGeminiEmbeddingService
from app.services.embedding_service import EmbeddingServiceError
from app.config import Settings


def provider(path, side_effect=None, model='mock-model'):
    response=SimpleNamespace(embeddings=[SimpleNamespace(values=[1.0]*768)])
    dispatch=Mock(return_value=response,side_effect=side_effect)
    service=BudgetedGeminiEmbeddingService(maximum_requests=5,cache_path=path,
        client=SimpleNamespace(models=SimpleNamespace(embed_content=dispatch)),
        settings=Settings(_env_file=None,DATABASE_URL=None,GEMINI_API_KEY='fake',
            GEMINI_EMBEDDING_MODEL=model,DOCUMENT_EMBEDDING_MAX_RETRIES=0))
    return service,dispatch,response


def test_interrupted_run_recovers_only_missing_inputs(tmp_path):
    path=tmp_path/'cache.sqlite'
    first,dispatch,response=provider(path)
    dispatch.side_effect=[response,response,httpx.ReadTimeout('secret body must not appear')]
    with pytest.raises(EmbeddingServiceError):
        first.embed_texts(['one','two','three'],document_title='doc')
    assert first.cache.writes==2
    second,dispatch,_=provider(path)
    assert len(second.embed_texts(['one','two','three'],document_title='doc'))==3
    assert dispatch.call_count==1 and second.attempted==1
    assert second.cache.hits==2 and second.cache.writes==1
    serialized=json.dumps(first.recovery_metadata())
    assert 'secret body' not in serialized and 'timeout' in serialized
    assert first.diagnostics[0]['retry_attempt']==1


def test_content_model_and_stage_isolation(tmp_path):
    p,call,_=provider(tmp_path/'cache.sqlite')
    p.embed_texts(['one'],document_title='doc')
    p.embed_texts(['one'],document_title='doc')
    assert p.attempted==1 and p.cache.hits==1
    p.embed_texts(['changed'],document_title='doc')
    other,call,_=provider(tmp_path/'cache.sqlite',model='different')
    other.embed_texts(['one'],document_title='doc')
    assert call.call_count==1
    p.stage='query'
    p.embed_texts(['one'],document_title='doc')
    assert p.attempted==3


@pytest.mark.parametrize('vector', [[0,0],[float('nan'),1],[1],['bad',1]])
def test_invalid_vectors_never_stored(tmp_path,vector):
    cache=EmbeddingCache(tmp_path/'cache.sqlite')
    with pytest.raises(ValueError):cache.put({'dimensions':2},vector)
    assert cache.writes==0


def test_corrupt_entry_and_dimension_mismatch(tmp_path):
    cache=EmbeddingCache(tmp_path/'cache.sqlite')
    config={'dimensions':2,'model':'mock','input_sha256':'fictional'}
    cache.put(config,[1,2])
    assert cache.get(config)==[1,2]
    assert cache.get(config|{'dimensions':3}) is None
    with cache.connect() as db:db.execute("UPDATE embeddings SET vector='corrupted'")
    assert cache.get(config) is None and cache.rejected==1
    cache.put(config,[2,3])
    assert EmbeddingCache(tmp_path/'cache.sqlite').get(config)==[2,3]
