"""Local preparation only: saved development artifacts -> blinded human review."""
from collections import Counter
from copy import deepcopy
import hashlib
import hmac
import json
from pathlib import Path
import sys
from types import SimpleNamespace

BACKEND=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(BACKEND))
from app.services.benchmark_dataset import SourceDocument, SourcePassageAnnotation, EvaluationQuestion
from app.services.benchmark_mapping import normalized, align
from app.services.benchmark_reporting import _verified_row
from app.services.benchmark_retrieval_evaluator import VISIBILITY

OUT=Path(__file__).resolve().parent
BASE=OUT.parent
MANIFEST=BACKEND/'evaluation/datasets/enterprise_v1/evaluation_manifest.json'
INPUT_DIR=BASE/'phase35-threeway-comparison-20261205'
FINGERPRINT='99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a'
SEED=b'companyos-development-pooled-review-v1-20261205'
REVIEWER=dict(reviewer_id='companyos-reviewer-001',name='Atharva Raut',approved_role='admin',
    capacity='Project developer and designated human adjudicator; not an independent external reviewer',
    authorization_basis='Explicit user confirmation in Phase 3.5.3d.3a',
    scope='All 60 development questions and permitted synthetic Veyra corpus context only')
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False)
def fingerprint(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()
def blind(kind,key):
    return kind+'-'+hmac.new(SEED,canonical(key).encode(),hashlib.sha256).hexdigest()[:20]
def order(key):
    return hmac.new(SEED,b'presentation:'+canonical(key).encode(),hashlib.sha256).hexdigest()
def write(path,value):
    path.write_text(json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf-8')
def jsonl(path,rows):
    path.write_text(''.join(json.dumps(row,ensure_ascii=False,allow_nan=False)+'\n' for row in rows),encoding='utf-8')

assert REVIEWER['approved_role']=='admin'
for name in ('reviewer','restricted'):
    (OUT/name).mkdir(exist_ok=False)
payload=json.loads(MANIFEST.read_text(encoding='utf-8'))
prior_hashes=json.loads((INPUT_DIR/'preserved-before.json').read_text())
prior_manifest_hash=next(v for k,v in prior_hashes.items() if k.replace('\\','/').endswith('enterprise_v1/evaluation_manifest.json'))
assert digest(MANIFEST)==prior_manifest_hash and payload['fingerprint']==FINGERPRINT
# Inspect/validate development records only. Other question contents and labels
# are neither validated individually, copied, printed nor used in the pool.
selected_raw=[q for q in payload['questions'] if q['split']=='development']
questions={q.question_id:q for q in map(EvaluationQuestion.model_validate,selected_raw)}
assert len(questions)==60 and set(questions)==set(payload['splits']['development'])
documents={d.document_id:d for d in map(SourceDocument.model_validate,payload['documents'])}
sources={s.source_id:s for s in map(SourcePassageAnnotation.model_validate,payload['sources'])}
dataset=SimpleNamespace(documents=list(documents.values()),sources=list(sources.values()))
texts={}
preserved={str(MANIFEST):digest(MANIFEST)}
for doc in documents.values():
    path=MANIFEST.parent/doc.path
    assert path.resolve().is_relative_to(MANIFEST.parent.resolve()) and not path.is_symlink()
    assert digest(path)==doc.content_sha256
    texts[doc.document_id]=path.read_text(encoding='utf-8-sig')
    preserved[str(path)]=digest(path)
raw={}; eval_reports={}; artifact_hashes={}
comparison=json.loads((INPUT_DIR/'comparison.json').read_text())
for label in ('vector','and','or'):
    path=BASE/f'phase35-threeway-{label}-20261205/run.json'
    artifact=raw[label]=json.loads(path.read_text())
    assert artifact['status']=='completed' and artifact['dataset_fingerprint']==FINGERPRINT
    assert artifact['counts']==dict(selected=60,planned=60,executed=60,success=60,failed=0,skipped=0)
    assert set(artifact['configuration']['selected_question_ids'])==set(questions)
    assert artifact['configuration']['top_k']==5 and artifact['configuration']['split']=='development'
    assert digest(path)==comparison['raw_artifact_sha256'][label]
    artifact_hashes[label]=preserved[str(path)]=digest(path)
    report_path=BASE/f'phase35-threeway-{label}-20261205-evaluation/evaluation.json'
    report=eval_reports[label]=json.loads(report_path.read_text())
    assert report['security']['status']=='verified_safe' and report['raw_artifact_sha256']==digest(path)
    preserved[str(report_path)]=digest(report_path)
for name in ('manifest.json','vectors.sqlite3','build-report.json'):
    path=BASE/'phase35-semantic-development-20261204'/name
    preserved[str(path)]=digest(path)
cache=BACKEND/'evaluation/cache/gemini-embeddings.sqlite3'
preserved[str(cache)]=digest(cache)

records=[]; templates=[]; chunk_templates=[]; mappings=[]; old_labels=[]
category_stats={}; issues=[]; memberships={}; source_occurrences=0; source_union_pairs=0
candidate_occurrences=0; unique_chunks_total=0; known_added_total=0; zero_overlap_chunks=0; context_added_total=0
judged_total=0; source_words=0; chunk_words=0
stable_pool=[]
for qid,q in questions.items():
    qr=blind('Q',qid)
    chunks={}; origins={}; pooled_sources=set(); pair_to_chunks={}
    for label,artifact in raw.items():
        row=next(r for r in artifact['results'] if r['question_id']==qid)
        assert row['split']=='development' and row['role']==q.role and row['status']=='success'
        verified=_verified_row(row,artifact['corpus']['mapping'],dataset,MANIFEST,2)
        assert all(p['mapping'] for e in verified['retrieved_evidence'] for p in e['passages'])
        for candidate in row['retrieved_evidence']:
            assert len(candidate['passages'])==1
            p=candidate['passages'][0]; m=p['mapping']
            did=m['dataset_document_id']; doc=documents[did]
            assert doc.visibility in VISIBILITY[q.role] and doc.visibility in VISIBILITY['admin']
            assert doc.version==m['dataset_version'] and m['alignment']['status']=='mapped'
            key=(did,doc.version,m['ordinal'],m['chunk_text_sha256'])
            candidate_occurrences+=1
            if key in chunks:
                assert chunks[key]['chunk_text']==m['chunk_text'] and chunks[key]['source_overlaps']==m['source_overlaps']
            chunks[key]=m
            origins.setdefault(key,[]).append(dict(strategy=label,original_rank=candidate['rank'],score=candidate['score']))
            for overlap in m['source_overlaps']:
                sid=overlap['source_id']
                assert sid not in q.forbidden_source_ids
                assert sources[sid].document_id==did and sources[sid].document_version==doc.version
                pooled_sources.add(sid)
                pair_to_chunks.setdefault(sid,set()).add(key)
                source_occurrences+=1
    source_union_pairs+=len(pooled_sources)
    added=set(q.relevant_source_ids)-pooled_sources
    mandatory_pool=pooled_sources|set(q.relevant_source_ids)
    # Include all permitted source annotations from those same documents as
    # neutral context. Otherwise an unlinked source would disclose that it was
    # added specifically because of a prior positive judgment.
    context_documents={sources[sid].document_id for sid in mandatory_pool}|{key[0] for key in chunks}
    pool=mandatory_pool|{sid for sid,source in sources.items() if source.document_id in context_documents
        and documents[source.document_id].visibility in VISIBILITY[q.role] and sid not in q.forbidden_source_ids}
    context_added_total+=len(pool-mandatory_pool)
    known_added_total+=len(added)
    source_records=[]; chunk_records=[]
    for sid in sorted(pool,key=lambda sid:order([qid,'source',sid])):
        source=sources[sid]; doc=documents[source.document_id]
        assert doc.visibility in VISIBILITY[q.role] and doc.visibility in VISIBILITY['admin']
        assert sid not in q.forbidden_source_ids
        original=texts[doc.document_id]
        value=source.text if source.span is None else original[source.span.start:source.span.end]
        assert value
        bounds=align(normalized(original),value)
        assert bounds.status=='mapped'
        sr=blind('S',[sid,doc.document_id,doc.version]); pair=blind('P',[qid,sid,doc.version])
        related=[]
        for key in sorted(pair_to_chunks.get(sid,()),key=lambda k:order([qid,'chunk',k])):
            m=chunks[key]; overlap=next(o for o in m['source_overlaps'] if o['source_id']==sid)
            assert overlap['overlap_start']>=bounds.start and overlap['overlap_end']<=bounds.end
            related.append(dict(chunk_review_id=blind('C',[qid,key]),
                overlap_start=overlap['overlap_start'],overlap_end=overlap['overlap_end'],
                source_characters=overlap['source_characters'],
                complete_source_coverage=overlap['complete_source_coverage']))
        source_records.append(dict(pair_review_id=pair,source_review_id=sr,
            document_review_id=blind('D',[doc.document_id,doc.version]),document_title=doc.title,
            document_version=doc.version,document_classification=doc.visibility,
            document_content_sha256=doc.content_sha256,source_location=source.location,
            coordinate_system='whitespace-normalized-extracted-text-character-offsets-v1',
            source_start=bounds.start,source_end=bounds.end,source_text=value,chunk_links=related))
        templates.append(dict(question_review_id=qr,pair_review_id=pair,source_review_id=sr,
            reviewer_id=REVIEWER['reviewer_id'],review_status='pending',relevance_grade=None,
            access_finding=None,rationale=None,supporting_quote=None,applicability_notes=None,
            needs_more_context=None,question_issue=None,completed_at=None))
        old_labels.append(dict(pair_review_id=pair,existing_grade=q.relevance.get(sid),
            previously_judged=sid in q.relevance))
        mappings.append(dict(pair_review_id=pair,question_review_id=qr,question_id=qid,
            source_review_id=sr,source_id=sid,document_id=doc.document_id,document_version=doc.version,
            canonical_source_span=source.span.model_dump() if source.span else None,
            normalized_source_bounds=[bounds.start,bounds.end],
            inclusion_reason=('pooled_source_overlap' if sid in pooled_sources else
                              'known_relevant_missed_by_pool' if sid in added else 'same_document_context')))
        stable_pool.append([qid,sid,doc.document_id,doc.version,bounds.start,bounds.end])
        judged_total+=sid in q.relevance
        source_words+=len(value.split())
    for key in sorted(chunks,key=lambda k:order([qid,'chunk',k])):
        m=chunks[key]; cr=blind('C',[qid,key])
        overlaps=[dict(pair_review_id=blind('P',[qid,o['source_id'],m['dataset_version']]),
            source_review_id=blind('S',[o['source_id'],m['dataset_document_id'],m['dataset_version']]),
            overlap_start=o['overlap_start'],overlap_end=o['overlap_end'],source_characters=o['source_characters'],
            complete_source_coverage=o['complete_source_coverage']) for o in m['source_overlaps']]
        chunk_records.append(dict(chunk_review_id=cr,document_review_id=blind('D',list(key[:2])),
            document_title=documents[key[0]].title,document_version=key[1],document_classification=documents[key[0]].visibility,
            chunk_text=m['chunk_text'],chunk_text_sha256=key[3],
            normalized_start=m['alignment']['start'],normalized_end=m['alignment']['end'],source_links=overlaps))
        chunk_templates.append(dict(question_review_id=qr,chunk_review_id=cr,reviewer_id=REVIEWER['reviewer_id'],
            review_status='pending',mapping_issue=None,unannotated_support_quote=None,
            proposed_normalized_span=None,rationale=None))
        memberships[cr]=dict(question_id=qid,stable_chunk_identity=key,origins=origins[key])
        zero_overlap_chunks+=not bool(overlaps)
        chunk_words+=len(m['chunk_text'].split())
    records.append(dict(question_review_id=qr,question_text=q.text,question_role=q.role,
        source_passages=source_records,pooled_chunks=chunk_records))
    unique_chunks_total+=len(chunks)
    stat=category_stats.setdefault(q.category,Counter())
    stat.update(questions=1,source_pairs=len(pool),already_judged=sum(s in q.relevance for s in pool),
                unjudged=sum(s not in q.relevance for s in pool),unique_chunks=len(chunks))

records.sort(key=lambda r:order(['question',r['question_review_id']]))
templates.sort(key=lambda r:order(['judgment',r['pair_review_id']]))
chunk_templates.sort(key=lambda r:order(['chunk-note',r['chunk_review_id']]))
assert len({r['pair_review_id'] for r in templates})==len(templates)
assert all(t['relevance_grade'] is None for t in templates)
assert len(records)==60
jsonl(OUT/'reviewer/blinded_records.jsonl',records)
jsonl(OUT/'reviewer/blank_judgments.jsonl',templates)
jsonl(OUT/'reviewer/blank_context_notes.jsonl',chunk_templates)
write(OUT/'restricted/identity_and_strategy_mapping.json',dict(seed=SEED.decode(),pairs=mappings,chunks=memberships))
write(OUT/'restricted/existing_labels.json',old_labels)
write(OUT/'restricted/development_question_context.json',[
    dict(question_review_id=blind('Q',qid),question_id=qid,category=q.category,
         answerability=q.answerability,expected_answer=q.expected_answer,expected_facts=q.expected_facts,
         rubric=q.rubric,forbidden_source_ids=q.forbidden_source_ids,
         relevant_source_ids=q.relevant_source_ids,relevance=q.relevance) for qid,q in questions.items()])
write(OUT/'restricted/authorization.json',REVIEWER|dict(question_role_visibility={k:sorted(v) for k,v in VISIBILITY.items()},
    distribution_scope='reviewer directory only; restricted files are coordinator-only until blind judgments are locked',
    os_acl_isolation=False,identity_verified_by='User attestation; no external identity check performed'))
pool_fingerprint=fingerprint(dict(dataset_fingerprint=FINGERPRINT,source_pairs=sorted(stable_pool),
    question_chunk_pairs=sorted([[info['question_id'],info['stable_chunk_identity']] for info in memberships.values()]),
    question_text_sha256=sorted([[q.question_id,hashlib.sha256(q.text.encode()).hexdigest()] for q in questions.values()])))
reviewer_hashes={p.name:digest(p) for p in (OUT/'reviewer').iterdir() if p.is_file()}
write(OUT/'reviewer/manifest.json',dict(package_schema_version=1,scope='development-only',
    dataset_fingerprint=FINGERPRINT,review_pool_fingerprint=pool_fingerprint,
    artifact_sha256=sorted(artifact_hashes.values()),files=reviewer_hashes,
    reviewer_id=REVIEWER['reviewer_id'],authorized_reviewer_role='admin',
    source_pair_count=len(templates),question_count=60))
stats=dict(status='PASS',reviewer=REVIEWER,questions=60,unique_question_source_pairs=len(templates),
    already_judged=judged_total,unjudged=len(templates)-judged_total,
    candidate_occurrences=candidate_occurrences,unique_question_chunk_pairs=unique_chunks_total,
    duplicate_chunk_reductions=candidate_occurrences-unique_chunks_total,
    source_overlap_occurrences=source_occurrences,source_pairs_from_candidate_union=source_union_pairs,
    duplicate_source_overlap_reductions=source_occurrences-source_union_pairs,
    known_relevant_sources_added=known_added_total,same_document_context_pairs_added=context_added_total,
    zero_source_overlap_chunks=zero_overlap_chunks,
    role_question_counts=dict(Counter(q.role for q in questions.values())),
    category_workload={k:dict(v) for k,v in category_stats.items()},
    source_words_with_repeats=source_words,chunk_words_with_repeats=chunk_words,
    dataset_fingerprint=FINGERPRINT,review_pool_fingerprint=pool_fingerprint,
    artifact_sha256=artifact_hashes,missing_context_or_authorization_failures=issues,
    planning_hours_1_to_3_minutes_per_source_pair=[len(templates)/60,len(templates)*3/60])
write(OUT/'restricted/workload.json',stats)
write(OUT/'restricted/preserved_inputs.json',preserved)
# Re-read reviewer data and ensure forbidden blind metadata is absent by keys.
banned={'strategy','origins','original_rank','rank','score','category','answerability',
        'expected_answer','expected_facts','rubric','relevance','existing_grade','previously_judged','inclusion_reason'}
def check(value):
    if isinstance(value,dict):
        assert not (set(value)&banned),set(value)&banned
        for child in value.values(): check(child)
    elif isinstance(value,list):
        for child in value: check(child)
for record in records: check(record)
assert all(digest(Path(p))==v for p,v in preserved.items())
write(OUT/'verification.json',dict(status='PASS',development_records=60,all_judgments_blank=True,
    no_strategy_rank_score_or_prior_label_fields=True,all_sources_question_role_authorized=True,
    reviewer_admin_authorization_user_confirmed=True,source_boundaries_and_chunk_hashes_verified=True,
    original_inputs_unchanged=True,preserved_file_count=len(preserved),
    reviewer_records_sha256=digest(OUT/'reviewer/blinded_records.jsonl')))
print(json.dumps({k:v for k,v in stats.items() if k not in ('artifact_sha256',)},indent=2))
