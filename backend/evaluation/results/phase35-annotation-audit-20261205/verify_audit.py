"""Independent interval/ranking cross-check and final integrity seal.

Uses reviewer source/chunk links and coordinator memberships rather than the
production evaluator's coverage code. Never reads the mixed-split manifest.
"""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from math import log2, isclose
from pathlib import Path

OUT = Path(__file__).resolve().parent
PACKAGE = OUT.parent / 'phase35-relevance-review-20261205'
EXPECTED = 'f675627431d323a6f2eb6237fe807cd79cad31873c985ae319ddbca489fad0dd'

def load(path):
    return json.loads(path.read_text(encoding='utf-8'))

def lines(path):
    return [json.loads(x) for x in path.read_text(encoding='utf-8').splitlines()]

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def merged(intervals):
    result = []
    for a, b in sorted(intervals):
        if result and a <= result[-1][1]:
            result[-1][1] = max(b, result[-1][1])
        else:
            result.append([a, b])
    return result

def main():
    assert sha(OUT / 'frozen_model_assisted_judgments.jsonl') == EXPECTED
    assert sha(PACKAGE / 'reviewer/model_assisted_20261205/model_assisted_judgments.jsonl') == EXPECTED
    mapping = load(PACKAGE / 'restricted/identity_and_strategy_mapping.json')
    pairs = {x['pair_review_id']: x for x in mapping['pairs']}
    contexts = {x['question_id']: x for x in load(PACKAGE / 'restricted/development_question_context.json')}
    annotations = {x['pair_review_id']: x for x in lines(OUT / 'frozen_model_assisted_judgments.jsonl')}
    originals = {x['pair_review_id']: x for x in load(PACKAGE / 'restricted/existing_labels.json')}
    reviewed = lines(PACKAGE / 'reviewer/blinded_records.jsonl')
    byqid = {pairs[q['source_passages'][0]['pair_review_id']]['question_id']: q for q in reviewed}
    assert len(byqid) == 60 and len(annotations) == 2008
    for pid in annotations:
        m = pairs[pid]; q = byqid[m['question_id']]
        assert annotations[pid]['question_review_id'] == q['question_review_id'] == m['question_review_id']
    # Reconstruct all 900 ranked candidate appearances from neutral pooled chunks.
    ranked = defaultdict(dict)
    for cr, info in mapping['chunks'].items():
        for origin in info['origins']:
            key = (info['question_id'], origin['strategy'])
            rank = origin['original_rank']
            assert rank not in ranked[key]
            ranked[key][rank] = cr
    assert len(ranked) == 180 and sum(len(x) for x in ranked.values()) == 900
    checks = 0
    for strategy in ('vector', 'and', 'or'):
        for label in ('canonical', 'provisional'):
            path = OUT / (f'canonical_{strategy}_reproduced.json' if label == 'canonical' else f'provisional_{strategy}_evaluation.json')
            evaluated = {x['question_id']: x for x in load(path)['per_query']}
            for qid, q in byqid.items():
                assert set(ranked[qid, strategy]) == {1, 2, 3, 4, 5}
                source_grades = contexts[qid]['relevance'] if label == 'canonical' else {pairs[s['pair_review_id']]['source_id']: annotations[s['pair_review_id']]['relevance_grade'] for s in q['source_passages']}
                positives = {sid for sid, grade in source_grades.items() if grade >= 2}
                complete = set(); partial = set(); candidate_grades = {}
                for s in q['source_passages']:
                    sid = pairs[s['pair_review_id']]['source_id']
                    union_intervals = []
                    for rank, cr in ranked[qid, strategy].items():
                        intervals = [[x['overlap_start'], x['overlap_end']] for x in s['chunk_links'] if x['chunk_review_id'] == cr]
                        union_intervals += intervals
                        if merged(intervals) == [[s['source_start'], s['source_end']]] and sid in source_grades:
                            candidate_grades[rank] = max(candidate_grades.get(rank, -1), source_grades[sid])
                    union = merged(union_intervals)
                    if union == [[s['source_start'], s['source_end']]]:
                        complete.add(sid)
                    elif union:
                        partial.add(sid)
                grades = [candidate_grades.get(rank) for rank in range(1, 6)]
                relevant_ranks = [rank for rank, grade in enumerate(grades, 1) if grade is not None and grade >= 2]
                expected = dict(
                    candidate_precision_at_k=len(relevant_ranks)/5,
                    candidate_reciprocal_rank_at_k=(1/relevant_ranks[0] if relevant_ranks else 0) if positives else None,
                    candidate_hit_at_k=int(bool(relevant_ranks)) if positives else None,
                    candidate_dcg_at_k=sum((2**grade-1)/log2(rank+1) for rank, grade in enumerate(grades, 1) if grade is not None),
                    candidate_judged_at_k=sum(g is not None for g in grades)/5,
                    candidate_unjudged_count=sum(g is None for g in grades),
                    known_relevant_source_recall=len(complete & positives)/len(positives) if positives else None,
                    complete_relevant_sources=len(complete & positives), partial_relevant_sources=len(partial & positives))
                if contexts[qid]['answerability'] == 'unanswerable':
                    expected = {k: v if k in ('candidate_judged_at_k', 'candidate_unjudged_count') else None for k, v in expected.items()}
                actual = evaluated[qid]
                assert set(actual['evaluation']['complete_relevant_sources']) == complete & positives
                assert set(actual['evaluation']['partial_relevant_sources']) == partial & positives
                assert actual['evaluation']['known_relevant_sources'] == len(positives)
                for metric, value in expected.items():
                    got = actual['metrics'][metric]
                    assert (got is None and value is None) or (got is not None and value is not None and isclose(got, value, abs_tol=1e-12)), (label, strategy, qid, metric, got, value)
                    checks += 1
    queue = lines(OUT / 'human_adjudication_queue.jsonl')
    queue_ids = {x['pair_review_id'] for x in queue}
    assert len(queue) == len(queue_ids) == 208
    assert all(x['human_grade'] is None and x['human_reviewer'] is None and x['review_status'] == 'pending_human_adjudication' for x in queue)
    disagreement_ids = {pid for pid, o in originals.items() if o['previously_judged'] and o['existing_grade'] != annotations[pid]['relevance_grade']}
    assert len(disagreement_ids) == 4 and disagreement_ids <= queue_ids
    new_ids = {pid for pid, o in originals.items() if annotations[pid]['relevance_grade'] >= 2 and (o['existing_grade'] is None or o['existing_grade'] < 2)}
    assert len(new_ids) == 38 and new_ids <= queue_ids
    assert {x['pair_review_id'] for x in lines(OUT / 'comparative_annotation_influence.jsonl')} <= queue_ids
    assert {x['pair_review_id'] for x in load(OUT / 'named_catalog_architecture_cases.json')} <= queue_ids
    sampling = load(OUT / 'sampling_selection.json')
    protocol = load(OUT / 'human_review_sampling_protocol.json')
    assert sha(OUT / 'human_review_sampling_protocol.json') == sampling['protocol_sha256']
    targeted = {x['pair_review_id'] for x in queue if 'deterministic_stratified_random_sample' not in x['reasons']}
    assert len(targeted) == 171
    strata = defaultdict(list)
    for pid in set(annotations)-targeted:
        qid = pairs[pid]['question_id']; role = byqid[qid]['question_role']; grade = annotations[pid]['relevance_grade']
        digest = hashlib.sha256((protocol['sampling_seed']+'\0'+pid).encode()).hexdigest()
        strata[grade, role].append((digest, pid))
    independently_selected = {pid for population in strata.values() for _, pid in sorted(population)[:5]}
    sample_ids = {x['pair_review_id'] for x in sampling['sample']}
    assert independently_selected == sample_ids and len(sample_ids) == 37 and not sample_ids & targeted
    assert sample_ids | targeted == queue_ids
    spot = load(OUT / 'post_selection_model_spot_check.json')
    assert {x['pair_review_id'] for x in spot['observations']} == sample_ids
    assert spot['grades_changed'] == spot['human_approvals'] == 0
    preserved = load(OUT / 'input_preservation_before.json')
    assert all(sha(Path(name)) == digest for name, digest in preserved.items())
    output = dict(status='PASS', independently_recomputed_query_evaluations=360, independent_metric_cell_checks=checks,
        strategy_candidate_appearances=900, canonical_original_evaluations_reproduced=180,
        unique_queue_pairs=208, complete_disagreement_and_new_positive_queue=True, deterministic_sample_reproduced=True,
        original_inputs_unchanged=len(preserved), frozen_annotation_sha256=EXPECTED, human_approvals=0,
        verification_scope='Independent interval/ranking arithmetic and file integrity only; no independent human grade validation.',
        verified_at_utc=datetime.now(timezone.utc).isoformat())
    (OUT / 'audit_verification.json').write_text(json.dumps(output, indent=2)+'\n', encoding='utf-8')
    # Seal all audit files except the self-referential digest list and bytecode.
    files = sorted(p for p in OUT.iterdir() if p.is_file() and p.name != 'AUDIT_SHA256SUMS.txt')
    (OUT / 'AUDIT_SHA256SUMS.txt').write_text(''.join(f'{sha(path)}  {path.name}\n' for path in files), encoding='utf-8')
    print(json.dumps(output, indent=2))

if __name__ == '__main__':
    main()
