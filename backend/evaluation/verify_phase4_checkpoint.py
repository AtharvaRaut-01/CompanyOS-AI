"""Reuse verified regression envelope, remove its out-of-test held-out deserialization.

Only existing tests may open the actual canonical manifest. No held-out text or
labels are read by this launcher, retained for guards, or exposed on failures.
"""
import importlib.util,json,pathlib,sys,types,hashlib
import argparse,os
parser=argparse.ArgumentParser(description='Offline isolated Phase 4 regression; never enables providers or held-out execution.')
parser.add_argument('--output',required=True,type=pathlib.Path)
parser.add_argument('--source-root',type=pathlib.Path)
parser.add_argument('--tests',nargs='+')
options=parser.parse_args()
REPOSITORY_ROOT=pathlib.Path(__file__).resolve().parents[2]
ROOT=(options.source_root or REPOSITORY_ROOT).resolve()
OUT=options.output.resolve()

OUT.mkdir(exist_ok=False);sys.path.insert(0,str(ROOT/'backend'))
old=REPOSITORY_ROOT/'backend/evaluation/results/phase36-final-regression-20261206/run_regression.py'
source=old.read_text(encoding='utf-8')
removed="    payload=json.loads(canonical.read_text(encoding='utf-8'))\n    heldout_texts={hashlib.sha256(q['text'].encode()).hexdigest() for q in payload['questions'] if q['split']=='test'}\n    del payload"
assert source.count(removed)==1
source=source.replace(removed,"    heldout_texts=set()  # Actual query content is never read by this launcher.")
envelope=types.ModuleType('phase4_verified_envelope');envelope.__file__=str(old)
if options.tests:
    source=source.replace("'tests',str(ROOT/'backend/evaluation/results/phase35-repository-recovery-20261206/test_repository_recovery.py')", ','.join(repr(x) for x in options.tests))
exec(compile(source,str(old),'exec'),envelope.__dict__)
envelope.OUT=OUT;envelope.ROOT=ROOT
envelope.__file__=str(ROOT/'backend/evaluation/verify_phase4_checkpoint.py')
os.chdir(ROOT/'backend')
sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'backend/tests')]
# Recovery utility code is stable and already tracked; candidate exports include it.
canonical=(ROOT/'backend/evaluation/datasets/enterprise_v1/evaluation_manifest.json').resolve()
active=[None];audit=dict(manifest_reads_inside_existing_tests=0,outside_test_read_attempts=0,actual_heldout_execution_attempts=0,actual_heldout_scoring_attempts=0)
def audit_open(event,args):
    if event=='open' and isinstance(args[0],(str,bytes)):
        p=pathlib.Path(args[0].decode() if isinstance(args[0],bytes) else args[0])
        if p.resolve()==canonical:
            if active[0] is None or 'test_okf_' in active[0]:
                audit['outside_test_read_attempts']+=1;raise AssertionError('actual_manifest_access_only_in_existing_regression_tests')
            audit['manifest_reads_inside_existing_tests']+=1
sys.addaudithook(audit_open)
from app.services import benchmark_runner as runner
original_batch=runner.run_batch;original_questions=runner.execute_questions
def check_config(config,selected=()):
    if pathlib.Path(config.dataset).resolve()==canonical and (config.split!='development' or any(q.split!='development' for q in selected)):
        audit['actual_heldout_execution_attempts']+=1;raise AssertionError('actual_heldout_execution_forbidden')
def batch(config,*a,**kw):check_config(config);return original_batch(config,*a,**kw)
def questions(factory,user_ids,selected,config,*a,**kw):check_config(config,selected);return original_questions(factory,user_ids,selected,config,*a,**kw)
runner.run_batch=batch;runner.execute_questions=questions
from app.services import benchmark_heldout_scoring as scoring
original_score=scoring.score_locked_runs
def score(paths,dataset,*a,**kw):
    if pathlib.Path(dataset).resolve()==canonical:
        audit['actual_heldout_scoring_attempts']+=1;raise AssertionError('actual_heldout_scoring_forbidden')
    return original_score(paths,dataset,*a,**kw)
scoring.score_locked_runs=score
import pytest
original_pytest=pytest.main
class Scope:
    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_protocol(self,item,nextitem):
        active[0]=item.nodeid
        try:yield
        finally:active[0]=None
    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_makereport(self,item,call):
        outcome=yield;report=outcome.get_result()
        if report.failed and any(x in item.nodeid for x in ('test_enterprise_evaluation_dataset','test_benchmark_runner','test_benchmark_reporting','test_benchmark_provenance_v2','test_benchmark_snapshot_builder','test_benchmark_live_provider')):
            report.longrepr='Existing manifest validation test failed; content suppressed to protect held-out records.'
            report.sections=[]
pytest.main=lambda args,plugins:original_pytest(args,plugins=[*plugins,Scope()])
code=envelope.main()
(OUT/'heldout-access-audit.json').write_text(json.dumps(audit|dict(launcher_deserializes_heldout_records=False,original_envelope_sha256=hashlib.sha256(old.read_bytes()).hexdigest(),approved_scope='Existing regression tests only; read-only schema/deserialization/integrity. No actual test split execution or scoring.'),indent=2)+'\n')
assert not any(v for k,v in audit.items() if k!='manifest_reads_inside_existing_tests')
sys.exit(code)
