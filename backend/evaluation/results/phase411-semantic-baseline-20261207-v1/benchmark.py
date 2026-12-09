"""Supported semantic replay only; one warm-up + three measured passes, no API."""
import contextlib,hashlib,importlib.util,json,os,pathlib,socket,subprocess,sys,time
ROOT=pathlib.Path(__file__).resolve().parents[4];OUT=pathlib.Path(__file__).resolve().parent
os.chdir(ROOT);sys.path.insert(0,str(ROOT/'backend'));sys.dont_write_bytecode=True
for key in ('DATABASE_URL','GEMINI_API_KEY','GOOGLE_API_KEY'):os.environ[key]=''
def save(n,v):(OUT/n).write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')
def main():
 assert json.loads((OUT/'regression/test-results.json').read_text())['exit_code']==0
 pre=json.loads((OUT/'cache-preflight.json').read_text());assert pre['status']=='PASS'
 snapshot=ROOT/pre['snapshot_directory']
 from sqlalchemy import event
 from sqlalchemy.engine import Engine
 allowed=set();guard=dict(external_connections=0,unsafe_databases=0,paid_provider_calls=0)
 @event.listens_for(Engine,'do_connect')
 def database(dialect,record,cargs,cparams):
  if dialect.name=='postgresql':
   if cparams.get('host') not in ('127.0.0.1','localhost','::1') or cparams.get('dbname')!='companyos_benchmark':guard['unsafe_databases']+=1;raise AssertionError('Only owned disposable benchmark database allowed')
   allowed.add(int(cparams['port']))
 old_connect=socket.socket.connect
 def connect(self,address):
  if not isinstance(address,tuple) or address[0] not in ('127.0.0.1','localhost','::1') or address[1] not in allowed:guard['external_connections']+=1;raise AssertionError('Offline replay cannot connect externally')
  return old_connect(self,address)
 socket.socket.connect=connect
 from google import genai
 from app.services.embedding_service import GeminiEmbeddingService
 def forbidden(*a,**kw):guard['paid_provider_calls']+=1;raise AssertionError('No live provider authorization')
 genai.Client=forbidden;GeminiEmbeddingService._configured_client=forbidden
 from app.services.benchmark_embedding_snapshot import SnapshotReplayProvider
 original_embed=SnapshotReplayProvider.embed_texts
 cache=dict(inputs=0,hits=0,misses=0,document_hits=0,query_hits=0)
 def observed_cache(self,texts,*,document_title):
  cache['inputs']+=len(texts)
  try:vectors=original_embed(self,texts,document_title=document_title)
  except Exception:cache['misses']+=len(texts);raise
  cache['hits']+=len(vectors);cache[self.stage+'_hits']+=len(vectors)
  return vectors
 SnapshotReplayProvider.embed_texts=observed_cache
 p=ROOT/'backend/evaluation/results/phase35-repository-recovery-20261206/repository_preflight.py';s=importlib.util.spec_from_file_location('recovery',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
 from evaluation.run_benchmark import main as runner
 from app.services.benchmark_reporting import evaluate_artifact,write_report
 dataset=ROOT/'backend/evaluation/datasets/enterprise_v1/evaluation_manifest.json';results=[]
 ids=None;corpus=None
 save('timing-protocol.json',dict(version='1.0.0',frozen_before_replay=True,split='development',questions=60,strategies=['exact_pgvector_cosine','hybrid_vector_lexical_rrf','hybrid_vector_lexical_or_rrf_v1'],top_k=5,hybrid_depths=[20,20],rrf_k=60,weights=[1,1],repetitions=4,warmup_repetition=1,measured_repetitions=[2,3,4],timing_observations_per_strategy=180,latency_method='Pool recorded nonnegative retrieval_ns and total_ns over measured repetitions; median and nearest-rank P95. Equal three repetitions per question. Setup/ingestion excluded; query cache lookup included. No network embedding latency in replay.',embedding_latency='Not measured: reuse of verified prior real-Gemini cache; zero new API calls. Do not report network latency as zero.',no_parameter_tuning=True,no_heldout_retrieval_or_scoring=True))
 for short,strategy in [('vector','exact_pgvector_cosine'),('and','hybrid_vector_lexical_rrf'),('or','hybrid_vector_lexical_or_rrf_v1')]:
  target=OUT/('run-'+short)
  args=['--dataset',str(dataset),'--expected-fingerprint','99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a','--output',str(target),'--split','development','--strategy',strategy,'--provider','semantic-snapshot-v1','--embedding-snapshot',str(snapshot),'--snapshot-model','gemini-embedding-2','--mode','retrieval_only','--top-k','5','--repetitions','4']
  if short!='vector':args+=['--hybrid-vector-depth','20','--hybrid-lexical-depth','20','--hybrid-rrf-k','60']
  (OUT/(short+'-command.txt')).write_text("& 'backend/.venv/Scripts/python.exe' 'backend/evaluation/run_benchmark.py' "+' '.join("'"+x+"'" for x in args)+'\n',encoding='utf-8')
  started=time.perf_counter()
  with (OUT/(short+'-execution.log')).open('w',encoding='utf-8') as log,contextlib.redirect_stdout(log),contextlib.redirect_stderr(log),m.scoped_line_ending_option():code=runner(args)
  assert code==0
  raw=json.loads((target/'run.json').read_text());assert raw['counts']==dict(selected=60,planned=240,executed=240,success=240,failed=0,skipped=0);assert raw['disposable_database_removed']
  assert all(x['split']=='development' for x in raw['results']);snap=raw['configuration']['snapshot_replay'];assert snap['external_embedding_requests']==0
  assert snap['manifest_sha256']==pre['manifest_sha256'] and snap['sqlite_sha256']==pre['sqlite_sha256']
  selected=raw['configuration']['selected_question_ids'];stable=[(d['dataset_document_id'],d['dataset_version'],[c['chunk_id'] for c in d['chunks']]) for d in raw['corpus']['mapping']]
  if ids is None:ids=selected;corpus=stable
  else:assert ids==selected and corpus==stable
  for q in selected:
   rankings=[[e['evidence_id'] for e in r['retrieved_evidence']] for r in raw['results'] if r['question_id']==q];assert len(rankings)==4 and all(v==rankings[0] for v in rankings)
  report=evaluate_artifact(target/'run.json',dataset);assert report['security']['status']=='verified_safe';write_report(report,target/'evaluation')
  results.append(dict(strategy=strategy,short=short,exit_code=code,elapsed_seconds=time.perf_counter()-started,counts=raw['counts'],run_sha256=hashlib.sha256((target/'run.json').read_bytes()).hexdigest(),evaluation_sha256=hashlib.sha256((target/'evaluation/evaluation.json').read_bytes()).hexdigest(),configuration_fingerprint=raw['configuration_fingerprint'],snapshot=snap,identical_rankings_across_repetitions=True))
  save('benchmark-execution.json',dict(status='PASS' if len(results)==3 else 'RUNNING',strategies=results,guards=guard,cache_lookups=cache,live_api_calls=0,incremental_cost_usd=0))
  print(short+' complete: 240 successes; ranking-stability/security PASS',flush=True)
 assert not any(guard.values())
 assert cache==dict(inputs=900,hits=900,misses=0,document_hits=180,query_hits=720)
if __name__=='__main__':main()
