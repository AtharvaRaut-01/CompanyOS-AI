"""Development-only annotation validation. Reads only the reviewer package."""
import collections
import datetime
import hashlib
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent
PACKAGE = OUT.parent / 'phase35-relevance-review-20261205' / 'reviewer'
ANNOTATIONS = PACKAGE / 'model_assisted_20261205'
EXPECTED = 'f675627431d323a6f2eb6237fe807cd79cad31873c985ae319ddbca489fad0dd'

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def rows(p):
    return [json.loads(line) for line in p.read_text(encoding='utf-8').splitlines()]

def main():
    original = ANNOTATIONS / 'model_assisted_judgments.jsonl'
    assert sha(original) == EXPECTED, 'STOP: uploaded/final annotation digest mismatch'
    package_manifest = json.loads((PACKAGE / 'manifest.json').read_text())
    hashes = {name: sha(PACKAGE / name) for name in package_manifest['files']}
    assert hashes == package_manifest['files']
    annotation_report = json.loads((ANNOTATIONS / 'annotation_report.json').read_text())
    assert annotation_report['reviewer_input_sha256'] == hashes
    locks = {}
    for line in (ANNOTATIONS / 'SHA256SUMS.txt').read_text().splitlines():
        digest, name = line.split('  ', 1)
        assert sha(ANNOTATIONS / name) == digest
        locks[name] = digest
    assert locks[original.name] == EXPECTED
    template = rows(PACKAGE / 'blank_judgments.jsonl')
    judgments = rows(original)
    questions = rows(PACKAGE / 'blinded_records.jsonl')
    assert len(questions) == 60 and len(judgments) == len(template) == 2008
    assert all(x['review_status'] == 'pending' and x['relevance_grade'] is None for x in template)
    sources = {}
    identity_text = {}
    for q in questions:
        assert q['question_role'] in {'employee', 'hr', 'admin'}
        for s in q['source_passages']:
            pair = s['pair_review_id']
            assert pair not in sources
            sources[pair] = (q, s)
            ident = s['source_review_id']
            metadata = {k: s[k] for k in ('document_review_id', 'document_title', 'document_version', 'document_classification', 'document_content_sha256', 'source_location', 'source_start', 'source_end', 'source_text')}
            assert ident not in identity_text or identity_text[ident] == metadata
            identity_text[ident] = metadata
    assert len(identity_text) == 181
    assert len({j['pair_review_id'] for j in judgments}) == 2008
    assert set(sources) == {j['pair_review_id'] for j in judgments} == {j['pair_review_id'] for j in template}
    permissions = {'employee': {'COMPANY'}, 'hr': {'COMPANY', 'HR_ONLY'}, 'admin': {'COMPANY', 'HR_ONLY', 'PRIVATE'}}
    quotes = 0
    for blank, judgment in zip(template, judgments):
        assert set(blank) == set(judgment)
        assert all(blank[k] == judgment[k] for k in ('question_review_id', 'pair_review_id', 'source_review_id', 'reviewer_id'))
        q, s = sources[judgment['pair_review_id']]
        assert q['question_review_id'] == judgment['question_review_id']
        assert s['source_review_id'] == judgment['source_review_id']
        assert s['document_classification'] in permissions[q['question_role']]
        assert s['document_version'] == '2'
        assert judgment['access_finding'] == 'permitted'
        assert judgment['review_status'] == 'completed'
        grade = judgment['relevance_grade']
        assert type(grade) is int and grade in range(4)
        assert judgment['rationale'] and judgment['completed_at']
        assert 'Model-assisted annotation pending human adjudication' in judgment['applicability_notes']
        quote = judgment['supporting_quote']
        if grade >= 1:
            assert isinstance(quote, str) and quote and quote in s['source_text']
            quotes += 1
        elif quote is not None:
            assert quote in s['source_text']
    frozen = OUT / 'frozen_model_assisted_judgments.jsonl'
    if frozen.exists():
        assert sha(frozen) == EXPECTED
    else:
        frozen.write_bytes(original.read_bytes())
    assert sha(frozen) == sha(original) == EXPECTED
    report = {
        'status': 'PASS', 'scope': 'development only',
        'provenance': 'Model-assisted annotations, all pending human adjudication; no approval inferred from completed review_status or preserved human reviewer_id.',
        'annotation_sha256': EXPECTED, 'uploaded_sha256': EXPECTED, 'uploaded_digest_match': True,
        'mismatch_investigation': 'The current local annotation, supplied uploaded digest and existing annotation SHA256SUMS all agree. The earlier conversational intermediate digest was superseded by final regeneration; no mismatch in the final files requires reconciliation. This audit did not regenerate or edit any annotation.',
        'unique_pairs': 2008, 'questions': 60, 'unique_sources': 181, 'exact_nonzero_quotes': quotes,
        'grade_counts': dict(collections.Counter(str(j['relevance_grade']) for j in judgments)),
        'template_exact_fields_order_and_identity': True,
        'question_role_authorization_failures': 0, 'unresolved_source_judgments': 0,
        'package_files_verified': len(hashes),
        'dataset_fingerprint': package_manifest['dataset_fingerprint'],
        'review_pool_fingerprint': package_manifest['review_pool_fingerprint'],
        'saved_semantic_artifact_hashes': package_manifest['artifact_sha256'],
        'reviewer_package_hashes': hashes, 'annotation_bundle_hashes': locks,
        'frozen_file': str(frozen.relative_to(OUT)),
        'validated_at_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'limitations': 'Structural and evidence-quote validation does not establish correctness of relevance grades or independence of the model annotations. Canonical dataset fingerprint is preserved from the authorized manifest; held-out records are not opened to recompute it.'
    }
    (OUT / 'annotation_validation.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    (OUT / 'ANNOTATION_FREEZE.sha256').write_text(f'{EXPECTED}  {frozen.name}\n', encoding='utf-8')
    print(json.dumps({k: report[k] for k in ('status', 'annotation_sha256', 'unique_pairs', 'exact_nonzero_quotes', 'question_role_authorization_failures', 'package_files_verified')}, indent=2))

if __name__ == '__main__':
    main()
