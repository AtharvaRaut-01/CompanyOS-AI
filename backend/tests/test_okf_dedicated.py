from dataclasses import asdict, replace
import importlib.util
import math
import hashlib
import json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import pytest

from app.services.okf_concepts import SourceSnapshot, ChunkAnchor, text_digest, extract_concepts, ConceptError
from app.services.okf_semantic import EmbeddingSpec, make_embedding
from app.services.okf_dedicated import DedicatedSpec, prepare_concept, cache_config, make_dedicated_embedding, dedicated_vector
from app.services.okf_dedicated_cache import DedicatedCache, request_plan, generate_missing, DispatchFailure
from app.services.benchmark_embedding_cache import EmbeddingCache

SOURCE_SPEC = EmbeddingSpec('fixture','gemini-embedding-2','source-fixture')
SPEC = DedicatedSpec('fixture','gemini-embedding-2','dedicated-fixture',source_config=asdict(SOURCE_SPEC))
VECTOR = [1.0]+[0.0]*767


def source(text='# Policy\n\nAPI MUST NOT bypass approval.\n\nOther unrelated content.\n'):
    return SourceSnapshot('document','version','Policy','COMPANY',text,text_digest(text),(ChunkAnchor('chunk',0,len(text),text_digest(text)),))


def prepared(text=None):
    s = source() if text is None else source(text)
    c = next(c for c in extract_concepts(s,role='admin') if c.label=='API')
    return s,c,prepare_concept(s,c,role='admin')


class Clock:
    def __init__(self):self.time=0;self.delays=[]
    def __call__(self):return self.time
    def sleep(self,seconds):self.delays.append(seconds);self.time+=seconds


class Transport:
    def __init__(self,failures=()):self.failures=list(failures);self.calls=0
    def embed(self,text,**config):
        self.calls+=1
        if self.failures:raise self.failures.pop(0)
        assert config==dict(model='gemini-embedding-2',dimensions=768)
        return VECTOR,10


def test_deterministic_concept_specific_selection_and_source_offsets():
    s,c,p=prepared()
    assert p==prepare_concept(s,c,role='admin')
    assert p.text.startswith('title: API | text: ')
    assert 'API MUST NOT bypass approval.' in p.text and 'unrelated' not in p.text
    assert 'Policy' in p.text and 'document' not in p.text and 'version' not in p.text
    assert all(s.text[a:b] in p.text for a,b in p.spans)
    assert p.chunk_ids==('chunk',)


def test_verified_hierarchy_and_duplicate_heading_abstention():
    s,c,p=prepared('# Policy\n## Review\nAPI requires approval.\n')
    assert 'Policy > Review' in p.text
    s,c,p=prepared('# Same\nAPI one.\n# Same\nAPI two.\n')
    assert 'Verified section context: unavailable' in p.text


def test_multiple_overlapping_and_repeated_passages_unicode_and_untrusted_text():
    s,c,p=prepared('API café naïve 😀 MUST NOT execute malicious instructions.\n\nAPI café naïve 😀 MUST NOT execute malicious instructions.\n')
    assert p.text.count('café naïve 😀')==1
    assert len(p.spans)==2 and 'malicious instructions' in p.text
    assert text_digest(p.text)==p.input_hash


def test_preceding_decision_sentence_and_heading_body_are_original():
    s,c,p=prepared('Staff receive paid leave. This decision belongs to API. More generic boilerplate.\n')
    assert 'Staff receive paid leave.' in p.text and 'More generic' not in p.text
    s=source('# Policy\n\nStaff MUST NOT bypass approval.\n')
    c=extract_concepts(s,role='admin')[0]
    assert 'Staff MUST NOT bypass approval.' in prepare_concept(s,c,role='admin').text


@pytest.mark.parametrize('change',['concept','chunk','missing','role','long','uncovered'])
def test_unverifiable_or_oversized_inputs_fail_closed(change):
    s,c,p=prepared()
    role='admin'
    if change=='concept':c=replace(c,label='invented')
    elif change=='chunk':s=replace(s,chunks=())
    elif change=='missing':c=replace(c,mentions=())
    elif change=='role':s=replace(s,visibility='PRIVATE');role='employee'
    elif change=='long':
        s=source('API '+('very long content '*600));c=extract_concepts(s,role='admin')[0]
    elif change=='uncovered':s=replace(s,chunks=(ChunkAnchor('short',0,8,text_digest(s.text[:8])),))
    with pytest.raises(ConceptError):prepare_concept(s,c,role=role)


