"""One authorized three-way replay job; no labels, evaluator or live provider."""
import os,json,pathlib,sys,subprocess,shlex,time,datetime
from dataclasses import asdict
OUT=pathlib.Path(__file__).resolve().parent
ROOT=OUT.parents[3]
os.environ['GEMINI_API_KEY']='';os.environ['DATABASE_URL']=''
sys.path.insert(0,str(ROOT/'backend'))
from app.services.benchmark_heldout import authorize,project_inputs,validate_replay_snapshot,digest
from app.services.benchmark_runner import build_snapshot_plan,fingerprint
from app.services.benchmark_embedding_snapshot import SnapshotReplayProvider

def main():
    checks=json.loads((OUT/'integrity-preflight.json').read_text())
    assert all(digest(ROOT/p)==h for p,h in checks.items())
    receipt_path=ROOT/'backend/evaluation/results/phase35-heldout-readiness-20261206/readiness_receipt.json'
    receipt=json.loads(receipt_path.read_text())
    access=authorize(protocol_path=ROOT/'docs/rag-benchmark/FINAL_EVALUATION_PROTOCOL_v1.0.0.json',expected_protocol_sha256=checks['docs/rag-benchmark/FINAL_EVALUATION_PROTOCOL_v1.0.0.json'],readiness_receipt=receipt_path,expected_readiness_sha256=digest(receipt_path),explicit=True,action='replay')
    snapshot=ROOT/'backend/evaluation/results/phase35-semantic-heldout-v1'
    mh=checks['backend/evaluation/results/phase35-semantic-heldout-v1/manifest.json'];sh=checks['backend/evaluation/results/phase35-semantic-heldout-v1/vectors.sqlite3']
    validate_replay_snapshot(snapshot,access,mh,sh)
    dataset_path=ROOT/'backend/evaluation/datasets/enterprise_v1/evaluation_manifest.json'
    data=project_inputs(dataset_path,access,replay=True)
    plan=build_snapshot_plan(data,data.questions,dataset_path,'gemini-embedding-2',held_out_access=access)
    replay=SnapshotReplayProvider(snapshot,spec=plan.spec)
    assert len(data.questions)==140 and fingerprint([asdict(q) for q in plan.spec.queries])=='44c7927c5bfd1da14db236d3b38527bfbcb9b4bdaefddd2e2984d89deececf82'
    (OUT/'label-free-preflight.json').write_text(json.dumps(dict(status='PASS',inputs=140,documents=60,model=replay.embedding_model,dimensions=768,query_set_fingerprint=fingerprint([asdict(q) for q in plan.spec.queries]),corpus_fingerprint=plan.spec.corpus_fingerprint,dataset_fingerprint=data.fingerprint,credentials_disabled=True,application_database_disabled=True,labels_loaded=False),indent=2))
    with (OUT/'execution-start.json').open('x') as f:json.dump(dict(started_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),maximum_executions=420,automatic_retries=False),f)
    results=[]
    for short in ('vector','and','or'):
        target=ROOT/f'backend/evaluation/results/phase35-final-{short}-v1'
        assert not target.exists()
        command=receipt['future_commands']['replay_'+short]
        for key,value in [('$readinessSha256',digest(receipt_path)),('$approvedSnapshotManifestSha256',mh),('$approvedSnapshotSqliteSha256',sh)]:command=command.replace(key,"'"+value+"'")
        (OUT/(short+'-command.txt')).write_text(command+'\n')
        start=time.monotonic()
        with (OUT/(short+'-execution.log')).open('w') as log:r=subprocess.run(shlex.split(command)[1:],cwd=ROOT,env=os.environ.copy(),stdout=log,stderr=subprocess.STDOUT)
        results.append(dict(strategy=short,exit_code=r.returncode,elapsed_seconds=time.monotonic()-start,output=str(target.relative_to(ROOT))))
        (OUT/'execution-results.json').write_text(json.dumps(results,indent=2)+'\n')
        print(json.dumps(results[-1]),flush=True)
        replay.verify_unchanged()
        if r.returncode:
            (OUT/'CHECKPOINT.txt').write_text('BLOCKED: one authorized '+short+' invocation failed; preserve logs and any incomplete run. No automatic retry or later strategy execution. No scoring/labels. See execution-results.json.\n')
            return r.returncode
    return 0

if __name__=='__main__':raise SystemExit(main())
