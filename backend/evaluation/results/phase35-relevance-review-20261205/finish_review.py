"""Render and verify already prepared blind records; no retrieval or labeling."""
from collections import Counter
import hashlib
import json
from pathlib import Path

OUT=Path(__file__).resolve().parent
REVIEWER=OUT/'reviewer'
def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def read_jsonl(path): return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
def write(path,value): path.write_text(json.dumps(value,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
records=read_jsonl(REVIEWER/'blinded_records.jsonl')
templates=read_jsonl(REVIEWER/'blank_judgments.jsonl')
notes=read_jsonl(REVIEWER/'blank_context_notes.jsonl')
workload=json.loads((OUT/'restricted/workload.json').read_text())
mapping=json.loads((OUT/'restricted/identity_and_strategy_mapping.json').read_text())
labels=json.loads((OUT/'restricted/existing_labels.json').read_text())
questions=REVIEWER/'questions'
questions.mkdir(exist_ok=False)
index=['# Blinded development review','',
       'Assigned reviewer: companyos-reviewer-001. Read INSTRUCTIONS.md first.',
       'Use a working copy of the blank templates. Every judgment is pending.',
       'The following is presentation order, not retrieval order.','']
for number,record in enumerate(records,1):
    qid=record['question_review_id']
    index.append(f'{number}. [{qid}](questions/{qid}.md)')
    lines=[f'# {qid}','',f"Question role: **{record['question_role']}**",'',
           '````text',record['question_text'],'````','',
           '## Source passages','',
           'Grade each complete source passage in the judgment template. Chunk coverage is separate.','']
    for source in record['source_passages']:
        lines.extend([f"### {source['pair_review_id']}",'',
            f"Source: {source['source_review_id']}; document: {source['document_title']}; version: {source['document_version']}; classification: {source['document_classification']}.",
            f"Location: {json.dumps(source['source_location'],ensure_ascii=False)}.",
            f"Normalized document interval: [{source['source_start']}, {source['source_end']}).",'',
            '````text',source['source_text'],'````',''])
        if source['chunk_links']:
            lines.append('Chunk intersections:')
            lines.append('')
            for link in source['chunk_links']:
                lines.append(f"- {link['chunk_review_id']}: [{link['overlap_start']}, {link['overlap_end']}); complete source coverage: {link['complete_source_coverage']}.")
            lines.append('')
        else:
            lines.extend(['No pooled chunk intersection is listed. This is not a relevance suggestion.',''])
    lines.extend(['## Pooled chunk context','',
                  'Chunks are shown in randomized order and remain linked to original source intervals.',''])
    for chunk in record['pooled_chunks']:
        lines.extend([f"### {chunk['chunk_review_id']}",'',
            f"Document: {chunk['document_title']}; version: {chunk['document_version']}; classification: {chunk['document_classification']}.",
            f"Normalized interval: [{chunk['normalized_start']}, {chunk['normalized_end']}); exact text SHA-256: {chunk['chunk_text_sha256']}.",
            '', '````text',chunk['chunk_text'],'````',''])
    (questions/(qid+'.md')).write_text('\n'.join(lines)+'\n',encoding='utf-8')
(REVIEWER/'INDEX.md').write_text('\n'.join(index)+'\n',encoding='utf-8')

expected_pairs={s['pair_review_id'] for r in records for s in r['source_passages']}
expected_chunks={c['chunk_review_id'] for r in records for c in r['pooled_chunks']}
assert expected_pairs=={t['pair_review_id'] for t in templates}=={x['pair_review_id'] for x in labels}
assert expected_chunks==set(mapping['chunks'])=={n['chunk_review_id'] for n in notes}
assert all(t['relevance_grade'] is None and t['rationale'] is None and t['review_status']=='pending' for t in templates)
assert len(templates)==len(expected_pairs)==2008 and len(expected_chunks)==388
assert all(len(origin)>0 for origin in (v['origins'] for v in mapping['chunks'].values()))
assert Counter(o['strategy'] for chunk in mapping['chunks'].values() for o in chunk['origins'])==dict(vector=300,**{'and':300,'or':300})
strategy_ids=('exact_pgvector_cosine','hybrid_vector_lexical_rrf','hybrid_vector_lexical_or_rrf_v1')
for path in REVIEWER.rglob('*'):
    if path.is_file():
        content=path.read_text(encoding='utf-8')
        assert not any(value in content for value in strategy_ids),str(path)

# Count previously known positive pairs not completely covered by any original
# strategy, without disclosing their status in the reviewer packet.
base=OUT.parent
context=json.loads((OUT/'restricted/development_question_context.json').read_text())
evaluations={label:json.loads((base/f'phase35-threeway-{label}-20261205-evaluation/evaluation.json').read_text())
             for label in ('vector','and','or')}
fully_missed=[]
for question in context:
    complete=set()
    for report in evaluations.values():
        row=next(r for r in report['per_query'] if r['question_id']==question['question_id'])
        complete.update(row['evaluation']['complete_relevant_sources'])
    fully_missed.extend([question['question_id'],sid] for sid in set(question['relevant_source_ids'])-complete)
workload['known_positive_pairs_not_completely_covered_by_any_strategy']=len(fully_missed)
workload['known_positive_missed_pairs']=fully_missed
write(OUT/'restricted/workload.json',workload)

manifest=json.loads((REVIEWER/'manifest.json').read_text())
manifest['files']={str(p.relative_to(REVIEWER)):digest(p) for p in sorted(REVIEWER.rglob('*')) if p.is_file() and p.name!='manifest.json'}
write(REVIEWER/'manifest.json',manifest)
preserved=json.loads((OUT/'restricted/preserved_inputs.json').read_text())
assert all(digest(Path(path))==value for path,value in preserved.items())
verification=json.loads((OUT/'verification.json').read_text())
verification.update(human_readable_question_pages=60,all_900_candidate_occurrences_accounted_for=True,
    no_strategy_identifiers_in_reviewer_directory=True,all_2008_judgments_still_blank=True,
    all_reviewer_files_fingerprinted=True,canonical_and_historical_inputs_unchanged=True)
write(OUT/'verification.json',verification)
write(OUT/'PACKAGE_MANIFEST.json',dict(status='PREPARED_NOT_ANNOTATED',
    dataset_fingerprint=workload['dataset_fingerprint'],review_pool_fingerprint=workload['review_pool_fingerprint'],
    artifact_sha256=workload['artifact_sha256'],
    files={str(p.relative_to(OUT)):digest(p) for p in sorted(OUT.rglob('*')) if p.is_file()
           and p.name not in ('PACKAGE_MANIFEST.json','finish.log','finish.exit.txt')}))
print(json.dumps(dict(status='PASS',source_pairs=2008,blank_judgments=len(templates),question_pages=60,
                     known_positive_pairs_not_completely_covered_by_any_strategy=len(fully_missed)),indent=2))
