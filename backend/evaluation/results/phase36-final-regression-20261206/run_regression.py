"""Host regression envelope: offline guard, test-only DBs, full unfiltered suite."""
import contextlib,datetime,hashlib,importlib.util,json,os,pathlib,socket,subprocess,sys,time,threading
ROOT=pathlib.Path(__file__).resolve().parents[4];OUT=pathlib.Path(__file__).resolve().parent
os.chdir(ROOT/'backend');sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'backend/tests')]
for k in ('DATABASE_URL','GEMINI_API_KEY','GOOGLE_API_KEY'):os.environ[k]=''
os.environ['PYTHONDONTWRITEBYTECODE']='1';sys.dont_write_bytecode=True
def save(n,v):(OUT/n).write_text(json.dumps(v,indent=2,default=str)+'\n',encoding='utf-8')
def main():
    info=json.loads(subprocess.run(['docker','inspect','companyos-pgtest-20261120-02'],capture_output=True,check=True).stdout)[0]
    env=dict(x.split('=',1) for x in info['Config']['Env'] if '=' in x)
    from sqlalchemy.engine import URL
    url=URL.create('postgresql+psycopg',username=env.get('POSTGRES_USER','postgres'),password=env.get('POSTGRES_PASSWORD'),host='127.0.0.1',port=55432,database='companyos_test')
    from postgres_test_config import validate_postgres_test_url
    validate_postgres_test_url(url.render_as_string(hide_password=False))
    os.environ['DOCUMENT_RETRIEVAL_TEST_DATABASE_URL']=url.render_as_string(hide_password=False)
    # Only read-only validation/planning of the mixed manifest was authorized.
    canonical=ROOT/'backend/evaluation/datasets/enterprise_v1/evaluation_manifest.json'
    payload=json.loads(canonical.read_text(encoding='utf-8'))
    heldout_texts={hashlib.sha256(q['text'].encode()).hexdigest() for q in payload['questions'] if q['split']=='test'}
    del payload
    guards=dict(external_connection_attempts=0,unauthorized_database_attempts=0,actual_heldout_execution_attempts=0,actual_heldout_scoring_attempts=0)
    allowed_ports={55432}
    from sqlalchemy import event
    from sqlalchemy.engine import Engine
    @event.listens_for(Engine,'do_connect')
    def dbguard(dialect,record,cargs,cparams):
        if dialect.name=='postgresql':
            host=cparams.get('host');db=cparams.get('dbname');port=int(cparams.get('port',5432))
            if host not in ('127.0.0.1','localhost','::1') or db not in ('companyos_test','companyos_benchmark'):
                guards['unauthorized_database_attempts']+=1;raise AssertionError('application_or_remote_database_forbidden')
            allowed_ports.add(port)
    original_connect=socket.socket.connect;original_connect_ex=socket.socket.connect_ex
    pair_scope=threading.local();original_pair=socket.socketpair
    def local_pair(*args,**kwargs):
        pair_scope.active=True
        try:return original_pair(*args,**kwargs)
        finally:pair_scope.active=False
    socket.socketpair=local_pair
    def check(address):
        if getattr(pair_scope,'active',False) and isinstance(address,tuple) and address[0] in ('127.0.0.1','::1'):return
        if not isinstance(address,tuple) or address[0] not in ('127.0.0.1','localhost','::1') or address[1] not in allowed_ports:
            guards['external_connection_attempts']+=1;raise AssertionError('external_network_forbidden')
    def connect(self,address):check(address);return original_connect(self,address)
    def connect_ex(self,address):check(address);return original_connect_ex(self,address)
    socket.socket.connect=connect;socket.socket.connect_ex=connect_ex
    from app.services.benchmark_executor import BenchmarkExecutor
    execute=BenchmarkExecutor.execute
    def guarded_execute(self,session,*,request):
        if hashlib.sha256(request.query.encode()).hexdigest() in heldout_texts:
            guards['actual_heldout_execution_attempts']+=1;raise AssertionError('actual_heldout_execution_forbidden')
        return execute(self,session,request=request)
    BenchmarkExecutor.execute=guarded_execute
    from app.services import benchmark_reporting
    evaluate=benchmark_reporting.evaluate_artifact
    def guarded_evaluate(run_path,dataset_path,**kw):
        if pathlib.Path(dataset_path).resolve()==canonical.resolve():
            raw=json.loads(pathlib.Path(run_path).read_text())
            if raw.get('configuration',{}).get('split')=='test':
                guards['actual_heldout_scoring_attempts']+=1;raise AssertionError('actual_heldout_scoring_forbidden')
        return evaluate(run_path,dataset_path,**kw)
    benchmark_reporting.evaluate_artifact=guarded_evaluate
    path=ROOT/'backend/evaluation/results/phase35-repository-recovery-20261206/repository_preflight.py'
    spec=importlib.util.spec_from_file_location('recovery',path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    import pytest
    reports=[];collection=[]
    class Results:
        def pytest_runtest_logreport(self,report):
            reports.append(dict(nodeid=report.nodeid,when=report.when,outcome=report.outcome,duration=report.duration,subtest=hasattr(report,'context'),detail=str(report.longrepr) if report.failed or report.skipped else None))
        def pytest_collection_finish(self,session):collection.extend(i.nodeid for i in session.items)
    args=['tests',str(ROOT/'backend/evaluation/results/phase35-repository-recovery-20261206/test_repository_recovery.py'),'-vv','-ra','--tb=short','--basetemp',str(OUT/'pytest-temp'),f'--junitxml={OUT/"regression.xml"}']
    save('test-command.json',dict(command='backend/.venv/Scripts/python.exe '+str(pathlib.Path(__file__).relative_to(ROOT)),pytest_arguments=args,deselection=[],heldout_read_authorization='User explicitly authorized read-only manifest validation; actual held-out execution/scoring prohibited.',application_database_disabled=True,credentials_disabled=True))
    started=time.perf_counter()
    with (OUT/'regression.log').open('w',encoding='utf-8') as log,contextlib.redirect_stdout(log),contextlib.redirect_stderr(log),m.scoped_line_ending_option():
        code=pytest.main(args,plugins=[Results()])
    save('test-results.json',dict(exit_code=int(code),elapsed_seconds=time.perf_counter()-started,collected=len(collection),nodeids=collection,reports=reports,guards=guards,completed_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat()))
    print(json.dumps(dict(exit_code=int(code),collected=len(collection),elapsed_seconds=time.perf_counter()-started,guards=guards)))
    return int(code)
if __name__=='__main__':sys.exit(main())
