"""Post-build validation only. No provider construction, retrieval or label loader."""
import sys,json,pathlib,hashlib,math,datetime
from dataclasses import asdict
OUT=pathlib.Path(__file__).resolve().parent
ROOT=OUT.parents[3]
sys.path.insert(0,str(ROOT/'backend'))
from app.services.benchmark_snapshot_builder import SnapshotBuilderConfig,plan_snapshot
from app.services.benchmark_embedding_snapshot import SnapshotReplayProvider
from app.services.benchmark_runner import fingerprint
from dotenv import dotenv_values

def main():
    target=ROOT/'backend/evaluation/results/phase35-semantic-heldout-v1'
    report=json.loads((target/'build-report.json').read_text());execution=json.loads((OUT/'live-execution.json').read_text())
    preflight=json.loads((OUT/'preflight.json').read_text())
    assert execution['exit_code']==0 and report['status']=='complete'
    config=SnapshotBuilderConfig(dataset=ROOT/'backend/evaluation/datasets/enterprise_v1/evaluation_manifest.json',expected_fingerprint=preflight['dataset_fingerprint'],output=OUT/'unused-validation-plan',split='test',model='gemini-embedding-2',expected_document_embeddings=60,expected_query_embeddings=140,maximum_requests=220,request_interval_seconds=1,protocol=ROOT/'docs/rag-benchmark/FINAL_EVALUATION_PROTOCOL_v1.0.0.json',expected_protocol_sha256='5d4dd44f7962c83bd6fed81574a4febf48c381d3ae0ee54dba5dc7b7351ca10d',readiness_receipt=ROOT/'backend/evaluation/results/phase35-heldout-readiness-20261206/readiness_receipt.json',expected_readiness_sha256='67a4c7d4624c5613bbcf2b261306427a256f25627526287d6f493fa2f792818d',authorize_test_preparation=True,dry_run=True)
    plan=plan_snapshot(config);replay=SnapshotReplayProvider(target,spec=plan.inputs.spec)
    metadata=(target/'manifest.json').read_bytes()+(target/'build-report.json').read_bytes()+(target/'preparation_binding.json').read_bytes()
    key=dotenv_values(ROOT/'backend/.env').get('GEMINI_API_KEY','')
    assert not key or key.encode() not in metadata
    checked=0
    for identity,text,title in plan.inputs.documents:
        vector=replay.embed_texts([text],document_title=title)[0]
        assert len(vector)==768 and all(math.isfinite(x) for x in vector) and any(vector)
        assert text.encode() not in metadata
        checked+=1
    replay.stage='query'
    for identity,text in plan.inputs.queries:
        vector=replay.embed_texts([text],document_title='')[0]
        assert len(vector)==768 and all(math.isfinite(x) for x in vector) and any(vector)
        assert text.encode() not in metadata
        checked+=1
    assert checked==200 and replay.document_count==60 and replay.query_count==140
    counters=report['provider_requests'];assert counters['successful']==200 and counters['embedding_inputs']==200 and counters['attempted']<=220
    assert counters['attempted']==counters['successful']+counters['failed'] and counters['retries']<=20 and not report.get('unresolved_attempts',0)
    sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
    assert all(sha(ROOT/name)==h for name,h in preflight['historical_hashes'].items())
    manifest=json.loads((target/'manifest.json').read_text());assert not {'relevance','expected_answer','answerability','rubric','forbidden_source_ids'}&set(manifest)
    replay.verify_unchanged()
    result=dict(status='PASS',snapshot_directory=str(target),document_entries=60,query_entries=140,planned_identities_complete=200,
        protocol_sha256=config.expected_protocol_sha256,readiness_sha256=config.expected_readiness_sha256,
        manifest_sha256=replay.manifest_sha256,sqlite_sha256=replay.sqlite_sha256,
        dataset_fingerprint=plan.inputs.spec.dataset_fingerprint,corpus_fingerprint=plan.inputs.spec.corpus_fingerprint,
        question_set_fingerprint=fingerprint([asdict(q) for q in plan.inputs.spec.queries]),held_out_id_set_sha256=preflight['held_out_id_set_sha256'],
        model='gemini-embedding-2',dimensions=768,provider_requests=counters,remaining_budget=220-counters['attempted'],
        elapsed_preparation_seconds=execution['elapsed_seconds'],live_builds_launched=1,automatic_restart=False,
        read_only_replay_validation='PASS: all 200 vectors, exact expected identities/input hashes, individual vector checksums, SQLite integrity and file checksums verified by the existing replay provider; every lookup also verified finite/nonzero/768 dimensions.',
        canonical_labels_accessed=False,credential_or_query_text_in_metadata=False,historical_snapshot_and_cache_unchanged=True,
        retrieval_executed=False,scoring_executed=False,model_revision='Immutable provider revision not returned/recorded by existing service; requested mutable alias recorded, limitation unchanged.',
        next_phase_readiness='Ready for separately authorized Phase 3.5.3e.3 offline replay. Requires explicit approval of these manifest/SQLite pins; no retrieval or scoring permission inferred.',verified_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat())
    (OUT/'snapshot_readiness.json').write_text(json.dumps(result,indent=2)+'\n')
    (OUT/'CHECKPOINT.txt').write_text(json.dumps(result,indent=2)+'\nSTOP: generation and read-only validation complete. Do not run another live build. No retrieval or scoring has been executed. Preserve the common immutable snapshot and obtain separate Phase 3.5.3e.3 authorization bound to both snapshot hashes. Exact executed commands are in executed-command.txt and live-command.txt.\n')
    (OUT/'FINAL_REPORT.txt').write_text(json.dumps(result,indent=2)+'\nExact commands (credentials omitted):\n'+(OUT/'executed-command.txt').read_text()+(OUT/'live-command.txt').read_text())
    files=sorted(p for p in OUT.iterdir() if p.is_file() and p.name!='SHA256SUMS.txt')
    (OUT/'SHA256SUMS.txt').write_text(''.join(f'{sha(p)}  {p.name}\n' for p in files))
    print(json.dumps(result,indent=2))

if __name__=='__main__':main()
