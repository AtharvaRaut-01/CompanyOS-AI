"""Generated fixtures only. Never loads the actual enterprise question manifest."""
from dataclasses import asdict, replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import copy
import hashlib
import json
import socket
import uuid

import httpx
import pytest

from app.config import Settings
from app.services import benchmark_heldout as held
from app.services import benchmark_runner as runner
from app.services import benchmark_reporting as reporting
from app.services.benchmark_dataset import DatasetManifest, dataset_fingerprint, load_dataset
from app.services.benchmark_embedding_snapshot import SnapshotReplayProvider, SnapshotWriter, SnapshotError, SnapshotSpec
from app.services.benchmark_live_provider import BudgetedGeminiEmbeddingService
from app.services.benchmark_snapshot_builder import SnapshotBuilderConfig, SnapshotBuildError, plan_snapshot, run_snapshot_builder
from app.services.benchmark_heldout_scoring import score_locked_runs
from app.services.benchmark_mapping import map_document, normalized
from app.services.embedding_service import EmbeddingServiceError, GeminiEmbeddingService

MODEL='gemini-embedding-2'
ROOT=Path(__file__).resolve().parents[2]

@pytest.fixture(autouse=True)
def no_real_data_or_network(monkeypatch):
    original=Path.open
    canonical=(ROOT/'backend/evaluation/datasets/enterprise_v1/evaluation_manifest.json').resolve()
    def guarded(path,*args,**kwargs):
        if path.resolve()==canonical: raise AssertionError('actual held-out manifest must remain unopened')
        return original(path,*args,**kwargs)
    monkeypatch.setattr(Path,'open',guarded)
    monkeypatch.setattr(socket.socket,'connect',Mock(side_effect=AssertionError('external connections forbidden')))
    monkeypatch.setattr(httpx.Client,'send',Mock(side_effect=AssertionError('real HTTP forbidden')))

class Clock:
    def __init__(self): self.value=0.0
    def __call__(self): return self.value
    def sleep(self,seconds): self.value+=seconds

def settings(**extra):
    return Settings(_env_file=None,DATABASE_URL=None,GEMINI_API_KEY='synthetic-only',GEMINI_EMBEDDING_MODEL=MODEL,
        DOCUMENT_EMBEDDING_MAX_RETRIES=3,DOCUMENT_EMBEDDING_RETRY_BACKOFF_SECONDS=1.0,DOCUMENT_EMBEDDING_MAX_RETRY_BACKOFF_SECONDS=30.0,**extra)

def response(text='fixture'):
    values=[0.0]*768;values[int(hashlib.sha256(text.encode()).hexdigest()[:8],16)%768]=1.0
    return SimpleNamespace(embeddings=[SimpleNamespace(values=values)])

def provider(effect=None):
    clock=Clock(); dispatch=[]
    def call(**kwargs):
        dispatch.append(clock())
        if effect:
            value=effect(**kwargs)
            if value is not None:return value
        return response(kwargs['contents'])
    fake=SimpleNamespace(models=SimpleNamespace(embed_content=Mock(side_effect=call)))
    instance=BudgetedGeminiEmbeddingService(settings=settings(),client=fake,maximum_requests=220,
        request_interval_seconds=1.0,clock=clock,sleep=clock.sleep,held_out_scope=True)
    return instance,clock,fake,dispatch