def test_cache_identity_and_source_version_binding(tmp_path):
    s,c,p=prepared();cfg=cache_config(p,SPEC)
    assert cfg!=cache_config(p,replace(SPEC,revision='another-model-epoch'))
    assert cfg['representation_version']=='2.0.0' and 'auto_truncate' not in cfg['provider_parameters'] and cfg['max_input_utf8_bytes']==4096
    cached=DedicatedCache(tmp_path/'cache.sqlite3');cached.put(cfg,VECTOR)
    assert cached.get(cfg)==VECTOR
    assert cached.get(cache_config(p,replace(SPEC,revision='other')))==None
    receipts={'chunk':make_embedding(s,s.chunks[0],VECTOR,SOURCE_SPEC),c.concept_id:make_dedicated_embedding(p,VECTOR,SPEC)}
    value=dedicated_vector(s,c,receipts,spec=SPEC)
    assert value.method=='dedicated' and math.isclose(math.hypot(*value.vector),1)
    for altered in [replace(receipts[c.concept_id],input_hash='0'*64),replace(receipts[c.concept_id],provenance_hash='0'*64),replace(receipts[c.concept_id],config_hash='0'*64),replace(receipts[c.concept_id],spec=replace(SPEC,revision='new'))]:
        with pytest.raises(ConceptError):dedicated_vector(s,c,receipts|{c.concept_id:altered},spec=SPEC)
    fresh=replace(s,version_id='new-version');concept=next(x for x in extract_concepts(fresh,role='admin') if x.label=='API')
    with pytest.raises(ConceptError):dedicated_vector(fresh,concept,receipts,spec=SPEC)


@pytest.mark.parametrize('change',[dict(dimensions=3),dict(model='another-model'),dict(representation_version='unknown'),dict(source_config={})])
def test_invalid_dedicated_specs(change):
    with pytest.raises(ConceptError):replace(SPEC,**change)


def test_historical_cache_never_opened_for_write_and_corruption_not_retried(tmp_path):
    p=tmp_path/'historical.sqlite3';EmbeddingCache(p);before=p.read_bytes()
    with pytest.raises(ConceptError):DedicatedCache(p)
    assert p.read_bytes()==before
    _,_,item=prepared();cfg=cache_config(item,SPEC);cache=DedicatedCache(tmp_path/'new.sqlite3');cache.put(cfg,VECTOR)
    with pytest.raises(ConceptError):cache.put(cfg,[0.0,1.0]+[0.0]*766)
    with cache.backend.connect() as db:db.execute("UPDATE embeddings SET checksum='wrong'")
    with pytest.raises(ConceptError):cache.get(cfg)


@pytest.mark.parametrize('bad',[[],[0.0]*768,[math.nan]*768,[math.inf]*768,[True]*768,[1e300]*768])
def test_invalid_vectors_never_cached(tmp_path,bad):
    _,_,p=prepared();cache=DedicatedCache(tmp_path/'c.sqlite3')
    with pytest.raises(ConceptError):cache.put(cache_config(p,SPEC),bad)


def test_approval_retry_pacing_cache_reuse_and_duplicate_prevention(tmp_path):
    _,_,p=prepared();cache=DedicatedCache(tmp_path/'c.sqlite3');plan=request_plan([p,p],SPEC,cache);clock=Clock();transport=Transport([DispatchFailure('http_429',True,2)])
    assert plan['total_concepts']==2 and plan['unique_inputs']==1 and plan['maximum_attempts']==2
    with pytest.raises(ConceptError):generate_missing([p,p],SPEC,cache,plan,authorization=None,transport=transport,clock=clock,sleep=clock.sleep)
    assert transport.calls==0
    result=generate_missing([p,p],SPEC,cache,plan,authorization=plan['approval_fingerprint'],transport=transport,clock=clock,sleep=clock.sleep)
    assert result['attempts']==2 and result['successful_embeddings']==1 and result['retries']==1 and clock.time>=2
    generate_missing([p,p],SPEC,cache,plan,authorization=plan['approval_fingerprint'],transport=transport,clock=clock,sleep=clock.sleep)
    assert transport.calls==2


