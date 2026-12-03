import pytest
from app.services.benchmark_embedding_cache import EmbeddingCache, embedding_config, estimate_requests
from test_benchmark_embedding_cache import provider
from app.services.embedding_service import EmbeddingServiceError


@pytest.mark.parametrize('cached,budget,accepted,base', [(56,80,True,64),(56,63,False,64),(0,80,False,120),(60,60,True,60)])
def test_actual_cache_based_budget(tmp_path,cached,budget,accepted,base):
    path=tmp_path/'cache.sqlite';cache=EmbeddingCache(path)
    configs=[embedding_config(str(i),'doc','mock-model') for i in range(60)]
    for cfg in configs[:cached]:cache.put(cfg,[1.0]*768)
    before=path.read_bytes()
    if accepted:
        result=estimate_requests(configs,EmbeddingCache(path,read_only=True),60,budget)
        assert result['base_requests']==base and result['verified_cache_hits']==cached
    else:
        with pytest.raises(ValueError):estimate_requests(configs,EmbeddingCache(path,read_only=True),60,budget)
    assert path.read_bytes()==before


def test_incompatible_corrupt_and_duplicate_inputs(tmp_path):
    cache=EmbeddingCache(tmp_path/'cache.sqlite')
    good=embedding_config('one','doc','mock-model')
    cache.put(good|{'model':'other'},[1.0]*768)
    assert estimate_requests([good],cache,0,1)['base_requests']==1
    cache.put(good,[1.0]*768)
    with cache.connect() as db:db.execute("UPDATE embeddings SET checksum='invalid'")
    result=estimate_requests([good,good],cache,0,1)
    assert result['base_requests']==1 and result['rejected_entries']==1 and result['expected_duplicate_hits']==1


def test_lost_cache_cannot_bypass_runtime_budget(tmp_path):
    p,dispatch,_=provider(tmp_path/'cache.sqlite')
    p.maximum_requests=1
    cfg=embedding_config('cached','doc','mock-model');p.cache.put(cfg,[1.0]*768)
    assert estimate_requests([cfg],p.cache,1,1)['base_requests']==1
    with p.cache.connect() as db:db.execute('DELETE FROM embeddings')
    p.embed_texts(['cached'],document_title='doc')
    p.stage='query'
    with pytest.raises(EmbeddingServiceError):p.embed_texts(['query'],document_title='none')
    assert dispatch.call_count==1
