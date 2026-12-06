import pytest
import httpx
from google.genai import errors
from app.services.benchmark_queue import drain_queue
from app.services.benchmark_live_provider import BudgetedGeminiEmbeddingService
from app.services.embedding_service import EmbeddingServiceError
from test_benchmark_live_provider import client, settings


class Clock:
    def __init__(self):self.now=0
    def __call__(self):return self.now
    def sleep(self,s):self.now+=s


def test_thirty_documents_with_extra_retry_invocations():
    clock=Clock();calls=[0]
    def snapshot():
        complete=max(0,calls[0]-2)
        return [(str(i),'complete' if i<complete else 'pending',calls[0],i<complete,0) for i in range(30)]
    def work():calls[0]+=1
    assert drain_queue(snapshot,work,clock=clock,sleep=clock.sleep)==32


def test_waits_for_unexpired_lease_and_empty_claim():
    clock=Clock();calls=[0]
    def snapshot():return [('a','complete' if calls[0]>1 else 'running',calls[0],calls[0]>1,max(0,3-clock()))]
    def work():calls[0]+=1;return False
    assert drain_queue(snapshot,work,clock=clock,sleep=clock.sleep)==2
    assert clock()>=3


def test_long_lease_wait_does_not_trigger_stall_on_expiry():
    clock=Clock();done=[False]
    def work():done[0]=True
    assert drain_queue(lambda:[('a','complete' if done[0] else 'running',1,done[0],max(0,70-clock()))],
        work,clock=clock,sleep=clock.sleep)==1


def test_provider_elapsed_limit_prevents_dispatch():
    clock=Clock();c=client()
    p=BudgetedGeminiEmbeddingService(settings=settings(),client=c,maximum_requests=5,clock=clock,sleep=clock.sleep)
    clock.now=900
    with pytest.raises(EmbeddingServiceError,match='time limit'):p.embed_texts(['a'],document_title='doc')
    assert p.attempted==0 and c.models.embed_content.call_count==0


@pytest.mark.parametrize('kind,options,pattern',[
    ('failed',{},'permanent'),('pending',{'stall_seconds':2},'no_progress'),
    ('pending',{'maximum_calls':1},'invocation'),('running',{'maximum_seconds':2},'time_limit'),
    ('pending',{'budget_exhausted':lambda:True},'budget_exhausted')])
def test_bounded_terminal_conditions(kind,options,pattern):
    clock=Clock()
    with pytest.raises(ValueError,match=pattern):
        drain_queue(lambda:[('x',kind,1,False,100)],lambda:False,clock=clock,sleep=clock.sleep,**options)


def test_429_retry_after_and_pacing():
    clock=Clock();c=client()
    response=c.models.embed_content.return_value
    c.models.embed_content.side_effect=[errors.ClientError(429,{},httpx.Response(429,headers={'Retry-After':'12'})),response,response]
    p=BudgetedGeminiEmbeddingService(settings=settings(),client=c,maximum_requests=5,
                                     clock=clock,sleep=clock.sleep,request_interval_seconds=2)
    p.embed_texts(['a','b'],document_title='doc')
    assert clock()>=14 and p.attempted==3 and p.retries==1
    assert p.diagnostics[0]['retry_after_seconds']==12


def test_persistent_429_is_bounded():
    clock=Clock();c=client(side_effect=errors.ClientError(429,{}))
    p=BudgetedGeminiEmbeddingService(settings=settings(),client=c,maximum_requests=5,clock=clock,sleep=clock.sleep)
    with pytest.raises(EmbeddingServiceError):p.embed_texts(['a'],document_title='doc')
    assert p.attempted==2 and clock()>=5


def test_excessive_retry_after_stops_without_early_dispatch():
    clock=Clock();c=client(side_effect=errors.ClientError(429,{},httpx.Response(429,headers={'Retry-After':'120'})))
    p=BudgetedGeminiEmbeddingService(settings=settings(),client=c,maximum_requests=5,clock=clock,sleep=clock.sleep)
    with pytest.raises(EmbeddingServiceError,match='delay beyond'):p.embed_texts(['a'],document_title='doc')
    assert p.attempted==1