@pytest.fixture
def case(tmp_path,monkeypatch):
    directory=tmp_path/'fixture';directory.mkdir();(directory/'corpus').mkdir()
    documents=[];sources=[];checksums={}
    for i in range(30):
        text=f'Unique source {i}.\n'+' '.join(f'word{i}x{j}' for j in range(850))
        relative=f'corpus/doc{i}.txt';(directory/relative).write_text(text,encoding='utf-8');sha=held.digest(directory/relative)
        documents.append(dict(document_id=f'doc{i}',title=f'Fixture {i}',path=relative,format='txt',version='2',visibility='COMPANY',content_sha256=sha))
        sources.append(dict(source_id=f'source{i}',document_id=f'doc{i}',document_version='2',text=f'Unique source {i}.',location={},provenance='synthetic'))
        checksums[relative]=sha
    def question(qid,split):
        return dict(question_id=qid,text='Generated synthetic query '+qid,category='direct_fact',role='employee',split=split,
            answerability='answerable',expected_answer='LABEL_SENTINEL_DO_NOT_DECODE',expected_facts=['LABEL_SENTINEL_DO_NOT_DECODE'],
            relevant_source_ids=['source0'],forbidden_source_ids=[],relevance={'source0':3},rubric='LABEL_SENTINEL_DO_NOT_DECODE')
    ids=[f'fixture-q{i:03d}' for i in range(140)]
    payload=dict(schema_version=1,dataset_id='fixture-evaluation',dataset_version='1.0.0',description='Generated fixture',
        corpus_metadata=dict(origin='synthetic',language='en',description='Generated fixture'),source_file_checksums=checksums,fingerprint='0'*64,
        splits=dict(development=['fixture-dev'],test=ids),documents=documents,sources=sources,
        questions=[question('fixture-dev','development')]+[question(qid,'test') for qid in ids])
    payload['fingerprint']=dataset_fingerprint(DatasetManifest.model_validate(payload))
    path=directory/'manifest.json';path.write_text(json.dumps(payload),encoding='utf-8')
    data=load_dataset(path)
    plan=runner.build_snapshot_plan(data,[q for q in data.questions if q.split=='development'],path,MODEL)
    assert len(plan.documents)==60
    protocol=json.loads((ROOT/'docs/rag-benchmark/FINAL_EVALUATION_PROTOCOL_v1.0.0.json').read_text())
    protocol['dataset'].update(dataset_id=payload['dataset_id'],dataset_version=payload['dataset_version'],fingerprint=payload['fingerprint'],
        canonical_manifest_sha256=held.digest(path),corpus_fingerprint=plan.spec.corpus_fingerprint,source_file_checksums=checksums,
        held_out_id_set_sha256=held.fingerprint(sorted(ids)))
    protocol_path=tmp_path/'protocol.json';protocol_path.write_text(json.dumps(protocol));protocol_sha=held.digest(protocol_path)
    monkeypatch.setattr(held,'TRUSTED_PROTOCOL_SHA256',protocol_sha)
    readiness=tmp_path/'readiness.json';readiness.write_text(json.dumps(dict(status='PASS',protocol_sha256=protocol_sha,implementation_hashes=held.implementation_hashes())))
    kwargs=dict(protocol_path=protocol_path,expected_protocol_sha256=protocol_sha,readiness_receipt=readiness,
        expected_readiness_sha256=held.digest(readiness),explicit=True)
    access={stage:held.authorize(**kwargs,action=stage) for stage in ('prepare','replay','score')}
    options=dict(protocol=protocol_path,expected_protocol_sha256=protocol_sha,readiness_receipt=readiness,expected_readiness_sha256=held.digest(readiness))
    return SimpleNamespace(path=path,payload=payload,data=data,access=access,options=options,kwargs=kwargs,root=tmp_path)

def config(case,**updates):
    values=dict(dataset=case.path,expected_fingerprint=case.data.fingerprint,output=case.root/'snapshot',split='test',model=MODEL,
        expected_document_embeddings=60,expected_query_embeddings=140,maximum_requests=220,request_interval_seconds=1.0,
        authorize_test_preparation=True,dry_run=True,**case.options)
    values.update(updates)
    return SnapshotBuilderConfig(**values)

def build(case,monkeypatch):
    monkeypatch.setenv('GEMINI_API_KEY','synthetic-only')
    clock=Clock();fake=SimpleNamespace(models=SimpleNamespace(embed_content=Mock(side_effect=lambda **k:response(k['contents']))))
    cfg=config(case,dry_run=False,execute_live=True)
    report=run_snapshot_builder(cfg,provider_factory=lambda **kw:BudgetedGeminiEmbeddingService(client=fake,clock=clock,sleep=clock.sleep,**kw))
    return cfg,report,fake

def test_projection_never_deserializes_label_values(case,monkeypatch):
    original=json.loads
    def guarded(value,*args,**kwargs):
        if b'LABEL_SENTINEL_DO_NOT_DECODE' in (value.encode() if isinstance(value,str) else value):
            raise AssertionError('label value deserialized')
        return original(value,*args,**kwargs)
    monkeypatch.setattr(json,'loads',guarded)
    for stage,replay in [('prepare',False),('replay',True)]:
        data=held.project_inputs(case.path,case.access[stage],replay=replay)
        assert len(data.questions)==140
        q=data.questions[0]
        assert not any(hasattr(q,k) for k in ('relevance','expected_answer','answerability','expected_facts','rubric','forbidden_source_ids','outcome'))
        assert q.role==('employee' if replay else None)
        assert 'Generated synthetic query' not in repr(q)

