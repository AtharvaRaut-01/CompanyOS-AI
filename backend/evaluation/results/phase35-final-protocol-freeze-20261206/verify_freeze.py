"""Read-only protocol/integrity verification and bundle sealing; no services run."""
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[3]
NAME = 'FINAL_EVALUATION_PROTOCOL_v1.0.0.json'

def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def load(path):
    return json.loads(path.read_text(encoding='utf-8'))

def main():
    p = load(OUT/NAME); receipt = load(OUT/'protocol_freeze_receipt.json')
    protocol_path = ROOT/receipt['protocol_path']
    assert p['protocol_version']=='1.0.0' and p['decision_status']=='FROZEN' and p['checkpoint_validation']=='PASS'
    assert protocol_path.read_bytes() == (OUT/NAME).read_bytes()
    assert sha(protocol_path) == receipt['protocol_sha256'] == (OUT/'PROTOCOL.sha256').read_text().split()[0]
    assert p['execution_readiness']=='BLOCKED_ON_LISTED_OPERATIONAL_PREREQUISITES'
    shared = p['shared_configuration']
    assert shared['top_k']==5 and shared['dimensions']==768 and shared['mode']=='retrieval_only'
    assert shared['embedding_model']=='gemini-embedding-2' and shared['task_type'] is None
    assert shared['corpus_documents']==30 and shared['corpus_chunks']==60
    assert shared['repetitions']==1 and shared['held_out_attempts_per_strategy']==140
    assert shared['total_planned_retrieval_attempts']==420 and not shared['rewriting'] and not shared['reranking'] and not shared['approximate_vector_index']
    strategies = {s['strategy_id']: s for s in p['strategies']}
    assert set(strategies)=={'exact_pgvector_cosine','hybrid_vector_lexical_rrf','hybrid_vector_lexical_or_rrf_v1'}
    assert strategies['exact_pgvector_cosine']['role']=='primary_control'
    assert strategies['hybrid_vector_lexical_or_rrf_v1']['role']=='primary_experimental_candidate'
    for sid in ('hybrid_vector_lexical_rrf','hybrid_vector_lexical_or_rrf_v1'):
        s=strategies[sid]
        assert s['vector_depth']==s['lexical_depth']==s['effective_vector_depth']==s['effective_lexical_depth']==20
        assert s['rrf_k']==60 and s['weights']=={'vector':1,'lexical':1} and s['final_top_k']==5
    assert strategies['hybrid_vector_lexical_or_rrf_v1']['lexical_query_mode']=='english_plain_or_v1'
    assert strategies['hybrid_vector_lexical_rrf']['lexical_query_mode']=='english_plainto_tsquery_and'
    assert p['analysis']['metric_definitions']['relevant_threshold']==2
    assert 'Intersection' in p['analysis']['primary_denominator'] and 'unanswerable' in p['analysis']['primary_denominator']
    assert all(v==0 for v in p['security_gates']['required_events'].values())
    assert len(p['security_gates']['required_events'])==6
    budget = p['proposed_api_preparation']
    assert budget['status']=='NOT_AUTHORIZED_OR_EXECUTED'
    assert budget['planned_document_inputs']==60 and budget['planned_held_out_query_inputs']==140
    assert budget['planned_successful_embeddings']==60+140==200
    assert budget['maximum_outbound_attempts']==budget['planned_successful_embeddings']+budget['shared_retry_allowance']==220
    assert budget['maximum_attempts_per_input']==budget['maximum_retries_per_input']+1==4
    assert 132 < budget['planned_held_out_query_inputs'] < budget['planned_successful_embeddings']
    assert budget['parallel_requests']==1 and budget['sdk_transport_attempts']==1
    assert budget['request_timeout_ms']==30000 and budget['minimum_dispatch_interval_seconds']==1.0 and budget['provider_dispatch_deadline_seconds']==900
    assert all(budget[k]==0 for k in ('auxiliary_api_requests','token_count_api_requests','smoke_or_probe_requests','generation_requests'))
    assert p['implementation_review']['changed_runtime_files_in_this_checkpoint']==[]
    checksums = load(OUT/'implementation_checksums.json')
    assert checksums==p['implementation_review']['current_code_groups_sha256']
    fingerprint_count=0
    for group in checksums.values():
        for path,digest in group.items():
            assert sha(ROOT/path)==digest,path
            fingerprint_count+=1
    for name,digest in load(OUT/'preserved_inputs.json').items():
        assert sha(ROOT/name)==digest,name
    # Never json.load the canonical manifest here: opaque byte hash only.
    assert sha(ROOT/p['dataset']['canonical_manifest_path'])==p['dataset']['canonical_manifest_sha256']
    meta=load(OUT/'split_metadata_receipt.json')
    assert meta['held_out_count']==140 and meta['development_count']==60 and meta['split_ids_disjoint']
    assert meta['question_records_deserialized']==0 and not meta['held_out_text_or_labels_emitted']
    assert meta['held_out_id_set_sha256']==p['dataset']['held_out_id_set_sha256']
    assert 'questions' in meta['skipped_top_level_fields'] and 'questions' not in meta['decoded_top_level_fields']
    assert meta['manifest_sha256']==p['dataset']['canonical_manifest_sha256']
    assert p['snapshot_policy']['expected_document_embeddings']==60 and p['snapshot_policy']['expected_query_embeddings']==140
    assert p['snapshot_policy']['expected_logical_entries']==200
    policy=p['frozen_annotation_policy']
    assert sha(ROOT/policy['model_annotation_file'])==policy['model_annotation_sha256']
    assert sha(ROOT/policy['optional_human_queue_path'])==policy['optional_human_queue_sha256']
    queue=[json.loads(line) for line in (ROOT/policy['optional_human_queue_path']).read_text(encoding='utf-8').splitlines()]
    assert len(queue)==len({q['pair_review_id'] for q in queue})==208
    assert all(q['human_grade'] is None and q['human_reviewer'] is None and q['review_status']=='pending_human_adjudication' for q in queue)
    for key,artifact in p['baseline_artifacts'].items():
        assert sha(ROOT/artifact['run_path'])==artifact['run_sha256']
        assert sha(ROOT/artifact['evaluation_path'])==artifact['evaluation_sha256']
        run=load(ROOT/artifact['run_path'])
        assert run['dataset_fingerprint']==p['dataset']['fingerprint']
        assert run['configuration_fingerprint']==artifact['configuration_fingerprint']
        if key!='vector':
            cfg=run['configuration']['strategy_configuration']
            frozen=strategies[run['configuration']['strategy']]
            assert all(cfg[k]==frozen[k] for k in ('vector_depth','lexical_depth','rrf_k','weights','lexical_query_mode'))
    assert all(version(name)==value for name,value in p['environment']['package_versions'].items())
    report = dict(status='PASS', protocol_sha256=receipt['protocol_sha256'], exact_protocol_copies=True,
        canonical_judgment_policy='retained', model_judgments_accepted=0, queue_items_preserved=208,
        held_out_metadata_count=140, held_out_question_records_deserialized=0, held_out_labels_inspected=False,
        historical_document_input_hashes_verified=receipt['existing_document_format_checks'],
        implementation_files_verified=fingerprint_count, preserved_input_files_verified=len(load(OUT/'preserved_inputs.json')),
        frozen_primary_strategies=['exact_pgvector_cosine','hybrid_vector_lexical_or_rrf_v1'], historical_strategy='hybrid_vector_lexical_rrf',
        current_api_authorization=0, actual_api_requests=0, actual_retrieval_attempts=0,
        proposed_successful_embeddings=200, proposed_maximum_api_attempts=220, operational_readiness=False,
        runtime_implementation_changes=[], canonical_writes=False, dependencies_installed=False, commits_or_pushes=False,
        verification_scope='Protocol consistency, metadata receipt, implementation and input integrity only; no dataset loader, snapshot planner/provider, retrieval or held-out scorer executed.',
        verified_at_utc=datetime.now(timezone.utc).isoformat())
    (OUT/'verification.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    paths=sorted(f for f in OUT.iterdir() if f.is_file() and f.name!='FREEZE_SHA256SUMS.txt')
    (OUT/'FREEZE_SHA256SUMS.txt').write_text(''.join(f'{sha(path)}  {path.name}\n' for path in paths),encoding='utf-8')
    print(json.dumps(report,indent=2))

if __name__=='__main__':
    main()
