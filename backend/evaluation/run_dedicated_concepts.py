"""Explicit approval gate for one synthetic development concept embedding job.

Default mode verifies offline inputs only. Never retrieves, scores, opens the
question manifest, migrates a database, or changes a frozen cache.
"""
import argparse
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/'backend'),str(ROOT/'backend/evaluation')]
from app.services.okf_concepts import ConceptError
from app.services.okf_dedicated import DedicatedSpec, prepare_concept, cache_config
from app.services.okf_dedicated_cache import DedicatedCache, generate_missing, GeminiDedicatedTransport
from app.services.okf_references import digest
from concept_embedding_analysis import load_development


def verify_contract(root, phase):
    contract=json.loads((phase/'execution-contract-final.json').read_text())
    for path,wanted in contract['file_sha256'].items():
        target=(root/path).resolve()
        if not target.is_relative_to(root.resolve()) or hashlib.sha256(target.read_bytes()).hexdigest()!=wanted:
            raise ConceptError('dedicated_execution_contract_changed')
    return contract


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-only',action='store_true')
    parser.add_argument('--generate',action='store_true')
    parser.add_argument('--resume',action='store_true')
    parser.add_argument('--approve-plan')
    args=parser.parse_args(argv)
    phase=ROOT/'backend/evaluation/results/phase43c1-dedicated-embeddings-20261211-v1'
    contract=verify_contract(ROOT,phase)
    plan=json.loads((phase/'request-plan-final-v2.json').read_text())
    if digest({k:v for k,v in plan.items() if k!='approval_fingerprint'})!=plan['approval_fingerprint']:
        raise ConceptError('dedicated_plan_integrity_failure')
    if args.generate and (args.verify_only or args.approve_plan!=plan['approval_fingerprint']):
        raise ConceptError('fresh_embeddings_require_explicit_plan_approval')
    if args.resume and not args.generate:
        raise ConceptError('resume_requires_authorized_generation')
    catalog,concepts,primary,receipts,source_spec,gold=load_development(ROOT)
    spec=DedicatedSpec(**json.loads((phase/'dedicated-spec.json').read_text()))
    prepared=[prepare_concept(catalog[name],c,role='admin') for name in catalog for c in concepts[name]]
    if sorted({digest(cache_config(p,spec)) for p in prepared})!=plan['input_keys'] or len(prepared)!=plan['total_concepts']:
        raise ConceptError('dedicated_prepared_inputs_changed')
    cache=DedicatedCache(phase/'dedicated-v2.sqlite3',read_only=not args.generate)
    if not args.generate:
        print(json.dumps(dict(status='PASS_OFFLINE_ONLY',concepts=len(prepared),unique_inputs=len(plan['input_keys']),cache_hits=sum(cache.get(cache_config(p,spec)) is not None for p in prepared),provider_calls=0,approval='PENDING')))
        return 0
    # No client construction or credential inspection occurs before approval and
    # immutable contract checks above. Environment secrets are never printed.
    from dotenv import dotenv_values
    credential=os.environ.get('GEMINI_API_KEY') or dotenv_values(ROOT/'backend/.env').get('GEMINI_API_KEY')
    if not credential:
        raise ConceptError('dedicated_provider_credential_missing')
    os.environ['DATABASE_URL']=''
    job=phase/'live-job'
    if args.resume:
        if not job.is_dir() or (job/'result.json').exists():
            raise ConceptError('no_incomplete_dedicated_job_to_resume')
    else:
        job.mkdir(exist_ok=False)
    transport=GeminiDedicatedTransport(api_key=credential)
    try:
        accounting=generate_missing(prepared,spec,cache,plan,authorization=args.approve_plan,transport=transport)
        if any(cache.get(cache_config(p,spec)) is None for p in prepared):
            raise ConceptError('incomplete_dedicated_snapshot')
        with cache.backend.connect() as db:
            if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
                raise ConceptError('dedicated_cache_integrity_failure')
        result=dict(status='COMPLETE',concepts=len(prepared),unique_inputs=len(plan['input_keys']),distinct_provider_vectors=len({digest(cache.get(cache_config(p,spec))) for p in prepared}),spec=asdict(spec),approval_fingerprint=plan['approval_fingerprint'],contract_sha256=hashlib.sha256((phase/'execution-contract-final.json').read_bytes()).hexdigest(),cache_sha256=hashlib.sha256(cache.path.read_bytes()).hexdigest(),accounting=accounting,actual_provider_cost_usd=None,alias_revision_known=False,inputs=[dict(concept_key=p.concept_key,input_hash=p.input_hash,provenance_hash=p.provenance_hash,vector_sha256=digest(cache.get(cache_config(p,spec)))) for p in prepared])
        with (job/'result.json').open('x',encoding='utf-8',newline='\n') as file:json.dump(result,file,indent=2);file.write('\n')
        print(json.dumps(dict(status='COMPLETE',concepts=len(prepared),accounting=accounting)))
        return 0
    finally:
        transport.client.close()


if __name__=='__main__':
    try:
        raise SystemExit(main())
    except ConceptError as error:
        print(json.dumps(dict(status='STOPPED',code=str(error))))
        raise SystemExit(1)
    except Exception as error:
        print(json.dumps(dict(status='STOPPED',code=type(error).__name__,detail='Content/credentials suppressed; preserve incomplete artifacts and inspect the local journal before resuming.')))
        raise SystemExit(1)