@pytest.mark.parametrize('change',['explicit','protocol','dataset','receipt'])
def test_fingerprint_and_authorization_rejection(case,change):
    kwargs=case.kwargs.copy()
    if change=='explicit':kwargs['explicit']=False
    elif change=='protocol':kwargs['expected_protocol_sha256']='0'*64
    elif change=='receipt':kwargs['expected_readiness_sha256']='0'*64
    else:
        case.path.write_text('{}')
        with pytest.raises(ValueError,match='hash_mismatch'):held.project_inputs(case.path,case.access['prepare'])
        return
    with pytest.raises(ValueError):held.authorize(**kwargs,action='prepare')

@pytest.mark.parametrize('updates',[{'authorize_test_preparation':False},{'maximum_requests':219}, {'expected_query_embeddings':139},
    {'expected_document_embeddings':59},{'model':'wrong'},{'request_interval_seconds':0.5}])
def test_exact_configuration_and_count_guards(case,updates):
    with pytest.raises(ValueError):config(case,**updates)

def test_dry_run_is_label_free_and_no_provider(case,monkeypatch):
    monkeypatch.setattr('app.services.benchmark_snapshot_builder.load_dataset',Mock(side_effect=AssertionError('full loader forbidden')))
    factory=Mock(side_effect=AssertionError('provider must not be constructed'))
    result=run_snapshot_builder(config(case),provider_factory=factory)
    assert result['request_plan']==dict(document_embeddings=60,query_embeddings=140,base_requests=200,maximum_attempts=220,retry_allowance=20,expected_cache_hits=0)
    factory.assert_not_called();assert not config(case).output.exists()

def test_actual_chunk_count_mismatch_before_provider(case,monkeypatch):
    original=runner.chunk_extraction
    monkeypatch.setattr(runner,'chunk_extraction',lambda *a,**k:original(*a,**k)[:1])
    with pytest.raises(ValueError,match='snapshot_plan_mismatch'):run_snapshot_builder(config(case))

def test_complete_fake_snapshot_and_three_strategy_replay(case,monkeypatch):
    cfg,report,fake=build(case,monkeypatch)
    assert report['status']=='complete' and fake.models.embed_content.call_count==200
    projected=held.project_inputs(case.path,case.access['replay'],replay=True)
    spec=runner.build_snapshot_plan(projected,projected.questions,case.path,MODEL,held_out_access=case.access['replay']).spec
    for strategy in ('exact_pgvector_cosine','hybrid_vector_lexical_rrf','hybrid_vector_lexical_or_rrf_v1'):
        held.validate_replay_snapshot(cfg.output,case.access['replay'],report['snapshot']['manifest_sha256'],report['snapshot']['sqlite_sha256'])
        replay=SnapshotReplayProvider(cfg.output,spec=spec)
        replay.stage='query';vector=replay.embed_texts([projected.questions[0].text],document_title='')
        obj=runner.benchmark_strategy(runner.BatchConfig(dataset=case.path,expected_fingerprint=case.data.fingerprint,
            output=case.root/strategy,strategy=strategy,provider='semantic-snapshot-v1',embedding_snapshot=cfg.output,snapshot_model=MODEL,
            split='test',allow_held_out=True,authorize_test_replay=True,expected_snapshot_manifest_sha256=replay.manifest_sha256,
            expected_snapshot_sqlite_sha256=replay.sqlite_sha256,**case.options),replay,MODEL)
        assert obj.strategy_id==strategy and len(vector[0])==768
        replay.verify_unchanged()
    assert fake.models.embed_content.call_count==200  # No replay fallback or extra calls.
    with pytest.raises(SnapshotError):replay.embed_texts(['not in snapshot'],document_title='')
    (cfg.output/'vectors.sqlite3').write_bytes(b'corrupt')
    with pytest.raises(SnapshotError):replay.verify_unchanged()

def test_incomplete_snapshot_never_replays(case):
    plan=plan_snapshot(config(case));writer=SnapshotWriter(case.root/'incomplete',spec=plan.inputs.spec)
    with pytest.raises(ValueError):writer.finalize()
    with pytest.raises(SnapshotError):SnapshotReplayProvider(case.root/'incomplete',spec=plan.inputs.spec)

