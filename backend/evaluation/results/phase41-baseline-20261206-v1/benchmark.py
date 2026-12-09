"""Invoke supported runner for fixed development-only deterministic baselines."""
import contextlib,hashlib,importlib.util,json,os,pathlib,socket,subprocess,sys,time
ROOT=pathlib.Path(__file__).resolve().parents[4];OUT=pathlib.Path(__file__).resolve().parent
os.chdir(ROOT);sys.path.insert(0,str(ROOT/'backend'))
for k in ('DATABASE_URL','GEMINI_API_KEY','GOOGLE_API_KEY'):os.environ[k]=''
sys.dont_write_bytecode=True
def save(n,v):(OUT/n).write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')
def main():
 regression=json.loads((OUT/'regression/test-results.json').read_text());assert regression['exit_code']==0
 from sqlalchemy import event
 from sqlalchemy.engine import Engine
 ports=set();guards=dict(external_connections=0,unsafe_databases=0,actual_heldout_runs=0)
 @event.listens_for(Engine,'do_connect')
 def validate(dialect,record,cargs,cparams):
  if dialect.name=='postgresql':
   if cparams.get('host') not in ('127.0.0.1','localhost','::1') or cparams.get('dbname')!='companyos_benchmark':
    guards['unsafe_databases']+=1;raise AssertionError('Only owned disposable benchmark database authorized')
   ports.add(int(cparams['port']))
 connect=socket.socket.connect
 def offline(self,address):
  if not isinstance(address,tuple) or address[0] not in ('127.0.0.1','localhost','::1') or address[1] not in ports:
   guards['external_connections']+=1;raise AssertionError('External network prohibited')
  return connect(self,address)
 socket.socket.connect=offline
 from app.services.embedding_service import GeminiEmbeddingService
 from google import genai
 def forbidden(*a,**kw):raise AssertionError('Live provider forbidden')
 genai.Client=forbidden;GeminiEmbeddingService._configured_client=forbidden
 path=ROOT/'backend/evaluation/results/phase35-repository-recovery-20261206/repository_preflight.py'
 spec=importlib.util.spec_from_file_location('recovery',path);recovery=importlib.util.module_from_spec(spec);spec.loader.exec_module(recovery)
 from evaluation.run_benchmark import main as runner
 from app.services.benchmark_reporting import evaluate_artifact,write_report
 dataset=ROOT/'backend/evaluation/datasets/enterprise_v1/evaluation_manifest.json';results=[]
 ids=None;corpus=None
 for short,strategy in [('vector','exact_pgvector_cosine'),('and','hybrid_vector_lexical_rrf'),('or','hybrid_vector_lexical_or_rrf_v1')]:
  target=OUT/('run-'+short)
  args=['--dataset',str(dataset),'--expected-fingerprint','99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a','--output',str(target),'--split','development','--strategy',strategy,'--provider','shake256-offline-v1','--mode','retrieval_only','--top-k','5','--repetitions','1']
  if short!='vector':args+=['--hybrid-vector-depth','20','--hybrid-lexical-depth','20','--hybrid-rrf-k','60']
  command="& 'backend/.venv/Scripts/python.exe' 'backend/evaluation/run_benchmark.py' "+' '.join("'"+s+"'" for s in args)
  (OUT/(short+'-command.txt')).write_text(command+'\n',encoding='utf-8')
  start=time.perf_counter()
  with (OUT/(short+'-execution.log')).open('w',encoding='utf-8') as log,contextlib.redirect_stdout(log),contextlib.redirect_stderr(log),recovery.scoped_line_ending_option():code=runner(args)
  assert code==0
  raw=json.loads((target/'run.json').read_text());assert raw['counts']['success']==60 and raw['counts']['failed']==0 and raw['disposable_database_removed']
  assert all(row['split']=='development' for row in raw['results'])
  selected=raw['configuration']['selected_question_ids'];stable=[(d['dataset_document_id'],d['dataset_version'],[c['chunk_id'] for c in d['chunks']]) for d in raw['corpus']['mapping']]
  if ids is None:ids=selected;corpus=stable
  else:assert selected==ids and stable==corpus
  report=evaluate_artifact(target/'run.json',dataset);assert report['security']['status']=='verified_safe'
  write_report(report,target/'evaluation')
  results.append(dict(strategy=strategy,short=short,exit_code=code,elapsed_seconds=time.perf_counter()-start,counts=raw['counts'],run=str((target/'run.json').relative_to(ROOT)),run_sha256=hashlib.sha256((target/'run.json').read_bytes()).hexdigest(),evaluation_sha256=hashlib.sha256((target/'evaluation/evaluation.json').read_bytes()).hexdigest(),configuration_fingerprint=raw['configuration_fingerprint']))
  save('benchmark-execution.json',dict(status='RUNNING' if len(results)<3 else 'PASS',strategies=results,guards=guards,api_calls=0,actual_heldout_runs=0))
  print(short+' complete: 60 successes; no failures.',flush=True)
 assert not any(guards.values())
if __name__=='__main__':main()
