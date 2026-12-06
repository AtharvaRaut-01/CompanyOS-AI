"""Compile source in memory and run read-only host Git/integrity checks."""
import ast
from collections import Counter
import difflib
import hashlib
import json
from pathlib import Path
import subprocess

OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[3]
BACKEND=ROOT/'backend'

def sha(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

def main():
    protocol_path=ROOT/'docs/rag-benchmark/FINAL_EVALUATION_PROTOCOL_v1.0.0.json'
    assert sha(protocol_path)=='5d4dd44f7962c83bd6fed81574a4febf48c381d3ae0ee54dba5dc7b7351ca10d'
    protocol=json.loads(protocol_path.read_text())
    frozen=protocol['implementation_review']['current_code_groups_sha256']
    immutable={name:h for group in protocol['implementation_review']['immutable_groups'] for name,h in frozen[group].items()}
    assert all(sha(ROOT/name)==h for name,h in immutable.items())
    changed=['backend/app/services/'+name for name in ('benchmark_heldout.py','benchmark_heldout_scoring.py',
        'benchmark_live_provider.py','benchmark_snapshot_builder.py','benchmark_runner.py','benchmark_reporting.py')]
    changed+=['backend/evaluation/'+name for name in ('build_semantic_snapshot.py','run_benchmark.py','evaluate_benchmark.py')]
    changed+=['backend/tests/test_benchmark_heldout_readiness.py']
    inputs=json.loads((OUT/'preserved_inputs.json').read_text())
    differences=[]
    for name,h in inputs.items():
        current=sha(ROOT/name)
        if current!=h:
            normalized_name=Path(name).as_posix()
            assert normalized_name in changed,name
            differences.append(dict(path=normalized_name,before=h,after=current))
    assert len(differences)==7
    files=sorted((BACKEND/'app').rglob('*.py'))+sorted((BACKEND/'evaluation').glob('*.py'))+[ROOT/changed[-1]]
    for path in files:compile(path.read_text(encoding='utf-8-sig'),str(path),'exec')
    def function_ast(path,name):
        return ast.dump(next(x for x in ast.parse(path.read_text()).body if isinstance(x,ast.FunctionDef) and x.name==name),include_attributes=False)
    assert function_ast(OUT/'before/backend/app/services/benchmark_runner.py','snapshot_replay_spec')==function_ast(ROOT/'backend/app/services/benchmark_runner.py','snapshot_replay_spec')
    assert function_ast(OUT/'before/backend/app/services/benchmark_reporting.py','aggregate')==function_ast(ROOT/'backend/app/services/benchmark_reporting.py','aggregate')
    git_results=[]
    for args in [['diff','--check','--',*changed],['diff','--cached','--quiet'],['rev-parse','HEAD'],['branch','--show-current']]:
        result=subprocess.run(['git','-C',str(ROOT),*args],capture_output=True,text=True)
        git_results.append(dict(arguments=args,exit_code=result.returncode,stdout=result.stdout,stderr=result.stderr))
        assert result.returncode==0,(args,result.stdout,result.stderr)
    # Git diff ignores untracked files; check every changed file against NUL too.
    for name in changed:
        result=subprocess.run(['git','-C',str(ROOT),'diff','--no-index','--check','--','NUL',name],capture_output=True,text=True)
        git_results.append(dict(arguments=['diff','--no-index','--check','NUL',name],exit_code=result.returncode,stdout=result.stdout,stderr=result.stderr,
            interpretation='No-index exit 1 denotes differing file content; whitespace diagnostics must remain empty. Existing Git CRLF conversion warnings are informational.'))
        assert result.returncode in (0,1) and not result.stdout and (not result.stderr or result.stderr.startswith('warning:') and 'LF will be replaced by CRLF' in result.stderr),(name,result.stdout,result.stderr)
    patch=[]
    for name in changed:
        before=OUT/'before'/name
        old=before.read_text().splitlines(keepends=True) if before.exists() else []
        new=(ROOT/name).read_text().splitlines(keepends=True)
        patch.extend(difflib.unified_diff(old,new,fromfile='a/'+name,tofile='b/'+name))
    (OUT/'compatibility_diff.patch').write_text(''.join(patch),encoding='utf-8')
    tests=json.loads((OUT/'focused-tests.json').read_text())
    assert tests['exit_code']==0 and tests['network_attempts']==tests['real_manifest_open_attempts']==0
    assert len([r for r in tests['results'] if r['when']=='call' and r['outcome']=='passed'])==100
    value=dict(status='PASS',compilation=dict(exit_code=0,files=len(files),method='compile(source, path, exec) in memory; no module execution'),
        git=git_results,changed_files=changed,authorized_frozen_file_changes=differences,
        unchanged_preserved_input_count=len(inputs)-len(differences),immutable_implementation_files_verified=len(immutable),
        protocol_sha256=sha(protocol_path),legacy_snapshot_exception_unchanged=True,aggregate_arithmetic_unchanged=True,
        database_cleanup=dict(applicable=False,reason='Synthetic suite starts no database/container; connection guard reports zero network/database attempts. No runtime resources were created.',connections=0,containers_started=0),
        dependency_or_migration_changes=False,production_changes=False,canonical_record_inspection=False,
        prior_sandbox_tests='Default and workspace pytest fixture directories were inaccessible due to Windows ACLs. Authorized host execution used fresh fixture directories and explicit network/manifest guards.',
        corrected_synthetic_failure='A scoped Retry-After >60-second case failed the initial focused run (98 passed, one failed); immediate rejection fixed it. A repository-root scoring CLI help check was added; final guarded run 100 passed.')
    (OUT/'verification.json').write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:value[k] for k in ('status','compilation','unchanged_preserved_input_count','immutable_implementation_files_verified','database_cleanup')},indent=2))

if __name__=='__main__':main()