def test_provider_global_retry_cap_pacing_and_four_attempts():
    def effect(**kwargs):
        raise httpx.ConnectError('synthetic transient')
    p,clock,fake,dispatch=provider(effect)
    for i in range(6):
        with pytest.raises(EmbeddingServiceError):p.embed_texts([str(i)],document_title='fixture')
    assert p.retry_reservations==18  # Six failed operations, four attempts each.
    with pytest.raises(EmbeddingServiceError):p.embed_texts(['last failure'],document_title='fixture')
    assert p.retry_reservations<=20 and all(b-a>=1 for a,b in zip(dispatch,dispatch[1:]))
    # Independent complete job: 20 retries total and 200 successful inputs =>220.
    every_other=True; count=0
    def twenty(**kwargs):
        nonlocal count,every_other
        if count<20 and every_other:
            count+=1;every_other=False;raise httpx.ConnectError('transient')
        every_other=True
    p,clock,fake,dispatch=provider(twenty)
    for i in range(200):p.embed_texts([str(i)],document_title='fixture')
    assert p.attempted==220 and p.successful==200 and p.retry_reservations==20
    with pytest.raises(ValueError):p.embed_texts(['extra'],document_title='fixture')
    assert fake.models.embed_content.call_count==220

def test_retry_limit_per_input_and_serialization():
    p,clock,fake,dispatch=provider(lambda **k:(_ for _ in ()).throw(httpx.ConnectError('synthetic')))
    with pytest.raises(EmbeddingServiceError):p.embed_texts(['x'],document_title='doc')
    assert fake.models.embed_content.call_count==4
    assert p._operation_lock.acquire(blocking=False)
    try:
        with pytest.raises(ValueError,match='one held-out'):p.embed_texts(['y'],document_title='doc')
    finally:p._operation_lock.release()

def test_continuous_deadline_no_stage_reset():
    p,clock,fake,_=provider()
    p.embed_texts(['doc'],document_title='doc');p.stage='query';clock.value=900
    with pytest.raises(EmbeddingServiceError):p.embed_texts(['query'],document_title='')
    assert fake.models.embed_content.call_count==1
    with pytest.raises(ValueError):p.reset_deadline()

@pytest.mark.parametrize('values',[[0.0]*768,[1.0]*767,[float('nan')]*768])
def test_invalid_vectors_abort_without_retry(values):
    p,_,fake,_=provider(lambda **k:SimpleNamespace(embeddings=[SimpleNamespace(values=values)]))
    with pytest.raises(EmbeddingServiceError):p.embed_texts(['x'],document_title='doc')
    assert fake.models.embed_content.call_count==1

def test_existing_development_budget_and_options_unchanged(case):
    with pytest.raises(ValueError):BudgetedGeminiEmbeddingService(settings=settings(),maximum_requests=220)
    cfg=SnapshotBuilderConfig(dataset=case.path,expected_fingerprint=case.data.fingerprint,output=case.root/'dev',split='development',model=MODEL,dry_run=True)
    assert cfg.maximum_requests==132 and cfg.expected_query_embeddings==60
    assert runner.BatchConfig(dataset=case.path,expected_fingerprint=case.data.fingerprint,output=case.root/'dev-run').strategy=='exact_pgvector_cosine'
    with pytest.raises(ValueError):runner.BatchConfig(dataset=case.path,expected_fingerprint=case.data.fingerprint,output=case.root/'invalid',split='test',allow_held_out=True)

def test_sdk_timeout_and_transport_attempts_are_pinned(monkeypatch):
    from app.services import embedding_service
    fake=Mock();monkeypatch.setattr(embedding_service.genai,'Client',fake)
    embedding_service._get_client.cache_clear()
    embedding_service._get_client('synthetic-sdk-only')
    options=fake.call_args.kwargs['http_options']
    assert options.timeout==30000 and options.retry_options.attempts==1
    embedding_service._get_client.cache_clear()

