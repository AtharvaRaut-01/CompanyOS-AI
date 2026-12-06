"""Authorized host test runner: deny real corpus manifest and all connections."""
from pathlib import Path
import io
import json
import socket
import sys
import time

OUT=Path(__file__).resolve().parent
BACKEND=OUT.parents[2]
sys.path.insert(0,str(BACKEND))
sys.path.insert(0,str(BACKEND/'tests'))

class Guard:
    def __init__(self):self.network_attempts=0;self.canonical_open_attempts=0;self.results=[]
    def pytest_runtest_logreport(self,report):
        if report.when=='call' or report.failed:
            self.results.append(dict(nodeid=report.nodeid,when=report.when,outcome=report.outcome))

def main():
    import pytest
    guard=Guard();original=io.open;connect=socket.socket.connect
    canonical=(BACKEND/'evaluation/datasets/enterprise_v1/evaluation_manifest.json').resolve()
    def safe_open(file,*args,**kwargs):
        if isinstance(file,(str,Path)) and Path(file).resolve()==canonical:
            guard.canonical_open_attempts+=1
            raise AssertionError('Real mixed-split manifest access is forbidden in synthetic verification')
        return original(file,*args,**kwargs)
    def deny_connect(*args,**kwargs):
        guard.network_attempts+=1
        raise AssertionError('Network and database connections forbidden in synthetic verification')
    io.open=safe_open;socket.socket.connect=deny_connect
    base=OUT/(sys.argv[1] if len(sys.argv)>1 else 'tests-focused-final')
    if base.resolve().parent!=OUT.resolve():raise ValueError('Test basetemp must stay in this artifact directory')
    if base.exists():raise ValueError('Refusing to reuse a pytest basetemp')
    args=[
        'evaluation/results/phase35-repository-recovery-20261206/test_repository_recovery.py','tests/test_benchmark_heldout_readiness.py','tests/test_benchmark_embedding_snapshot.py',
        'tests/test_benchmark_metrics.py','tests/test_benchmark_mapping.py',
        'tests/test_benchmark_snapshot_builder.py','tests/test_benchmark_live_provider.py',
        'tests/test_benchmark_strategy_selection.py',
        '-k','not frozen_development_request_plan_is_60_plus_60 and not preparation_failure_preserves_request_counters and not synthetic_vector_and_hybrid_runs_share_settings_and_artifact_schema',
        '-q','--tb=short','--disable-warnings','-p','no:cacheprovider','--basetemp',str(base),
        '--junitxml',str(OUT/'focused-tests.xml')]
    started=time.monotonic()
    try:code=int(pytest.main(args,plugins=[guard]))
    finally:io.open=original;socket.socket.connect=connect
    value=dict(exit_code=code,elapsed_seconds=time.monotonic()-started,network_attempts=guard.network_attempts,
        real_manifest_open_attempts=guard.canonical_open_attempts,results=guard.results,
        selected_arguments=args,scope='Generated synthetic fixtures, synthetic pilot fixtures, fake clients and clocks only. No real held-out input, provider or database.')
    (OUT/'focused-tests.json').write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')
    return code if code else int(guard.network_attempts!=0 or guard.canonical_open_attempts!=0)

if __name__=='__main__':raise SystemExit(main())
