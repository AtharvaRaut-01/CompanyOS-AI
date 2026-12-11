"""No-network fixtures for the user-approved free-tier operational overlay."""
import hashlib, json, sys
from pathlib import Path
from types import SimpleNamespace
import pytest
import httpx
from google import genai
from google.genai import errors,types
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'evaluation'))
from dedicated_quota_policy import classify_quota,RequestGuard,GuardedTransport,ClientProxy,PolicyStop,quota_transport
from app.services.okf_dedicated_cache import DedicatedCache,request_plan,generate_missing
from app.services.okf_semantic import EmbeddingSpec
from app.services.okf_dedicated import DedicatedSpec
from dataclasses import asdict
from test_okf_dedicated import prepared,Clock,VECTOR


def quota(identifier,delay='2s'):
    return {'error':{'code':429,'status':'RESOURCE_EXHAUSTED','message':'private-project-and-payload-DO-NOT-LOG','details':[{'@type':'type.googleapis.com/google.rpc.QuotaFailure','violations':[{'quotaId':identifier}]},{'@type':'type.googleapis.com/google.rpc.RetryInfo','retryDelay':delay}]}}


@pytest.mark.parametrize('identifier,kind,retry',[('EmbedContentRequestsPerDayPerProjectPerModel-FreeTier','daily',False),('EmbedContentRequestsPerMinutePerProject','rpm',True),('EmbedContentInputTokensPerMinutePerProject','tpm',True),('UnknownQuota','unclassified',False)])
def test_structured_daily_minute_and_unknown_quota(identifier,kind,retry):
    error=errors.ClientError(429,quota(identifier),response=httpx.Response(429,headers={'Retry-After':'3'}))
    assert classify_quota(error)==(kind,retry,3)


def test_daily_takes_precedence_over_simultaneous_minute_quota():
    data=quota('EmbedContentRequestsPerMinutePerProject');data['error']['details'][0]['violations'].append({'quotaId':'EmbedContentRequestsPerDayPerProject'})
    assert classify_quota(errors.ClientError(429,data))[:2]==('daily',False)


def request(text,endpoint='https://generativelanguage.googleapis.com/v1beta/models/gemini-embedding-2:batchEmbedContents'):
    return httpx.Request('POST',endpoint,json={'requests':[{'content':{'parts':[{'text':text}]},'outputDimensionality':768}]})


def test_pacing_actual_starts_and_utf8_budget(tmp_path):
    clock=Clock();texts=[str(i)+'A'*1270 for i in range(30)]
    guard=RequestGuard(tmp_path/'ledger.jsonl',[hashlib.sha256(t.encode()).hexdigest() for t in texts],lambda:900,clock=clock,sleep=clock.sleep)
    for value in texts:guard.before(request(value))
    assert all(b['started']-a['started']>=1 for a,b in zip(guard.starts,guard.starts[1:]))
    assert max(clock.delays)>1
    for end in guard.starts:
        assert sum(x['pacing_units'] for x in guard.starts if end['started']-60<x['started']<=end['started'])<=30000


@pytest.mark.parametrize('reason',['endpoint','input','per_input','total','deadline'])
def test_unapproved_or_out_of_budget_requests_stop_before_transport(tmp_path,reason):
    clock=Clock();text='approved';guard=RequestGuard(tmp_path/'l.jsonl',[hashlib.sha256(text.encode()).hexdigest()],lambda:900,clock=clock,sleep=clock.sleep)
    value=request(text)
    if reason=='endpoint':value=request(text,'https://example.test/v1beta/models/gemini-embedding-2:embedContent')
    elif reason=='input':value=request('not approved')
    elif reason=='per_input':
        for _ in range(4):guard.before(value)
    elif reason=='total':guard.sequence=185
    elif reason=='deadline':clock.time=900
    with pytest.raises(PolicyStop):guard.before(value)


@pytest.mark.parametrize('kind,success',[('daily',False),('rpm',True),('tpm',True),('unclassified',False)])
def test_real_sdk_mock_transport_quota_stops_or_bounded_retries(tmp_path,kind,success):
    from app.services.okf_dedicated_cache import GeminiDedicatedTransport
    from app.services.okf_concepts import ConceptError
    clock=Clock();_,_,item=prepared();cache=DedicatedCache(tmp_path/'c.sqlite3')
    source_spec=EmbeddingSpec('fixture','gemini-embedding-2','source-fixture')
    spec=DedicatedSpec('fixture','gemini-embedding-2','quota-fixture',source_config=asdict(source_spec));plan=request_plan([item],spec,cache)
    identifiers={'daily':'EmbedContentRequestsPerDayPerProject','rpm':'EmbedContentRequestsPerMinutePerProject','tpm':'EmbedContentInputTokensPerMinutePerProject','unclassified':'UnknownQuota'}
    guard=RequestGuard(tmp_path/'http.jsonl',[item.input_hash],lambda:900,clock=clock,sleep=clock.sleep);calls=[]
    def handler(request):
        calls.append(request)
        if len(calls)==1:return httpx.Response(429,json=quota(identifiers[kind]),headers={'Retry-After':'1'})
        return httpx.Response(200,json={'embeddings':[{'values':VECTOR}]})
    client=genai.Client(vertexai=False,api_key='synthetic-quota-test-key',http_options=types.HttpOptions(base_url='https://generativelanguage.googleapis.com',api_version='v1beta',retry_options=types.HttpRetryOptions(attempts=1),client_args={'transport':GuardedTransport(guard,httpx.MockTransport(handler))}))
    transport=object.__new__(GeminiDedicatedTransport);transport.client=ClientProxy(client,guard)
    try:
        if success:
            result=generate_missing([item],spec,cache,plan,authorization=plan['approval_fingerprint'],transport=transport,clock=clock,sleep=clock.sleep)
            assert result['attempts']==2 and result['successful_embeddings']==1 and clock.time>=2
        else:
            with pytest.raises(ConceptError):generate_missing([item],spec,cache,plan,authorization=plan['approval_fingerprint'],transport=transport,clock=clock,sleep=clock.sleep)
        assert len(calls)==(2 if success else 1)
        with cache.backend.connect() as db:
            rows=db.execute('SELECT state,code FROM dedicated_attempts ORDER BY ordinal').fetchall()
        assert rows[0]==('failed' if success else 'terminal','quota_'+kind)
        assert 'private-project-and-payload' not in guard.ledger.read_text() and item.text not in guard.ledger.read_text()
    finally:client.close()


def test_transport_explicit_official_endpoint_no_billing_change(monkeypatch,tmp_path):
    seen={};clock=Clock();guard=RequestGuard(tmp_path/'l.jsonl',[],lambda:900,clock=clock,sleep=clock.sleep)
    def client(**kwargs):seen.update(kwargs);return SimpleNamespace(models=SimpleNamespace(),close=lambda:None)
    monkeypatch.setattr(genai,'Client',client)
    transport=quota_transport(guard)(api_key='synthetic-existing-key')
    assert seen['vertexai'] is False and seen['http_options'].base_url=='https://generativelanguage.googleapis.com'
    assert seen['http_options'].retry_options.attempts==1 and seen['http_options'].timeout==30000
    transport.client.close()