def test_retry_after_limit_and_deadline_oversleep():
    from google.genai import errors
    def throttle(**kwargs):
        error=errors.APIError(429,{'error':{'message':'synthetic throttle','code':429,'status':'RESOURCE_EXHAUSTED'}})
        error.response=SimpleNamespace(headers={'retry-after':'61'})
        raise error
    p,clock,fake,_=provider(throttle)
    with pytest.raises(EmbeddingServiceError):p.embed_texts(['x'],document_title='doc')
    assert fake.models.embed_content.call_count==1
    p,clock,fake,_=provider();p.embed_texts(['first'],document_title='doc')
    p.original_sleep=lambda seconds:setattr(clock,'value',901.0)
    with pytest.raises(EmbeddingServiceError):p.embed_texts(['second'],document_title='doc')
    assert fake.models.embed_content.call_count==1

def test_replay_entry_never_loads_labels_and_incomplete_is_not_locked(case,monkeypatch):
    cfg,report,_=build(case,monkeypatch)
    loader=Mock(side_effect=AssertionError('retrieval must not load judgments'))
    monkeypatch.setattr(runner,'load_dataset',loader)
    database=Mock(side_effect=RuntimeError('synthetic stop before database'))
    monkeypatch.setattr(runner,'disposable_database',database)
    monkeypatch.setattr(runner,'repository_metadata',lambda:{'synthetic':True})
    request=runner.BatchConfig(dataset=case.path,expected_fingerprint=case.data.fingerprint,output=case.root/'run-entry',
        provider='semantic-snapshot-v1',embedding_snapshot=cfg.output,snapshot_model=MODEL,split='test',allow_held_out=True,
        authorize_test_replay=True,expected_snapshot_manifest_sha256=report['snapshot']['manifest_sha256'],
        expected_snapshot_sqlite_sha256=report['snapshot']['sqlite_sha256'],**case.options)
    with pytest.raises(RuntimeError,match='incomplete'):runner.run_batch(request)
    loader.assert_not_called();database.assert_called_once()
    assert json.loads((request.output/'run.json').read_text())['status']=='incomplete'
    assert not (request.output/'run.lock.json').exists()

def test_cli_flags_are_separate_and_required(case,monkeypatch):
    from evaluation import build_semantic_snapshot as cli
    options=['--dataset',str(case.path),'--output',str(case.root/'cli-snapshot'),'--expected-fingerprint',case.data.fingerprint,
        '--split','test','--model',MODEL,'--dry-run','--expected-query-embeddings','140','--maximum-requests','220']
    with pytest.raises(SystemExit):cli.main(options)
    called=Mock(return_value={'status':'synthetic-dry-run'})
    monkeypatch.setattr(cli,'run_snapshot_builder',called)
    options+=['--authorize-test-preparation','--protocol',str(case.options['protocol']),
        '--expected-protocol-sha256',case.options['expected_protocol_sha256'],'--readiness-receipt',str(case.options['readiness_receipt']),
        '--expected-readiness-sha256',case.options['expected_readiness_sha256']]
    assert cli.main(options)==0 and called.call_count==1

def test_scoring_cli_is_invokable_from_repository_root():
    import subprocess
    import sys
    result=subprocess.run([sys.executable,str(ROOT/'backend/evaluation/evaluate_benchmark.py'),'--help'],
        cwd=ROOT,capture_output=True,text=True)
    assert result.returncode==0 and '--authorize-test-scoring' in result.stdout and '--locked-run' in result.stdout

def test_projection_rejects_missing_test_records_even_with_pinned_bytes(case):
    payload=copy.deepcopy(case.payload);payload['questions'].pop()
    case.path.write_text(json.dumps(payload))
    case.access['prepare'].protocol['dataset']['canonical_manifest_sha256']=held.digest(case.path)
    with pytest.raises(ValueError):held.project_inputs(case.path,case.access['prepare'])