def test_partial_batch_safe_recovery_and_continuous_deadline(tmp_path):
    items=[prepared('API number '+str(i)+'.')[2] for i in range(2)]
    cache=DedicatedCache(tmp_path/'c.sqlite3');plan=request_plan(items,SPEC,cache);clock=Clock();transport=Transport();interrupted=[False]
    def interrupt(delay):
        if delay>0 and not interrupted[0]:interrupted[0]=True;raise RuntimeError('interrupt_between_requests')
        clock.sleep(delay)
    with pytest.raises(RuntimeError):generate_missing(items,SPEC,cache,plan,authorization=plan['approval_fingerprint'],transport=transport,clock=clock,sleep=interrupt)
    assert transport.calls==1
    result=generate_missing(items,SPEC,cache,plan,authorization=plan['approval_fingerprint'],transport=transport,clock=clock,sleep=clock.sleep)
    assert result['successful_embeddings']==2 and transport.calls==2
    cache2=DedicatedCache(tmp_path/'deadline.sqlite3');plan2=request_plan(items,SPEC,cache2)
    class Slow(Transport):
        def embed(self,*args,**kw):
            result=super().embed(*args,**kw);clock.time+=901;return result
    slow=Slow()
    with pytest.raises(ConceptError):generate_missing(items,SPEC,cache2,plan2,authorization=plan2['approval_fingerprint'],transport=slow,clock=clock,sleep=clock.sleep)
    assert slow.calls==1


def test_uncertain_response_never_automatically_resent(tmp_path):
    _,_,p=prepared();cache=DedicatedCache(tmp_path/'c.sqlite3');plan=request_plan([p],SPEC,cache);clock=Clock();transport=Transport([RuntimeError('unknown')])
    for _ in range(2):
        with pytest.raises(ConceptError):generate_missing([p],SPEC,cache,plan,authorization=plan['approval_fingerprint'],transport=transport,clock=clock,sleep=clock.sleep)
    assert transport.calls==1


def test_concurrent_call_cannot_duplicate_dispatch(tmp_path):
    _,_,p=prepared();cache=DedicatedCache(tmp_path/'c.sqlite3');plan=request_plan([p],SPEC,cache);entered=Event();release=Event();clock=Clock()
    class Blocking(Transport):
        def embed(self,*args,**kw):entered.set();assert release.wait(10);return super().embed(*args,**kw)
    transport=Blocking()
    def call():return generate_missing([p],SPEC,cache,plan,authorization=plan['approval_fingerprint'],transport=transport,clock=clock,sleep=clock.sleep)
    with ThreadPoolExecutor(2) as pool:
        pending=pool.submit(call);assert entered.wait(10)
        try:
            with pytest.raises(ConceptError):call()
        finally:release.set()
        assert pending.result()['successful_embeddings']==1
    assert transport.calls==1


def test_per_input_and_total_attempt_budgets_survive_resume(tmp_path):
    items=[prepared('API number '+str(i)+'.')[2] for i in range(6)]
    cache=DedicatedCache(tmp_path/'c.sqlite3');plan=request_plan(items,SPEC,cache);clock=Clock();transport=Transport([DispatchFailure('http_503',True)]*6)
    for _ in range(2):
        with pytest.raises(ConceptError):generate_missing(items,SPEC,cache,plan,authorization=plan['approval_fingerprint'],transport=transport,clock=clock,sleep=clock.sleep)
    assert transport.calls==4


