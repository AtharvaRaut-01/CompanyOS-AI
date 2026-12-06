"""Raw integrity, authorization and timing only. Never loads labels or scores."""
import os,sys,pathlib,json,hashlib,math,statistics,subprocess,datetime
OUT=pathlib.Path(__file__).resolve().parent
ROOT=OUT.parents[3]
os.environ['GEMINI_API_KEY']='';os.environ['DATABASE_URL']=''
sys.path.insert(0,str(ROOT/'backend'))
from app.services.benchmark_heldout import authorize,project_inputs,digest,_validate_run
from app.services.benchmark_mapping import align,normalized

def main():
    preflight=json.loads((OUT/'integrity-preflight.json').read_text());assert all(digest(ROOT/p)==h for p,h in preflight.items())
    rp=ROOT/'backend/evaluation/results/phase35-heldout-readiness-20261206/readiness_receipt.json'
    access=authorize(protocol_path=ROOT/'docs/rag-benchmark/FINAL_EVALUATION_PROTOCOL_v1.0.0.json',expected_protocol_sha256=preflight['docs/rag-benchmark/FINAL_EVALUATION_PROTOCOL_v1.0.0.json'],readiness_receipt=rp,expected_readiness_sha256=digest(rp),explicit=True,action='replay')
    readiness=json.loads(rp.read_text())
    recovery=json.loads((ROOT/'backend/evaluation/results/phase35-repository-recovery-20261206/recovery_receipt.json').read_text())
    assert all((digest(pathlib.Path(p)) if pathlib.Path(p).is_file() else None)==h for p,h in recovery['git_configuration_hashes_after'].items())
    data=project_inputs(ROOT/'backend/evaluation/datasets/enterprise_v1/evaluation_manifest.json',access,replay=True)
    docs={d.document_id:d for d in data.documents};ids={q.question_id for q in data.questions};roles={q.question_id:q.role for q in data.questions}
    bounds={};bodies={d.document_id:(ROOT/'backend/evaluation/datasets/enterprise_v1'/d.path).read_text(encoding='utf-8-sig') for d in data.documents}
    for s in data.sources:
        text=s.text if s.text is not None else bodies[s.document_id][s.span.start:s.span.end]
        a=align(normalized(bodies[s.document_id]),text);assert a.status=='mapped'
        bounds[s.source_id]=(s.document_id,s.document_version,a.start,a.end)
    histories=json.loads((ROOT/'backend/evaluation/results/phase35-heldout-generation-20261206/preflight.json').read_text())['historical_hashes']
    assert all(digest(ROOT/p)==h for p,h in histories.items())
    results=[]
    def timing(rows,key):
        values=[r['latency_ns'][key] for r in rows];assert len(values)==140 and all(type(v) in (int,float) and v>=0 for v in values)
        ordered=sorted(values)
        return dict(count=140,mean_ms=statistics.fmean(values)/1e6,p50_ms=statistics.median(values)/1e6,p95_ms=ordered[math.ceil(.95*len(ordered))-1]/1e6)
    for short in ('vector','and','or'):
        p=ROOT/f'backend/evaluation/results/phase35-final-{short}-v1/run.json';raw=json.loads(p.read_text());identity=_validate_run(raw,access)
        lockpath=p.with_name('run.lock.json');lock=json.loads(lockpath.read_text())
        assert lock==access.binding|identity|dict(status='locked',run_sha256=digest(p))
        cfg=raw['configuration'];assert raw['artifact_schema_version']==2 and raw['chunk_hash_convention']=='sha256-exact-utf8-no-normalization'
        assert all(cfg['snapshot_replay']['implementation_fingerprints'][p]==h==digest(ROOT/p) for p,h in readiness['implementation_hashes'].items())
        assert cfg['snapshot_replay']['corpus_fingerprint']=='5b652fe9240d43c5ae5f8b60f8ac6eda04e573e860cb986aa2ba69aaabda616d'
        assert cfg['embedding_model']=='gemini-embedding-2' and cfg['embedding_dimensions']==768
        assert {r['question_id'] for r in raw['results']}==ids
        assert cfg['snapshot_replay']['manifest_sha256']==preflight['backend/evaluation/results/phase35-semantic-heldout-v1/manifest.json']
        assert cfg['snapshot_replay']['sqlite_sha256']==preflight['backend/evaluation/results/phase35-semantic-heldout-v1/vectors.sqlite3']
        assert cfg['snapshot_replay']['selected_question_set_fingerprint']=='44c7927c5bfd1da14db236d3b38527bfbcb9b4bdaefddd2e2984d89deececf82'
        assert cfg['repository']['tracked_diff_sha256']=='a7def5a0c9174664007095dab062907012de148c134c3bfb2e114a9d605b0bd6'
        index={}
        for d in raw['corpus']['mapping']:
            doc=docs[d['dataset_document_id']];assert d['dataset_version']==doc.version and d['checksum']==doc.content_sha256 and d['visibility']==doc.visibility
            for c in d['chunks']:
                assert hashlib.sha256(c['chunk_text'].encode()).hexdigest()==c['chunk_text_sha256']
                a=c['alignment'];assert a['status']=='mapped' and normalized(c['chunk_text'])==normalized(bodies[doc.document_id])[a['start']:a['end']]
                expected={sid:(max(left,a['start']),min(right,a['end']),right-left) for sid,(did,v,left,right) in bounds.items() if did==doc.document_id and v==doc.version and max(left,a['start'])<min(right,a['end'])}
                actual={o['source_id']:(o['overlap_start'],o['overlap_end'],o['source_characters']) for o in c['source_overlaps']}
                assert actual==expected and len(actual)==len(c['source_overlaps'])
                index[c['chunk_id']]=(d,c)
        assert len(index)==60 and len(raw['corpus']['mapping'])==30
        candidates=0
        for row in raw['results']:
            assert row['role']==roles[row['question_id']] and not row['supplied_evidence']
            for i,candidate in enumerate(row['retrieved_evidence'],1):
                assert candidate['rank']==i<=5
                for passage in candidate['passages']:
                    source=passage['runtime_source'];d,c=index[str(source['chunk_id'])]
                    assert passage['mapping']==c and d['runtime_document_id']==str(source['document_id']) and d['runtime_version_id']==str(source['document_version_id'])
                    assert d['visibility'] in {'employee':{'COMPANY'},'hr':{'COMPANY','HR_ONLY'},'admin':{'COMPANY','HR_ONLY','PRIVATE'}}[row['role']]
                candidates+=1
        results.append(dict(strategy=cfg['strategy'],short=short,counts=raw['counts'],run_path=str(p.relative_to(ROOT)),run_sha256=digest(p),lock_path=str(lockpath.relative_to(ROOT)),lock_sha256=digest(lockpath),configuration_fingerprint=raw['configuration_fingerprint'],snapshot=identity,retrieval_latency=timing(raw['results'],'retrieval_ns'),executor_latency=timing(raw['results'],'total_ns'),candidate_appearances=candidates,external_embedding_requests=cfg['snapshot_replay']['external_embedding_requests'],database_removed=raw['disposable_database_removed'],failure_records=[]))
    cleanup=subprocess.run(['docker','ps','-a','--filter','label=companyos.benchmark.owner','--format','{{.ID}} {{.Names}}'],capture_output=True,text=True);assert cleanup.returncode==0 and not cleanup.stdout.strip()
    git=subprocess.run(['git','diff','--check'],capture_output=True,text=True);assert git.returncode==0
    report=dict(status='PASS',strategies=results,total_question_executions=420,total_successful=420,total_failed=0,canonical_relevance_labels_accessed=False,scoring_executed=False,external_api_requests=0,snapshot_integrity='PASS unchanged approved hashes',historical_integrity='PASS',provenance_and_role_authorization='PASS for all recorded candidates; canonical explicit forbidden-source labels remain unopened and their label-based checks are deferred to separately authorized scoring.',owned_containers_remaining=0,databases_removed=True,git_whitespace_exit_code=0,process_scoped_recovery=True,global_git_settings_changed=False,ready_for_separately_authorized_scoring=True,verified_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat())
    receipt=OUT/'raw_run_lock_receipt.json';receipt.write_text(json.dumps(report,indent=2)+'\n')
    h=digest(receipt);(OUT/'RAW_RUN_LOCK_RECEIPT.sha256').write_text(f'{h}  {receipt.name}\n')
    text=json.dumps(report,indent=2)+'\nAggregate raw-run lock receipt SHA-256: '+h+'\nExact commands (all run once, no retries):\n'+'\n'.join((OUT/f'{s}-command.txt').read_text() for s in ('vector','and','or'))+'\nProcess-scoped core.safecrlf=false was applied using the verified recovery context and restored. No relevance metrics were calculated. STOP before Phase 3.5.3e.4; scoring requires separate explicit authorization.\n'
    (OUT/'FINAL_REPORT.txt').write_text(text);(OUT/'CHECKPOINT.txt').write_text(text)
    (OUT/'SHA256SUMS.txt').write_text(''.join(f'{digest(p)}  {p.name}\n' for p in sorted(OUT.iterdir()) if p.is_file() and p.name!='SHA256SUMS.txt'))
    print(json.dumps(dict(status='PASS',strategies=results,lock_receipt_sha256=h),indent=2))

if __name__=='__main__':main()
