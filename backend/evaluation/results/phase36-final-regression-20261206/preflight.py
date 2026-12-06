import datetime,hashlib,importlib.util,json,os,pathlib,subprocess,sys,time
ROOT=pathlib.Path(__file__).resolve().parents[4]; OUT=pathlib.Path(__file__).resolve().parent
os.chdir(ROOT);sys.path.insert(0,str(ROOT/'backend'))
os.environ['DATABASE_URL']='';os.environ['GEMINI_API_KEY']='';os.environ['GOOGLE_API_KEY']=''
CONTAINER='companyos-pgtest-20261120-02'
def run(args):
    p=subprocess.run(args,capture_output=True,timeout=60)
    if p.returncode:raise RuntimeError('preflight command failed: '+args[0])
    return p.stdout
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(n,v):(OUT/n).write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')
def dbstate():
    info=json.loads(run(['docker','inspect',CONTAINER]))[0]
    env=dict(x.split('=',1) for x in info['Config']['Env'] if '=' in x);user=env.get('POSTGRES_USER','postgres')
    def sql(s):return run(['docker','exec',CONTAINER,'psql','-X','-A','-t','-U',user,'-d','companyos_test','-c',s]).decode().strip()
    dump=run(['docker','exec',CONTAINER,'pg_dump','-U',user,'--no-owner','--no-privileges','companyos_test'])
    normalized=b'\n'.join(x for x in dump.splitlines() if not x.startswith((b'\\restrict ',b'\\unrestrict ')))
    return dict(database='companyos_test',version=sql('SHOW server_version'),pgvector=sql("SELECT extversion FROM pg_extension WHERE extname='vector'"),schemas=sql("SELECT nspname FROM pg_namespace WHERE nspname NOT LIKE 'pg_%' AND nspname<>'information_schema' ORDER BY 1").splitlines(),databases=sql('SELECT datname FROM pg_database WHERE NOT datistemplate ORDER BY 1').splitlines(),logical_dump_sha256=hashlib.sha256(normalized).hexdigest())
def main():
    pins=json.loads((ROOT/'backend/evaluation/results/phase354-final-report-20261206/preserved_inputs_after.json').read_text())
    pins['docs/rag-benchmark/FINAL_COMPARATIVE_BENCHMARK_REPORT.md']='c54d0d7a9c0bec4c7d3f1d19e6eca7a7cfb55aa4bb61875672ae8b6df0963edd'
    assert all(sha(ROOT/p)==h for p,h in pins.items())
    # Protect all runtime/test sources as well as prior benchmark evidence.
    for directory in ('backend/app','backend/tests','backend/evaluation'):
        for p in (ROOT/directory).glob('**/*.py'):
            if 'results' not in p.parts and '__pycache__' not in p.parts:pins[str(p.relative_to(ROOT))]=sha(p)
    save('preserved_before.json',pins)
    branch=run(['git','branch','--show-current']).decode().strip();assert branch=='feature/rag-benchmark-platform'
    head=run(['git','rev-parse','HEAD']).decode().strip()
    for args,name in [(['git','status','--porcelain=v1','--untracked-files=no'],'git-tracked-before.txt'),(['git','diff','--cached','--binary'],'git-staged-before.bin')]: (OUT/name).write_bytes(run(args))
    path=ROOT/'backend/evaluation/results/phase35-repository-recovery-20261206/repository_preflight.py';s=importlib.util.spec_from_file_location('recovery',path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
    recovery=m.verify();save('repository-recovery-before.json',recovery)
    info=json.loads(run(['docker','inspect',CONTAINER]))[0];save('original-container-state.json',dict(name=CONTAINER,id=info['Id'],running=info['State']['Running'],status=info['State']['Status'],image=info['Image']))
    assert info['NetworkSettings']['Ports'].get('5432/tcp') in (None,[{'HostIp':'127.0.0.1','HostPort':'55432'}])
    if not info['State']['Running']:run(['docker','start',CONTAINER])
    for _ in range(40):
        p=subprocess.run(['docker','exec',CONTAINER,'pg_isready'],capture_output=True)
        if p.returncode==0:break
        time.sleep(.5)
    else:raise RuntimeError('test_database_not_ready')
    state=dbstate();assert state['pgvector']=='0.8.7';save('database-before.json',state)
    save('preflight.json',dict(status='PASS',branch=branch,head=head,docker_version=run(['docker','version','--format','{{.Server.Version}}']).decode().strip(),database=state,live_credentials_disabled=True,application_database_disabled=True,frozen_input_count=len(pins),repository_diff=recovery['raw_diff_sha256']))
    print('Preflight PASS; isolated test database available; credentials and application DATABASE_URL disabled.')
if __name__=='__main__':main()