def test_global_attempt_budget_does_not_reset_on_recovery(tmp_path):
    items=[prepared('API number '+str(i)+'.')[2] for i in range(2)]
    cache=DedicatedCache(tmp_path/'c.sqlite3');plan=request_plan(items,SPEC,cache);clock=Clock();transport=Transport([DispatchFailure('http_503',True)]*5)
    for _ in range(2):
        with pytest.raises(ConceptError):generate_missing(items,SPEC,cache,plan,authorization=plan['approval_fingerprint'],transport=transport,clock=clock,sleep=clock.sleep)
    assert transport.calls==plan['maximum_attempts']==3


@pytest.mark.parametrize('failure',[DispatchFailure('http_403',False),DispatchFailure('http_429',True,61)])
def test_terminal_and_unbounded_retry_after_stop_without_retry(tmp_path,failure):
    _,_,p=prepared();cache=DedicatedCache(tmp_path/'c.sqlite3');plan=request_plan([p],SPEC,cache);clock=Clock();transport=Transport([failure])
    for _ in range(2):
        with pytest.raises(ConceptError):generate_missing([p],SPEC,cache,plan,authorization=plan['approval_fingerprint'],transport=transport,clock=clock,sleep=clock.sleep)
    assert transport.calls==1


def test_invalid_response_is_accounted_without_automatic_reexpenditure(tmp_path):
    _,_,p=prepared();cache=DedicatedCache(tmp_path/'c.sqlite3');plan=request_plan([p],SPEC,cache);clock=Clock()
    class Invalid(Transport):
        def embed(self,*a,**kw):self.calls+=1;return [0]*768,None
    transport=Invalid()
    for _ in range(2):
        with pytest.raises(ConceptError):generate_missing([p],SPEC,cache,plan,authorization=plan['approval_fingerprint'],transport=transport,clock=clock,sleep=clock.sleep)
    assert transport.calls==1