def fake_runs(case):
    data=case.data;doc=data.documents[0];text=(case.path.parent/doc.path).read_text();did=str(uuid.uuid4());vid=str(uuid.uuid4());cid=str(uuid.uuid4())
    mapping=map_document(document_id=doc.document_id,version=doc.version,original=text,extracted=text,
        sources=[s for s in data.sources if s.document_id==doc.document_id],chunks=[dict(chunk_id=cid,ordinal=0,text=text,chunk_text=text,chunk_text_sha256=hashlib.sha256(text.encode()).hexdigest(),runtime_document_id=did,runtime_version_id=vid)])
    mapping.update(runtime_document_id=did,runtime_version_id=vid,visibility='COMPANY',checksum=doc.content_sha256)
    candidate=dict(evidence_id=cid,rank=1,passages=[dict(runtime_source=dict(chunk_id=cid,document_id=did,document_version_id=vid),mapping=mapping['chunks'][0])])
    paths=[]
    for s in case.access['replay'].protocol['strategies']:
        cfg=dict(strategy=s['strategy_id'],split='test',held_out_binding=case.access['replay'].binding,top_k=5,mode='retrieval_only',repetitions=1,
            dataset_id=data.dataset_id,dataset_version=data.dataset_version,selected_question_ids=case.payload['splits']['test'],
            snapshot_replay=dict(document_entries=60,query_entries=140,external_embedding_requests=0,manifest_sha256='a'*64,sqlite_sha256='b'*64))
        if s['strategy_id']!='exact_pgvector_cosine':cfg['strategy_configuration']={k:s[k] for k in ('vector_depth','lexical_depth','rrf_k','weights','lexical_query_mode')}
        rows=[dict(question_id=qid,repetition=1,split='test',category='direct_fact',role='employee',strategy_id=s['strategy_id'],status='success',outcome='retrieved',retrieved_evidence=[candidate],supplied_evidence=[],latency_ns=dict(retrieval_ns=2,total_ns=3,preparation_ns=None,generation_ns=None)) for qid in case.payload['splits']['test']]
        raw=dict(artifact_schema_version=2,chunk_hash_convention='sha256-exact-utf8-no-normalization',dataset_fingerprint=data.fingerprint,status='completed',configuration=cfg,configuration_fingerprint=held.fingerprint(cfg),results=rows,
            source_file_checksums=data.source_file_checksums,corpus=dict(mapping=[mapping]),disposable_database_removed=True,conversation_rows=0,message_rows=0,
            counts=dict(selected=140,planned=140,executed=140,success=140,failed=0,skipped=0))
        directory=case.root/s['strategy_id'];directory.mkdir();path=directory/'run.json';path.write_text(json.dumps(raw));paths.append(path)
    return paths

def test_raw_lock_and_separate_scoring_authorization(case,monkeypatch):
    paths=fake_runs(case)
    loader=Mock(side_effect=AssertionError('premature labels'))
    with monkeypatch.context() as m:
        m.setattr(reporting,'load_dataset',loader)
        with pytest.raises(ValueError):reporting.evaluate_artifact(paths[0],case.path)
        with pytest.raises(ValueError):reporting.evaluate_artifact(paths[0],case.path,held_out_access=case.access['score'],locked_runs=paths)
        loader.assert_not_called()
    for path in paths:held.lock_raw_run(path,case.access['replay'])
    with pytest.raises(ValueError):held.verify_raw_locks(paths,case.access['replay'])
    summary=score_locked_runs(paths,case.path,case.root/'scored',case.access['score'])
    assert summary['status']=='PASS'
    comparison=summary['paired']['hybrid_vector_lexical_or_rrf_v1_minus_exact_pgvector_cosine']['known_relevant_source_recall']
    assert comparison['n']==140 and comparison['mean_difference']==0 and comparison['ties']==140
    evaluation=json.loads((case.root/'scored/exact_pgvector_cosine/evaluation.json').read_text())
    assert evaluation['aggregate']['metrics']['candidate_ndcg_at_k']['mean'] is None
    paths[0].write_text(paths[0].read_text()+' ')
    with pytest.raises(ValueError,match='lock_mismatch'):held.verify_raw_locks(paths,case.access['score'])

@pytest.mark.parametrize('change',['failed','incomplete','missing','snapshot','configuration'])
def test_failed_or_inconsistent_raw_runs_never_lock(case,change):
    paths=fake_runs(case);raw=json.loads(paths[0].read_text())
    if change=='failed':raw['results'][0]['status']='failed'
    elif change=='incomplete':raw['status']='incomplete'
    elif change=='missing':raw['results'].pop()
    elif change=='snapshot':raw['configuration']['snapshot_replay']['query_entries']=139;raw['configuration_fingerprint']=held.fingerprint(raw['configuration'])
    else:raw['configuration']['top_k']=6
    paths[0].write_text(json.dumps(raw))
    with pytest.raises(ValueError):held.lock_raw_run(paths[0],case.access['replay'])
    assert not paths[0].with_name('run.lock.json').exists()
