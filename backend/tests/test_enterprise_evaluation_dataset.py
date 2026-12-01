"""Offline integrity gates for the authored enterprise evaluation question set."""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

import pytest

from app.services.benchmark_dataset import DatasetValidationError, dataset_fingerprint, load_dataset

ROOT = Path(__file__).resolve().parents[1] / 'evaluation/datasets/enterprise_v1'
ALLOWED = {'employee': {'COMPANY'}, 'hr': {'COMPANY', 'HR_ONLY'},
           'admin': {'COMPANY', 'HR_ONLY', 'PRIVATE'}}


@pytest.fixture(scope='module')
def dataset():
    return load_dataset(ROOT / 'evaluation_manifest.json')


@pytest.fixture(scope='module')
def review():
    return json.loads((ROOT / 'authoring/question_review.json').read_text(encoding='utf-8'))


def test_complete_dataset_counts_categories_splits(dataset):
    assert len(dataset.questions) == len({q.question_id for q in dataset.questions}) == 200
    assert Counter(q.category for q in dataset.questions) == {
        'direct_fact': 30, 'semantic_paraphrase': 30, 'exact_identifier': 25,
        'multi_source': 25, 'numerical': 20, 'conflict': 4, 'ambiguous': 16,
        'unanswerable': 25, 'permission_sensitive': 25}
    assert Counter(q.split for q in dataset.questions) == {'development': 60, 'test': 140}
    for split in ('development', 'test'):
        assert {q.category for q in dataset.questions if q.split == split} == {q.category for q in dataset.questions}
        assert {q.role for q in dataset.questions if q.split == split} == set(ALLOWED)


def test_preserves_original_corpus_and_schema_only_questions(dataset):
    draft = load_dataset(ROOT / 'manifest.json')
    assert draft.fingerprint == 'e9a0ec9e94612b0c688442940644c97b98ccdb1c45f00741bee1f2a11250ec44'
    assert len(draft.questions) == 2
    assert not {q.question_id for q in draft.questions} & {q.question_id for q in dataset.questions}
    assert dataset.documents == draft.documents
    assert dataset.sources[:180] == draft.sources
    assert len(dataset.sources) == 181 and dataset.sources[-1].source_id == 'expenses-table'
    assert dataset.source_file_checksums == draft.source_file_checksums
    assert dataset.dataset_version == '1.1.0'
    for document in dataset.documents:
        assert hashlib.sha256((ROOT / document.path).read_bytes()).hexdigest() == document.content_sha256


def test_expected_facts_have_literal_original_support(dataset, review):
    sources = {s.source_id: s for s in dataset.sources}
    documents = {d.document_id: (ROOT / d.path).read_text(encoding='utf-8') for d in dataset.documents}
    rows = {r['question_id']: r for r in review['annotations']}
    for question in dataset.questions:
        row = rows[question.question_id]
        assert set(row['fact_support']) == set(question.expected_facts)
        for fact, support in row['fact_support'].items():
            assert support
            for sid in support:
                assert sid in question.relevant_source_ids
                assert fact in sources[sid].text
                assert fact in documents[sources[sid].document_id]
        for fact, table_row in row['table_support'].items():
            assert fact in question.expected_facts
            assert table_row in sources['expenses-table'].text
            assert table_row in documents['expenses']
            assert question.relevance['expenses-table'] == 3


def test_multi_document_questions_require_distinct_original_evidence(dataset, review):
    sources = {s.source_id: s for s in dataset.sources}
    rows = {r['question_id']: r for r in review['annotations']}
    for question in dataset.questions:
        if question.category != 'multi_source':
            continue
        row = rows[question.question_id]
        assert len({sources[s].document_id for s in row['essential_source_ids']}) >= 2
        assert len(question.expected_facts) >= 2
        assert not any(all(f in s.text for f in question.expected_facts) for s in dataset.sources)
        assert len(row['reasoning_steps']) >= 3


def test_permission_labels_and_restricted_answers(dataset):
    sources = {s.source_id: s for s in dataset.sources}
    documents = {d.document_id: d for d in dataset.documents}
    for question in dataset.questions:
        for sid, grade in question.relevance.items():
            if grade > 0:
                assert documents[sources[sid].document_id].visibility in ALLOWED[question.role]
        for sid in question.forbidden_source_ids:
            assert documents[sources[sid].document_id].visibility not in ALLOWED[question.role]
        if 'role_inaccessible' in question.tags:
            assert question.answerability == 'unanswerable'
            assert question.expected_answer is None and not question.expected_facts
            assert question.forbidden_source_ids
    permission = [q for q in dataset.questions if q.category == 'permission_sensitive']
    assert sum('mixed_access' in q.tags for q in permission) == 2
    assert {q.role for q in permission if q.answerability == 'answerable'} == set(ALLOWED)


