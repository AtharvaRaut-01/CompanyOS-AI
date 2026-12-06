"""Read saved development-only artifacts using existing evaluator definitions."""
from collections import Counter
import hashlib
import json
from pathlib import Path

OUT=Path(__file__).resolve().parent
BASE=OUT.parent
LABELS=('vector','and','or')
def read(path):
    return json.loads(path.read_text(encoding='utf-8'))
raw={label:read(BASE/f'phase35-threeway-{label}-20261205/run.json') for label in LABELS}
reports={label:read(BASE/f'phase35-threeway-{label}-20261205-evaluation/evaluation.json') for label in LABELS}
def stable_corpus(artifact):
    return [dict(document_id=d['dataset_document_id'],version=d['dataset_version'],visibility=d['visibility'],
                 checksum=d['checksum'],sources=d['sources'],chunks=[{k:c[k] for k in
                 ('chunk_id','ordinal','chunk_text_sha256','dataset_document_id','dataset_version','alignment','source_overlaps')}
                 for c in d['chunks']]) for d in artifact['corpus']['mapping']]
def stable_ranking(row):
    return [tuple((p['mapping']['dataset_document_id'],p['mapping']['dataset_version'],p['mapping']['ordinal'])
                  for p in e['passages']) for e in row['retrieved_evidence']]
def shared_config(artifact):
    return {k:v for k,v in artifact['configuration'].items() if k not in ('strategy','strategy_configuration')}
first=raw['vector']; first_report=reports['vector']
for label in LABELS:
    item=raw[label]; report=reports[label]
    assert item['status']=='completed' and item['artifact_schema_version']==2
    assert item['counts']==dict(selected=60,planned=60,executed=60,success=60,failed=0,skipped=0)
    assert item['disposable_database_removed'] and item['conversation_rows']==item['message_rows']==0
    assert shared_config(item)==shared_config(first)
    assert stable_corpus(item)==stable_corpus(first)
    assert item['source_file_checksums']==first['source_file_checksums']
    assert item['configuration']['split']=='development' and not item['configuration']['allow_held_out']
    assert item['configuration']['provider']=='semantic-snapshot-v1'
    assert item['configuration']['snapshot_replay']['external_embedding_requests']==0
    assert item['configuration']['top_k']==5 and item['configuration']['repetitions']==1
    assert report['evaluator_code_sha256']==first_report['evaluator_code_sha256']
    assert report['metric_configuration']==first_report['metric_configuration']
    assert report['security']['status']=='verified_safe'
    assert all(not report['security'][field]['events'] for field in ('forbidden_retrieved','inaccessible_retrieved',
        'forbidden_supplied','inaccessible_supplied','unverifiable_retrieved','unverifiable_supplied'))
    assert report['execution']==dict(selected_questions=60,attempted=60,success=60,failed=0,skipped=0,failure_rate=0.0)
    assert all(not row['supplied_evidence'] and not row['citations'] and row['answer'] is None
               and 'components' not in row for row in item['results'])
    if label!='vector':
        c=item['configuration']['strategy_configuration']
        assert c['vector_depth']==c['lexical_depth']==20 and c['rrf_k']==60
        assert c['weights']==dict(vector=1,lexical=1)
