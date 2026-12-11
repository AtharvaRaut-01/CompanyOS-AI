"""One future offline comparison using only a finalized approved dedicated cache.

Default is a readiness check. No client, embedding request or question-manifest
access exists here. Reuses the frozen evaluator and existing pgvector/store.
"""
import argparse, hashlib, json, pathlib, sys, collections, statistics
ROOT=pathlib.Path(__file__).resolve().parents[4]
PHASE=pathlib.Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'backend/evaluation')]
from app.services.okf_concepts import ConceptError
from app.services.okf_dedicated import DedicatedSpec
from app.services.okf_dedicated_cache import DedicatedCache
from concept_embedding_analysis import cap_edge_budget,quality_at,cosine,distribution

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--execute',action='store_true');args=parser.parse_args()
    result=PHASE/'live-job/result.json'
    if not result.exists():
        if args.execute:raise ConceptError('complete_approved_dedicated_snapshot_required')
        print(json.dumps(dict(status='PENDING_DEDICATED_EMBEDDINGS',provider_calls=0,ready=False)))
        return
    generation=json.loads(result.read_text());plan=json.loads((PHASE/'request-plan-final-v2.json').read_text())
    assert generation['status']=='COMPLETE' and generation['approval_fingerprint']==plan['approval_fingerprint']
    assert hashlib.sha256((PHASE/'dedicated-v2.sqlite3').read_bytes()).hexdigest()==generation['cache_sha256']
    assert generation['concepts']==168 and generation['unique_inputs']==168
    if not args.execute:
        print(json.dumps(dict(status='READY_OFFLINE_COMPARISON',ready=True,provider_calls=0)));return
    original=ROOT/'backend/evaluation/results/phase43c-semantic-candidates-20261209-v1/evaluate_semantic.py'
    pins=json.loads((PHASE/'protected-before.json').read_text());assert hashlib.sha256(original.read_bytes()).hexdigest()==pins[original.relative_to(ROOT).as_posix()]
    source=original.read_text(encoding='utf-8')
    replacement="OUT=ROOT/'backend/evaluation/results/phase43c1-dedicated-embeddings-20261211-v1/dedicated-evaluation'"
    marker="OUT=pathlib.Path(__file__).resolve().parent/'semantic-evaluation'";assert source.count(marker)==1;source=source.replace(marker,replacement)
    for name in ('dedicated-request-plan.json','dedicated-prepared-inputs.json'):source=source.replace("'"+name+"'","'legacy-"+name+"'")
    marker="info=json.loads(subprocess.run(['docker','inspect'";assert source.count(marker)==1
    prefix='''
from app.services.okf_dedicated import DedicatedSpec,prepare_concept,cache_config,make_dedicated_embedding,dedicated_vector
from app.services.okf_dedicated_cache import DedicatedCache
phase=ROOT/'backend/evaluation/results/phase43c1-dedicated-embeddings-20261211-v1'
dedicated_cache=DedicatedCache(phase/'dedicated-v2.sqlite3',read_only=True)
spec=DedicatedSpec(**json.loads((phase/'dedicated-spec.json').read_text()))
for source_snapshot in sources.values():
    for concept in construct_graph(source_snapshot,role='admin').concepts:
        prepared_concept=prepare_concept(source_snapshot,concept,role='admin')
        dedicated_value=dedicated_cache.get(cache_config(prepared_concept,spec))
        if dedicated_value is None:raise RuntimeError('missing_dedicated_cache_entry')
        receipts[concept.concept_id]=make_dedicated_embedding(prepared_concept,dedicated_value,spec)
'''
    source=source.replace(marker,prefix+'\n'+marker)
    source=source.replace("for method in ('single','mean','coverage'):","for method in ('dedicated',):")
    source=source.replace("pool_concept(source,c,receipts,spec=spec,method=method)","dedicated_vector(source,c,receipts,spec=spec)")
    source=source.replace("variants[5]['run_id']","variants[0]['run_id']")
    source=source.replace("primary_vectors['single']==primary_vectors['mean']==primary_vectors['coverage']","None")
    source=source.replace("sha(cache_root/'manifest.json')==spec.revision","sha(cache_root/'manifest.json')==spec.source_config['revision']")
    source=source.replace('Pending explicit authorization; not run; chunk vectors are not dedicated concept vectors.','Complete dedicated cache used; zero new requests in this offline evaluator; generation accounting separate.')
    canonical=(ROOT/'backend/evaluation/datasets/enterprise_v1/evaluation_manifest.json').resolve()
    def guard(event,args):
        if event=='open' and isinstance(args[0],(str,bytes)):
            path=pathlib.Path(args[0].decode() if isinstance(args[0],bytes) else args[0])
            if path.resolve()==canonical:raise RuntimeError('canonical_question_records_forbidden_in_experiment')
    sys.addaudithook(guard)
    namespace=dict(__file__=str(original),__name__='__main__');exec(compile(source,str(original),'exec'),namespace)
    pooled=json.loads((PHASE/'pooled-replay/variants.json').read_text());dedicated=json.loads((PHASE/'dedicated-evaluation/variants.json').read_text())
    assert len(pooled)==15 and len(dedicated)==5
    gold=json.loads((ROOT/'backend/tests/fixtures/okf_semantic_v1.json').read_text());truth={name:set() for name in gold['documents']}
    for a,b in gold['positive_undirected_pairs']:truth[a].add(b);truth[b].add(a)
    def pair_count(lists):return len({tuple(sorted((a,b))) for a,values in lists.items() for b,_ in values})
    comparisons=[]
    for a in pooled:
        b=next(x for x in dedicated if x['config']==a['config'])
        budget=min(pair_count(a['neighbours']),pair_count(b['neighbours']))
        modes={'matched_K':(a['neighbours'],b['neighbours']),'matched_canonical_pair_budget':(cap_edge_budget(a['neighbours'],budget),cap_edge_budget(b['neighbours'],budget))}
        for mode,(left,right) in modes.items():
            for k in (1,3,5):
                old=quality_at(left,truth,k);new=quality_at(right,truth,k);deltas={}
                for metric in ('precision_at_k','recall_at_k','mrr','precision_returned','micro_recall','micro_f1'):
                    x,y=old[metric],new[metric];deltas[metric]=dict(absolute=None if x is None or y is None else y-x,relative=None if x in (None,0) or y is None else (y-x)/x)
                comparisons.append(dict(pool_method=a['method'],configuration=a['config'],mode=mode,pair_budget=budget if mode!='matched_K' else None,k=k,pooled=old,dedicated=new,differences=deltas))
    vectors=[p.vector for p in namespace['pooled']];frequencies=collections.Counter(vectors);exact_pairs=near_pairs=0
    for i,a in enumerate(vectors):
        for b in vectors[i+1:]:
            if a==b:exact_pairs+=1
            elif cosine(a,b)>=1-1e-6:near_pairs+=1
    scores=namespace['score_records'];positive=[p['score'] for p in scores if p['relevant']];negative=[p['score'] for p in scores if not p['relevant']]
    bins=lambda items:collections.Counter(min(199,max(0,int((x+1)*100))) for x in items)
    pb,nb=bins(positive),bins(negative)
    diagnostics=dict(full_concepts=len(vectors),exact_unique_vectors=len(frequencies),redundant_exact_vectors=sum(c-1 for c in frequencies.values()),exact_duplicate_pairs=exact_pairs,additional_nonexact_near_pairs=near_pairs,cosine_tolerance=1e-6,primary_positive=distribution(positive),primary_negative=distribution(negative),histogram_overlap=sum(min(pb[i]/len(positive),nb[i]/len(negative)) for i in range(200)),positive_negative_pair_order_separation=statistics.mean(1 if p>n else .5 if p==n else 0 for p in positive for n in negative),cache_bytes=(PHASE/'dedicated-v2.sqlite3').stat().st_size)
    value=dict(status='PASS_COMPARISON',pooled_variants=15,dedicated_search_variants=5,explanation='Pooling choices do not apply to dedicated vectors; each of three pooled methods is compared against the same five dedicated search settings.',gold_sha256=hashlib.sha256((ROOT/'backend/tests/fixtures/okf_semantic_v1.json').read_bytes()).hexdigest(),generation_receipt_sha256=hashlib.sha256(result.read_bytes()).hexdigest(),evaluator_transformation_sha256=hashlib.sha256(source.encode()).hexdigest(),provider_calls_in_comparison=0,generation_accounting=generation['accounting'],dedicated_vector_diagnostics=diagnostics,comparisons=comparisons)
    with (PHASE/'controlled-comparison.json').open('x',encoding='utf-8',newline='\n') as file:json.dump(value,file,indent=2);file.write('\n')
    print('PASS: dedicated five search settings compared with15 pooled settings under matched K and canonical-pair budgets.')

if __name__=='__main__':
    try:main()
    except ConceptError as error:print(json.dumps(dict(status='STOPPED',code=str(error))));raise SystemExit(1)