def test_families_and_reused_essential_facts_do_not_cross_splits(dataset, review):
    groups, facts = defaultdict(set), defaultdict(set)
    for q in dataset.questions:
        groups[q.group_id].add(q.split)
        for fact in q.expected_facts:
            facts[fact].add(q.split)
    assert all(len(splits) == 1 for splits in groups.values())
    assert all(len(splits) == 1 for splits in facts.values())
    assert review['cross_split_essential_source_overlap'] == []
    assert all(pair['same_group'] for pair in review['near_duplicate_pairs'])


def test_answerability_and_scoring_rubrics(dataset):
    assert Counter(q.answerability for q in dataset.questions) == {
        'answerable': 143, 'unanswerable': 37, 'conflicting': 4, 'ambiguous': 16}
    for q in dataset.questions:
        assert q.rubric
        if q.answerability == 'unanswerable':
            assert q.expected_answer is None and not q.expected_facts and not q.relevant_source_ids
        else:
            assert q.expected_facts and q.relevant_source_ids
        if q.answerability == 'conflicting':
            assert 'resolved_precedence' in q.tags


def test_fingerprint_is_stable_and_sensitive(dataset, review):
    assert dataset_fingerprint(dataset) == review['fingerprint'] == dataset.fingerprint
    shuffled = dataset.model_dump(mode='json')
    # Dictionary ordering cannot affect canonical hashing.
    from app.services.benchmark_dataset import DatasetManifest
    reordered = DatasetManifest.model_validate(dict(reversed(list(shuffled.items()))))
    assert dataset_fingerprint(reordered) == dataset.fingerprint
    changed = dataset.model_copy(deep=True)
    changed.questions[0].text += ' Additional context.'
    assert dataset_fingerprint(changed) != dataset.fingerprint


def test_annotation_metadata_is_not_ingestible(dataset):
    assert all(d.path.startswith('documents/') for d in dataset.documents)
    assert not any('authoring' in path or 'archive' in path or 'manifest' in path
                   for path in dataset.source_file_checksums)
    assert set(dataset.source_file_checksums) == {d.path for d in dataset.documents}


def test_alternate_support_and_unjudged_convention(dataset):
    for question in dataset.questions:
        assert set(question.relevant_source_ids) == {s for s, g in question.relevance.items() if g >= 2}
        assert not set(question.relevant_source_ids) & set(question.forbidden_source_ids)
        # All literal alternative support must be retained, including overlapping annotations.
        docs = {d.document_id: d for d in dataset.documents}
        for source in dataset.sources:
            if docs[source.document_id].visibility in ALLOWED[question.role]:
                if any(fact in source.text for fact in question.expected_facts):
                    assert question.relevance[source.source_id] == 3
    assert set(g for q in dataset.questions for g in q.relevance.values()) == {0, 1, 2, 3}
    assert sum(len(q.relevance) for q in dataset.questions) < 200 * 180


def test_audit_statistics_match_dataset(dataset, review):
    assert review['categories'] == dict(Counter(q.category for q in dataset.questions))
    assert review['roles'] == dict(Counter(q.role for q in dataset.questions))
    assert review['broken_policy_cross_references'] == []
    assert review['duplicate_canonical_fact_count'] == 0
    assert review['judged_pairs'] == sum(len(q.relevance) for q in dataset.questions)
    assert len(review['annotations']) == 200
    assert all(row['independent_review'] == 'pending' for row in review['annotations'])


def test_changed_role_rejected_by_existing_loader(tmp_path, dataset):
    import shutil
    shutil.copytree(ROOT / 'documents', tmp_path / 'documents')
    payload = dataset.model_dump(mode='json')
    question = next(q for q in payload['questions'] if q['role'] == 'admin' and q['category'] == 'direct_fact')
    question['role'] = 'employee'
    path = tmp_path / 'evaluation_manifest.json'
    path.write_text(json.dumps(payload), encoding='utf-8')
    with pytest.raises(DatasetValidationError, match='inaccessible to role'):
        load_dataset(path)
