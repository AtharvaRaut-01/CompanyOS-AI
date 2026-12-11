"""Replay the frozen Phase 4.3C evaluator into new outputs; no provider calls."""
import hashlib, json, pathlib, sys
ROOT=pathlib.Path(__file__).resolve().parents[4]
PHASE=pathlib.Path(__file__).resolve().parent
original=ROOT/'backend/evaluation/results/phase43c-semantic-candidates-20261209-v1/evaluate_semantic.py'
source=original.read_text(encoding='utf-8')
pins=json.loads((PHASE/'protected-before.json').read_text())
assert hashlib.sha256(original.read_bytes()).hexdigest()==pins[original.relative_to(ROOT).as_posix()]
old="OUT=pathlib.Path(__file__).resolve().parent/'semantic-evaluation'"
new="OUT=ROOT/'backend/evaluation/results/phase43c1-dedicated-embeddings-20261211-v1/pooled-replay'"
assert source.count(old)==1
source=source.replace(old,new)
for name in ('dedicated-request-plan.json','dedicated-prepared-inputs.json'):
    source=source.replace("'"+name+"'","'legacy-"+name+"'")
canonical=(ROOT/'backend/evaluation/datasets/enterprise_v1/evaluation_manifest.json').resolve()
def guard(event,args):
    if event=='open' and isinstance(args[0],(str,bytes)):
        value=pathlib.Path(args[0].decode() if isinstance(args[0],bytes) else args[0])
        if value.resolve()==canonical:raise RuntimeError('canonical_question_records_forbidden_in_experiment')
sys.addaudithook(guard)
exec(compile(source,str(original),'exec'),dict(__file__=str(original),__name__='__main__'))
old_results=original.parent/'semantic-evaluation'
new_results=PHASE/'pooled-replay'
old_variants=json.loads((old_results/'variants.json').read_text())
new_variants=json.loads((new_results/'variants.json').read_text())
assert len(old_variants)==len(new_variants)==15
for old_variant,new_variant in zip(old_variants,new_variants):
    for key in ('method','config','run_id','quality','topology','vector_coverage','full_admin_pairs'):
        assert old_variant[key]==new_variant[key], 'pooled_reproduction_mismatch:'+key
    assert old_variant['neighbours'].keys()==new_variant['neighbours'].keys()
    for anchor,values in old_variant['neighbours'].items():
        current=new_variant['neighbours'][anchor]
        assert [x[0] for x in values]==[x[0] for x in current]
        assert all(abs(a[1]-b[1])<1e-6 for a,b in zip(values,current))
sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'backend/evaluation')]
from concept_embedding_analysis import quality_at,distribution
gold=json.loads((ROOT/'backend/tests/fixtures/okf_semantic_v1.json').read_text())
truth={name:set() for name in gold['documents']}
for a,b in gold['positive_undirected_pairs']:truth[a].add(b);truth[b].add(a)
expanded=[dict(method=v['method'],config=v['config'],metrics={str(k):quality_at(v['neighbours'],truth,k) for k in (1,3,5)},dedicated=None) for v in new_variants]
for name,value in [('candidate-quality-expanded.json',expanded),('reproduction-verification.json',dict(status='PASS',configurations=15,exact_run_id_quality_and_topology_match=True,rank_order_match=True,similarity_tolerance=1e-6,original_evaluator_sha256=hashlib.sha256(original.read_bytes()).hexdigest(),transformed_evaluator_sha256=hashlib.sha256(source.encode()).hexdigest(),changes='Only output directory and legacy proposal filenames; production/pooling/ranking functions unchanged.',legacy_plans='Historical optional formatter reproduction only. Never use legacy-* files as the current API approval plan.',provider_calls=0,heldout_record_reads=0))]:
    with (PHASE/name).open('x',encoding='utf-8',newline='\n') as file:json.dump(value,file,indent=2);file.write('\n')
print('PASS: all15 pgvector pooled configurations match frozen results; zero provider calls.')