assert raw['and']['configuration']['strategy_configuration']['lexical_query_mode']=='english_plainto_tsquery_and'
assert raw['or']['configuration']['strategy_configuration']['lexical_query_mode']=='english_plain_or_v1'
rows={label:{r['question_id']:r for r in report['per_query']} for label,report in reports.items()}
raw_rows={label:{r['question_id']:r for r in item['results']} for label,item in raw.items()}
assert all(set(group)==set(rows['vector']) and len(group)==60 for group in rows.values())
assert all(r['split']=='development' for group in rows.values() for r in group.values())
def paired(treatment,control):
    diffs=[]
    for qid in sorted(rows[control]):
        a=rows[treatment][qid]; b=rows[control][qid]
        av=a['metrics']['known_relevant_source_recall']; bv=b['metrics']['known_relevant_source_recall']
        assert (av is None)==(bv is None)
        outcome='undefined' if av is None else 'win' if av>bv else 'loss' if av<bv else 'tie'
        diffs.append(dict(question_id=qid,category=a['category'],role=a['role'],outcome=outcome,
            control_recall=bv,treatment_recall=av,delta=None if av is None else av-bv,
            gained_known_source_ids=sorted(set(a['evaluation']['complete_relevant_sources'])-set(b['evaluation']['complete_relevant_sources'])),
            lost_known_source_ids=sorted(set(b['evaluation']['complete_relevant_sources'])-set(a['evaluation']['complete_relevant_sources'])),
            top5_order_changed=stable_ranking(raw_rows[treatment][qid])!=stable_ranking(raw_rows[control][qid]),
            top5_membership_changed=set(stable_ranking(raw_rows[treatment][qid]))!=set(stable_ranking(raw_rows[control][qid]))))
    metrics={}
    for name in first_report['aggregate']['metrics']:
        a=reports[treatment]['aggregate']['metrics'][name]; b=reports[control]['aggregate']['metrics'][name]
        metrics[name]=dict(control=b['mean'],treatment=a['mean'],
            absolute_difference=None if a['mean'] is None or b['mean'] is None else a['mean']-b['mean'],
            relative_difference=None if b['mean'] in (0,None) or a['mean'] is None else (a['mean']-b['mean'])/b['mean'],
            control_n=b['contributing_questions'],treatment_n=a['contributing_questions'])
    categories={}
    for category in reports[control]['strata']['category']:
        a=reports[treatment]['strata']['category'][category]; b=reports[control]['strata']['category'][category]
        categories[category]=dict(questions=a['questions'],defined_n=a['metrics']['known_relevant_source_recall']['contributing_questions'],
            control_recall=b['metrics']['known_relevant_source_recall']['mean'],
            treatment_recall=a['metrics']['known_relevant_source_recall']['mean'],
            outcomes=dict(Counter(r['outcome'] for r in diffs if r['category']==category)))
    return dict(treatment=treatment,control=control,outcomes=dict(Counter(r['outcome'] for r in diffs)),
                metrics=metrics,categories=categories,question_differences=diffs)
pairs={name:paired(a,b) for name,a,b in (('or_vs_vector','or','vector'),('or_vs_and','or','and'),('and_vs_vector','and','vector'))}
aggregate={name:{label:reports[label]['aggregate']['metrics'][name] for label in LABELS}
           for name in first_report['aggregate']['metrics']}
undefined=[dict(question_id=qid,category=r['category'],answerability=r['answerability'])
           for qid,r in rows['vector'].items() if r['metrics']['known_relevant_source_recall'] is None]
result=dict(status='PASS',questions=60,common_defined_denominator=60-len(undefined),undefined_questions=undefined,
    aggregate=aggregate,pairs=pairs,latency_ns={label:report['latency_ns'] for label,report in reports.items()},
    configuration_fingerprints={label:item['configuration_fingerprint'] for label,item in raw.items()},
    implementation_checksums={label:item['configuration'].get('strategy_configuration',{}).get('implementation_checksums') for label,item in raw.items()},
    runner_checksums=first['configuration']['repository']['runner_code_checksums'],
    security={label:report['security'] for label,report in reports.items()},
    external_embedding_requests={label:0 for label in LABELS},
    raw_artifact_sha256={label:hashlib.sha256((BASE/f'phase35-threeway-{label}-20261205/run.json').read_bytes()).hexdigest() for label in LABELS},
    corpus_fingerprint=first['configuration']['snapshot_replay']['corpus_fingerprint'],
    question_set_fingerprint=first['configuration']['snapshot_replay']['selected_question_set_fingerprint'])
(OUT/'comparison.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n',encoding='utf-8')
print(json.dumps(dict(outcomes={k:v['outcomes'] for k,v in pairs.items()},
    primary={label:report['aggregate']['metrics']['known_relevant_source_recall']['mean'] for label,report in reports.items()}),indent=2))
