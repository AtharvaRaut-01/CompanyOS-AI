"""Authorized single-pass resume, with the verified non-mutating Git scope."""
import importlib.util,json,os,pathlib,subprocess,hashlib
OUT=pathlib.Path(__file__).resolve().parent
ROOT=OUT.parents[3]
os.environ['GEMINI_API_KEY']='';os.environ['DATABASE_URL']=''
def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
def main():
    recovery=ROOT/'backend/evaluation/results/phase35-repository-recovery-20261206'
    assert hashlib.sha256((recovery/'recovery_receipt.json').read_bytes()).hexdigest()=='cbde21a9eac5d095750ab9003d271708975b36d04876f1559212a7d5800ce1a7'
    r=module('recovery',recovery/'repository_preflight.py');check=r.verify()
    assert check['raw_diff_sha256']=='a7def5a0c9174664007095dab062907012de148c134c3bfb2e114a9d605b0bd6'
    (OUT/'repository-recovery-preflight.json').write_text(json.dumps(check,indent=2)+'\n')
    for args in [['docker','info','--format','{{.ServerVersion}}'],['docker','image','inspect','pgvector/pgvector:pg18-trixie','--format','{{.Id}}']]:
        result=subprocess.run(args,capture_output=True,text=True);assert result.returncode==0
        if 'inspect' in args:assert result.stdout.strip()=='sha256:ab49524d18df7200b74ac9a475e1db6297fc1eb57da4c214c63d10ecc4b754fa'
    runner=module('approved_execution',ROOT/'backend/evaluation/results/phase35-heldout-execution-20261206/execute_offline.py')
    runner.OUT=OUT
    with r.scoped_line_ending_option():
        return runner.main()
if __name__=='__main__':raise SystemExit(main())
