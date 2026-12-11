"""Read-only validation of the one finalized dedicated embedding job."""
from dataclasses import asdict
import collections,hashlib,json,math,pathlib,statistics,sys
ROOT=pathlib.Path(__file__).resolve().parents[4];PHASE=pathlib.Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'backend/evaluation')]
from concept_embedding_analysis import load_development
from app.services.okf_dedicated import DedicatedSpec,prepare_concept,cache_config
from app.services.okf_dedicated_cache import DedicatedCache
from app.services.okf_references import digest
from run_dedicated_concepts import verify_contract

verify_contract(ROOT,PHASE)
plan=json.loads((PHASE/'request-plan-final-v2.json').read_text());result=json.loads((PHASE/'live-job/result.json').read_text());run=json.loads((PHASE/'approved-run-20261211-v1/run-result.json').read_text())
assert result['status']==run['status']=='COMPLETE' and result['approval_fingerprint']==plan['approval_fingerprint']
cache=DedicatedCache(PHASE/'dedicated-v2.sqlite3',read_only=True)
assert hashlib.sha256(cache.path.read_bytes()).hexdigest()==result['cache_sha256']
catalog,concepts,_,_,_,_=load_development(ROOT);spec=DedicatedSpec(**json.loads((PHASE/'dedicated-spec.json').read_text()))
identities={r['concept_key']:r for r in result['inputs']};inputs=set()
for name,source in catalog.items():
    for concept in concepts[name]:
        prepared=prepare_concept(source,concept,role='admin');record=identities[concept.concept_id];config=cache_config(prepared,spec);vector=cache.get(config)
        assert vector is not None and len(vector)==768 and all(math.isfinite(x) for x in vector) and math.hypot(*vector)>0
        assert prepared.input_hash==record['input_hash'] and prepared.provenance_hash==record['provenance_hash'] and digest(vector)==record['vector_sha256']
        inputs.add(digest(config))
assert len(identities)==len(inputs)==168 and inputs==set(plan['input_keys'])
with cache.backend.connect() as db:
    assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    attempts=db.execute('SELECT input_key,ordinal,state FROM dedicated_attempts').fetchall()
    assert len(attempts)==168 and all(state=='complete' and ordinal==1 for _,ordinal,state in attempts)
    assert {key for key,_,_ in attempts}==inputs
events=[json.loads(line) for line in (PHASE/'approved-run-20261211-v1/http-ledger.jsonl').read_text().splitlines()]
starts=[e for e in events if e['event']=='request_start'];finishes=[e for e in events if e['event']=='request_finish'];quotas=[e for e in events if e['event']=='quota_error']
assert len(starts)==len(finishes)==168 and all(e.get('http_status')==200 for e in finishes) and not quotas
gaps=[b['started']-a['started'] for a,b in zip(starts,starts[1:])];assert min(gaps)>=1
def percentile(values,q):
    values=sorted(values);i=(len(values)-1)*q;lo=math.floor(i);hi=math.ceil(i)
    return values[lo]+(values[hi]-values[lo])*(i-lo)
durations=[e['duration_ms'] for e in finishes]
peak_rpm=max(sum(end['started']-60<e['started']<=end['started'] for e in starts) for end in starts)
peak_units=max(sum(e['pacing_units'] for e in starts if end['started']-60<e['started']<=end['started']) for end in starts)
assert peak_rpm<=60 and peak_units<=30000 and run['elapsed_seconds']<900
record=dict(status='PASS_FINALIZED_DEDICATED_SNAPSHOT',concepts=168,unique_inputs=168,validated_vectors=168,dimensions=768,model=spec.model,model_epoch=spec.revision,provider_revision_known=False,vector_checksums_valid=True,prepared_hashes_and_source_identities_valid=True,sqlite_integrity='ok',cache_sha256=result['cache_sha256'],cache_bytes=cache.path.stat().st_size,generation_result_sha256=hashlib.sha256((PHASE/'live-job/result.json').read_bytes()).hexdigest(),http_attempts=168,successes=168,failures=0,retries=0,remaining_attempt_budget=17,first_request_established_endpoint=True,separate_probe_requests=0,quota_errors=0,minimum_dispatch_gap_seconds=min(gaps),observed_local_peak_RPM=peak_rpm,peak_UTF8_plus32_pacing_units_per_minute=peak_units,pacing_units_are_not_actual_token_counts=True,input_token_usage=None,actual_billing_available=False,expected_cost_free_tier_usd=0,paid_rate_estimate_usd=plan['estimated_incremental_cost_usd'],billing_or_account_changes=False,generation_elapsed_seconds=run['elapsed_seconds'],http_latency_ms=dict(mean=statistics.mean(durations),p50=percentile(durations,.5),p95=percentile(durations,.95),definition='HTTP transport duration excluding preparation, cache writes and pacing waits; linear interpolated percentiles.'))
with (PHASE/'generation-validation.json').open('x',encoding='utf-8',newline='\n') as file:json.dump(record,file,indent=2);file.write('\n')
print(json.dumps(record,indent=2))
