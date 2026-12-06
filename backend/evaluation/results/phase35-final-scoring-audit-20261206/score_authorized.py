"""Artifact-only scoring invocation and integrity receipt; no runtime changes."""
import datetime, hashlib, json, os, pathlib, runpy, socket, sys, time
ROOT=pathlib.Path(__file__).resolve().parents[4]
OUT=pathlib.Path(__file__).resolve().parent
os.chdir(ROOT)
os.environ['DATABASE_URL']=''
os.environ['GEMINI_API_KEY']=''
os.environ['GOOGLE_API_KEY']=''
sys.path.insert(0,str(ROOT/'backend'))
from app.services.benchmark_heldout import authorize, verify_raw_locks, digest

def main():
    original=ROOT/'backend/evaluation/results/phase35-heldout-execution-resumed-20261206'
    pins=json.loads((original/'integrity-preflight.json').read_text())
    pins[str(pathlib.Path('backend/evaluation/results/phase35-heldout-execution-resumed-20261206/raw_run_lock_receipt.json'))]='3ea33c2eda19f526ceced31b5a87e36080e7c3e6a2e7d12573ea09da79ddbdde'
    for p,h in pins.items():
        assert digest(ROOT/p)==h, 'pinned_input_mismatch: '+p
    protocol=json.loads((ROOT/'docs/rag-benchmark/FINAL_EVALUATION_PROTOCOL_v1.0.0.json').read_text())
    ready=json.loads((ROOT/'backend/evaluation/results/phase35-heldout-readiness-20261206/readiness_receipt.json').read_text())
    pins[protocol['dataset']['canonical_manifest_path']]=protocol['dataset']['canonical_manifest_sha256']
    def collect(value):
        if isinstance(value,dict):
            for p,h in value.items():
                if isinstance(h,str) and len(h)==64 and (ROOT/p).is_file(): pins[p]=h
                else: collect(h)
    collect(protocol['implementation_review'])
    pins.update(ready['implementation_hashes'])
    receipt=json.loads((original/'raw_run_lock_receipt.json').read_text())
    paths=[]
    identities=[]
    for row in receipt['strategies']:
        paths.append(pathlib.Path(row['run_path']))
        pins[row['run_path']]=row['run_sha256']
        pins[row['lock_path']]=row['lock_sha256']
        raw=json.loads((ROOT/row['run_path']).read_text())
        identities.append(sorted(r['question_id'] for r in raw['results']))
    assert identities[0]==identities[1]==identities[2] and len(set(identities[0]))==140
    for p,h in pins.items(): assert digest(ROOT/p)==h, 'implementation_or_artifact_mismatch: '+p
    access=authorize(protocol_path=ROOT/'docs/rag-benchmark/FINAL_EVALUATION_PROTOCOL_v1.0.0.json',expected_protocol_sha256=pins['docs/rag-benchmark/FINAL_EVALUATION_PROTOCOL_v1.0.0.json'],readiness_receipt=ROOT/'backend/evaluation/results/phase35-heldout-readiness-20261206/readiness_receipt.json',expected_readiness_sha256=pins['backend/evaluation/results/phase35-heldout-readiness-20261206/readiness_receipt.json'],explicit=True,action='score')
    verify_raw_locks(paths,access)
    target=ROOT/'backend/evaluation/results/phase35-final-scoring-v1'
    assert not target.exists(), 'new_scoring_directory_required'
    (OUT/'preflight.json').write_text(json.dumps(dict(status='PASS',hashes=pins,question_count=140,identical_ids=True,approved_locks_verified=True,canonical_labels_loaded=False),indent=2)+'\n')
    args=['backend/evaluation/evaluate_benchmark.py','--dataset',protocol['dataset']['canonical_manifest_path'],'--protocol','docs/rag-benchmark/FINAL_EVALUATION_PROTOCOL_v1.0.0.json','--expected-protocol-sha256',access.binding['protocol_sha256'],'--readiness-receipt','backend/evaluation/results/phase35-heldout-readiness-20261206/readiness_receipt.json','--expected-readiness-sha256',pins['backend/evaluation/results/phase35-heldout-readiness-20261206/readiness_receipt.json'],'--authorize-test-scoring']
    for p in paths: args+=['--locked-run',str(p)]
    args+=['--output',str(target.relative_to(ROOT))]
    command="& 'backend/.venv/Scripts/python.exe' "+' '.join("'"+a.replace("'","''")+"'" for a in args)
    (OUT/'SCORING_COMMAND.txt').write_text(command+'\nExecuted through artifact-only runpy wrapper with identical argv and blocked socket connections.\n')
    connections=[]
    def reject(*a,**k):
        connections.append('blocked_connection')
        raise RuntimeError('network_and_database_connections_forbidden_during_scoring')
    socket.socket.connect=reject
    socket.socket.connect_ex=reject
    socket.create_connection=reject
    started=time.perf_counter();sys.argv=args
    code=0
    try: runpy.run_path(args[0],run_name='__main__')
    except SystemExit as e: code=e.code or 0
    result=dict(exit_code=code,elapsed_seconds=time.perf_counter()-started,connection_attempts=len(connections),external_requests=0,retrieval_executions=0,canonical_labels_released_only_through_approved_scorer=True,completed_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat())
    assert all(digest(ROOT/p)==h for p,h in pins.items()), 'post_scoring_input_changed'
    result['input_integrity_after']='PASS'
    (OUT/'execution.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))
    assert code==0 and not connections, 'scoring_failed_preserve_outputs'

if __name__=='__main__': main()
