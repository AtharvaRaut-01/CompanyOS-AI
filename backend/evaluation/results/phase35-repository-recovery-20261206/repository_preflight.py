"""Read-only recovery check; scoped Git option only, never runs retrieval."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[4]
sys.path.insert(0,str(ROOT/'backend'))
os.environ['DATABASE_URL']=''
os.environ['GEMINI_API_KEY']=''
from app.services.benchmark_runner import repository_metadata

WARNING=re.compile(rb"warning: in the working copy of '[^\r\n']+', (?:LF will be replaced by CRLF|CRLF will be replaced by LF) the next time Git touches it")

def recognized(stderr):
    lines=stderr.splitlines()
    if any(WARNING.fullmatch(line) is None for line in lines):
        raise ValueError('unexpected_git_stderr')
    return [line.decode('utf-8') for line in lines]

@contextmanager
def scoped_line_ending_option():
    # Equivalent to git -c core.safecrlf=false; environment belongs only to this
    # process/its children and is restored. No Git config file is written.
    count=int(os.environ.get('GIT_CONFIG_COUNT','0'))
    added={'GIT_CONFIG_COUNT':str(count+1),f'GIT_CONFIG_KEY_{count}':'core.safecrlf',f'GIT_CONFIG_VALUE_{count}':'false'}
    before={k:os.environ.get(k) for k in added}
    try:
        os.environ.update(added)
        yield
    finally:
        for key,value in before.items():
            if value is None:os.environ.pop(key,None)
            else:os.environ[key]=value

def verify():
    plain=subprocess.run(['git','-C',str(ROOT),'diff','--binary','HEAD'],capture_output=True,timeout=30)
    if plain.returncode:raise ValueError('git_diff_failed')
    warnings=recognized(plain.stderr)
    scoped=subprocess.run(['git','-C',str(ROOT),'-c','core.safecrlf=false','diff','--binary','HEAD'],capture_output=True,timeout=30)
    if scoped.returncode or scoped.stderr or scoped.stdout!=plain.stdout:
        raise ValueError('scoped_git_output_not_identical')
    with scoped_line_ending_option():
        metadata=repository_metadata()  # Original strict stderr guard unchanged.
    if metadata['tracked_diff_sha256']!=hashlib.sha256(plain.stdout).hexdigest():
        raise ValueError('repository_fingerprint_changed')
    return dict(status='PASS',recognized_warnings=warnings,git_option='core.safecrlf=false',scope='Process and child commands only; restore afterward',
        unmodified_repository_metadata=metadata,raw_diff_bytes=len(plain.stdout),raw_diff_sha256=hashlib.sha256(plain.stdout).hexdigest(),
        command_stdout_identical=True,global_or_local_git_config_changed=False,runtime_source_changed=False,retrieval_executed=False)

if __name__=='__main__':
    result=verify()
    (Path(__file__).parent/'corrected-preflight.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k!='unmodified_repository_metadata'},indent=2))