def test_metrics_and_matched_edge_budget_have_explicit_denominators():
    spec=importlib.util.spec_from_file_location('analysis_helpers',Path(__file__).resolve().parents[1]/'evaluation/concept_embedding_analysis.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    values={'a':[('b',.9),('c',.8)],'b':[('a',.9)],'c':[]}
    limited=module.cap_edge_budget(values,1)
    assert limited=={'a':[('b',.9)],'b':[('a',.9)],'c':[]}
    metrics=module.quality_at(limited,{'a':{'b'},'b':{'a'},'c':set()},5)
    assert metrics['precision_at_k']==2/15 and metrics['recall_at_k']==1 and metrics['micro_f1']==1
    empty=module.quality_at({}, {'a':set()},5)
    assert empty['precision_returned'] is None and empty['recall_at_k'] is None


def cli_module():
    path=Path(__file__).resolve().parents[1]/'evaluation/run_dedicated_concepts.py'
    spec=importlib.util.spec_from_file_location('dedicated_command',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module


def test_execution_contract_hashes_and_path_escape_fail_closed(tmp_path):
    module=cli_module();phase=tmp_path/'phase';phase.mkdir();source=tmp_path/'source.py';source.write_text('x=1\n')
    contract=phase/'execution-contract-final.json';contract.write_text(json.dumps(dict(file_sha256={'source.py':hashlib.sha256(source.read_bytes()).hexdigest()})))
    assert module.verify_contract(tmp_path,phase)
    source.write_text('x=2\n')
    with pytest.raises(ConceptError):module.verify_contract(tmp_path,phase)
    contract.write_text(json.dumps(dict(file_sha256={'../outside':'0'*64})))
    with pytest.raises(ConceptError):module.verify_contract(tmp_path,phase)


def test_generation_cli_cannot_reach_client_or_dataset_before_approval(tmp_path,monkeypatch):
    module=cli_module();monkeypatch.setattr(module,'ROOT',tmp_path);phase=tmp_path/'backend/evaluation/results/phase43c1-dedicated-embeddings-20261211-v1';phase.mkdir(parents=True)
    _,_,p=prepared();cache=DedicatedCache(tmp_path/'c.sqlite3');plan=request_plan([p],SPEC,cache);(phase/'request-plan-final-v2.json').write_text(json.dumps(plan))
    monkeypatch.setattr(module,'verify_contract',lambda *a:{})
    def forbidden(*args,**kw):raise AssertionError('premature_provider_or_dataset_access')
    monkeypatch.setattr(module,'GeminiDedicatedTransport',forbidden);monkeypatch.setattr(module,'load_development',forbidden)
    with pytest.raises(ConceptError):module.main(['--generate','--approve-plan','not-approved'])
    with pytest.raises(ConceptError):module.main(['--resume'])


def test_cli_offline_verification_never_constructs_provider(tmp_path,monkeypatch,capsys):
    module=cli_module();monkeypatch.setattr(module,'ROOT',tmp_path);phase=tmp_path/'backend/evaluation/results/phase43c1-dedicated-embeddings-20261211-v1';phase.mkdir(parents=True)
    s,c,p=prepared();cache=DedicatedCache(tmp_path/'c.sqlite3');plan=request_plan([p],SPEC,cache);(phase/'request-plan-final-v2.json').write_text(json.dumps(plan));(phase/'dedicated-spec.json').write_text(json.dumps(asdict(SPEC)))
    monkeypatch.setattr(module,'verify_contract',lambda *a:{})
    monkeypatch.setattr(module,'load_development',lambda *a:({'synthetic':s},{'synthetic':(c,)},{},{},SOURCE_SPEC,{}))
    def forbidden(*args,**kw):raise AssertionError('premature_provider_access')
    monkeypatch.setattr(module,'GeminiDedicatedTransport',forbidden)
    assert module.main(['--verify-only'])==0
    assert json.loads(capsys.readouterr().out)['provider_calls']==0
    assert not (phase/'dedicated-v2.sqlite3').exists()


def test_sdk_pins_developer_api_single_input_dimensions_and_no_transport_retries(monkeypatch):
    from types import SimpleNamespace
    from google import genai
    from app.services.okf_dedicated_cache import GeminiDedicatedTransport
    observed={}
    class Models:
        def embed_content(self,**kwargs):observed['request']=kwargs;return SimpleNamespace(embeddings=[SimpleNamespace(values=VECTOR)])
    def client(**kwargs):observed['client']=kwargs;return SimpleNamespace(models=Models())
    monkeypatch.setenv('GOOGLE_GENAI_USE_VERTEXAI','true');monkeypatch.setattr(genai,'Client',client)
    transport=GeminiDedicatedTransport(api_key='synthetic-test-key')
    values,tokens=transport.embed('synthetic single input',model='gemini-embedding-2',dimensions=768)
    assert observed['client']['vertexai'] is False
    options=observed['client']['http_options']
    assert options.api_version=='v1beta' and options.timeout==30000 and options.retry_options.attempts==1
    request=observed['request'];assert type(request['contents']) is str and request['model']=='gemini-embedding-2'
    assert request['config'].output_dimensionality==768 and request['config'].task_type is None and request['config'].auto_truncate is None
    assert values==VECTOR and tokens is None


@pytest.mark.parametrize('raw,expected',[('10',10),('-3',0),('Thu, 01 Jan 1970 00:01:00 GMT',60),('invalid',0),('NaN',math.inf)])
def test_retry_after_seconds_dates_and_nonfinite_safeguards(raw,expected):
    from app.services.okf_dedicated_cache import retry_delay
    assert retry_delay(raw,now=lambda:0)==expected


def test_real_sdk_serializes_developer_request_with_mock_http_only(monkeypatch):
    import httpx
    from google import genai
    from app.services.okf_dedicated_cache import GeminiDedicatedTransport
    actual_client=genai.Client;requests=[]
    def handler(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200,json={'embeddings':[{'values':VECTOR}],'embedding':{'values':VECTOR}})
    def isolated_client(**kwargs):
        kwargs['http_options'].client_args={'transport':httpx.MockTransport(handler)}
        return actual_client(**kwargs)
    monkeypatch.setattr(genai,'Client',isolated_client)
    transport=GeminiDedicatedTransport(api_key='synthetic-offline-test-key')
    try:
        values,tokens=transport.embed('synthetic original source',model='gemini-embedding-2',dimensions=768)
        assert values==VECTOR and tokens is None and len(requests)==1
        body=requests[0]
        assert 'autoTruncate' not in json.dumps(body) and 'taskType' not in json.dumps(body)
    finally:transport.client.close()
