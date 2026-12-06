"""Offline, development-only audit adapter; never loads the mixed-split manifest.

Reuses the existing source-aware evaluator, mapping verifier, ranking arithmetic
and macro aggregator. No provider, database, retrieval, or dataset-write imports.
"""
from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import datetime, timezone
import csv
import hashlib
import itertools
import json
from pathlib import Path
import sys
from types import SimpleNamespace

OUT = Path(__file__).resolve().parent
BASE = OUT.parent
PACKAGE = BASE / 'phase35-relevance-review-20261205'
REVIEWER = PACKAGE / 'reviewer'
RESTRICTED = PACKAGE / 'restricted'
BACKEND = OUT.parents[2]
sys.path.insert(0, str(BACKEND))
sys.dont_write_bytecode = True
from app.services.benchmark_dataset import SourceDocument, SourcePassageAnnotation, EvaluationQuestion
from app.services.benchmark_mapping import normalized, align
from app.services.benchmark_reporting import _verified_row, aggregate
from app.services.benchmark_retrieval_evaluator import evaluate_query, _coverage, VISIBILITY

STRATEGIES = {'vector': 'Simple RAG', 'and': 'Hybrid AND', 'or': 'Hybrid OR'}
QUALITY = ['known_relevant_source_recall', 'candidate_precision_at_k', 'candidate_reciprocal_rank_at_k', 'candidate_hit_at_k', 'candidate_dcg_at_k']
COMPARE = QUALITY + ['candidate_judged_at_k', 'complete_relevant_sources']
AUDIT_METRICS = COMPARE + ['partial_relevant_sources']
FROZEN_HASH = 'f675627431d323a6f2eb6237fe807cd79cad31873c985ae319ddbca489fad0dd'
SAMPLING_HASH = '1fb648a270147691d1516f04c071bce0fef083241b6743ea1f90652d2624ecad'

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)

def load(path):
    return json.loads(path.read_text(encoding='utf-8'))

def jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]

def save(name, value):
    (OUT / name).write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')

def save_lines(name, values):
    (OUT / name).write_text(''.join(json.dumps(v, ensure_ascii=False) + '\n' for v in values), encoding='utf-8')

def save_csv(name, values, fields):
    with (OUT / name).open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fields, extrasaction='ignore')
        writer.writeheader()
        for value in values:
            writer.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for k, v in value.items() if k in fields})

def numeric_equal(left, right):
    if left is None or right is None:
        return left is right
    return abs(left-right) <= 1e-12

def recursive_equal(left, right):
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(recursive_equal(left[k], right[k]) for k in left)
    if isinstance(left, (tuple, list)) and isinstance(right, (tuple, list)):
        return len(left) == len(right) and all(recursive_equal(a, b) for a, b in zip(left, right))
    if type(left) in (int, float) and type(right) in (int, float):
        return numeric_equal(left, right)
    return left == right

def metrics_from(evaluation, answerability):
    candidate = evaluation['candidate_metrics'] or {}
    metrics = {'candidate_'+name: candidate.get(name) for name in (
        'precision_at_k', 'judged_precision_at_k', 'recall_at_k', 'reciprocal_rank_at_k', 'hit_at_k', 'dcg_at_k', 'ndcg_at_k', 'judged_at_k', 'unjudged_count')}
    metrics.update(known_relevant_source_recall=evaluation['known_relevant_recall_at_k'],
        essential_source_coverage=evaluation['essential_source_coverage'], fact_coverage=evaluation['fact_coverage'],
        complete_relevant_sources=len(evaluation['complete_relevant_sources']), partial_relevant_sources=len(evaluation['partial_relevant_sources']),
        supplied_complete_sources=None, supplied_partial_sources=None)
    if answerability == 'unanswerable':
        metrics = {k: v if k in ('candidate_judged_at_k', 'candidate_unjudged_count') else None for k, v in metrics.items()}
    if evaluation['unverifiable_retrieved'] or evaluation['unverifiable_supplied']:
        metrics = {k: None for k in metrics}
    return metrics

def question_view(original, grades):
    # Deliberately not a new canonical DatasetManifest. Useful contextual positives
    # on an originally unanswerable question do not change its answerability.
    return SimpleNamespace(**(original.model_dump() | {'relevance': grades, 'relevant_source_ids': sorted(s for s, g in grades.items() if g >= 2)}))

def evaluate(q, row, docs, sources):
    ev = asdict(evaluate_query(question=q, row=row, documents=docs, sources=sources, k=5))
    assert ev['security_status'] == 'verified_safe'
    assert not ev['forbidden_retrieved'] and not ev['inaccessible_retrieved'] and not ev['unverifiable_retrieved']
    return dict(question_id=q.question_id, repetition=row['repetition'], status=row['status'], split='development', category=q.category,
        role=q.role, answerability=q.answerability, mode='retrieval_only', strategy=row['strategy_id'],
        metrics=metrics_from(ev, q.answerability), evaluation=ev, latency_ns=row.get('latency_ns', {}), failure_class=None)

def wtl(left_rows, right_rows):
    """Left relative to right; undefined pairs excluded, never imputed as ties."""
    result = {}
    for metric in COMPARE:
        counts = Counter()
        detail = []
        for qid in sorted(left_rows):
            a, b = left_rows[qid]['metrics'][metric], right_rows[qid]['metrics'][metric]
            outcome = 'excluded_undefined' if a is None or b is None else 'tie' if numeric_equal(a, b) else 'win' if a > b else 'loss'
            counts[outcome] += 1
            detail.append(dict(question_id=qid, left=a, right=b, outcome=outcome))
        result[metric] = dict(counts={key: counts[key] for key in ('win', 'tie', 'loss', 'excluded_undefined')}, per_question=detail)
    return result

def main():
    assert load(OUT / 'annotation_validation.json')['status'] == 'PASS'
    assert sha(OUT / 'frozen_model_assisted_judgments.jsonl') == FROZEN_HASH
    assert sha(OUT / 'human_review_sampling_protocol.json') == SAMPLING_HASH
    protocol = load(OUT / 'human_review_sampling_protocol.json')
    package_manifest = load(PACKAGE / 'PACKAGE_MANIFEST.json')
    reviewer_manifest = load(REVIEWER / 'manifest.json')
    input_paths = []
    for name, digest in package_manifest['files'].items():
        if name.startswith('restricted/') or name.startswith('reviewer/'):
            path = PACKAGE / name
            assert sha(path) == digest, name
            input_paths.append(path)
    # Preserve all annotation files as received, including the original script.
    for path in (REVIEWER / 'model_assisted_20261205').iterdir():
        if path.is_file():
            input_paths.append(path)
    input_paths += [PACKAGE / 'PACKAGE_MANIFEST.json', OUT / 'frozen_model_assisted_judgments.jsonl', OUT / 'human_review_sampling_protocol.json']
    mapping = load(RESTRICTED / 'identity_and_strategy_mapping.json')
    pair_map = {x['pair_review_id']: x for x in mapping['pairs']}
    old = {x['pair_review_id']: x for x in load(RESTRICTED / 'existing_labels.json')}
    annotations = {x['pair_review_id']: x for x in jsonl(OUT / 'frozen_model_assisted_judgments.jsonl')}
    context = {x['question_id']: x for x in load(RESTRICTED / 'development_question_context.json')}
    blinded = jsonl(REVIEWER / 'blinded_records.jsonl')
    question_by_review = {q['question_review_id']: q for q in blinded}
    question_map = {}
    pair_sources = {}
    source_data = {}
    doc_data = {}
    for q in blinded:
        for s in q['source_passages']:
            pid = s['pair_review_id']; m = pair_map[pid]
            assert m['question_review_id'] == q['question_review_id'] and m['source_review_id'] == s['source_review_id']
            assert m['document_version'] == s['document_version'] and m['normalized_source_bounds'] == [s['source_start'], s['source_end']]
            question_map[m['question_id']] = q
            pair_sources[pid] = s
            assert m['source_id'] not in source_data or source_data[m['source_id']]['source_text'] == s['source_text']
            source_data[m['source_id']] = s | {'document_id': m['document_id'], 'source_id': m['source_id']}
            doc_data[m['document_id']] = s
            assert s['document_classification'] in VISIBILITY[q['question_role']]
            assert m['source_id'] not in context[m['question_id']]['forbidden_source_ids']
    assert len(question_map) == len(context) == 60
    assert set(old) == set(annotations) == set(pair_map) == set(pair_sources)
    stable_pool = [[m['question_id'], m['source_id'], m['document_id'], m['document_version'], *m['normalized_source_bounds']] for m in pair_map.values()]
    composite = dict(dataset_fingerprint=reviewer_manifest['dataset_fingerprint'], source_pairs=sorted(stable_pool),
        question_chunk_pairs=sorted([[v['question_id'], v['stable_chunk_identity']] for v in mapping['chunks'].values()]),
        question_text_sha256=sorted([[qid, hashlib.sha256(q['question_text'].encode()).hexdigest()] for qid, q in question_map.items()]))
    pool_fingerprint = hashlib.sha256(canonical(composite).encode()).hexdigest()
    assert pool_fingerprint == reviewer_manifest['review_pool_fingerprint'] == package_manifest['review_pool_fingerprint']
    originals = {}
    overlay = defaultdict(dict)
    for qid, ctx in context.items():
        q = question_map[qid]
        assert ctx['question_review_id'] == q['question_review_id']
        originals[qid] = EvaluationQuestion(question_id=qid, text=q['question_text'], category=ctx['category'], split='development', role=q['question_role'],
            answerability=ctx['answerability'], expected_answer=ctx['expected_answer'], expected_facts=ctx['expected_facts'], relevant_source_ids=ctx['relevant_source_ids'],
            forbidden_source_ids=ctx['forbidden_source_ids'], relevance=ctx['relevance'], rubric=ctx['rubric'])
    for pid, m in pair_map.items():
        overlay[m['question_id']][m['source_id']] = annotations[pid]['relevance_grade']
        assert old[pid]['existing_grade'] == originals[m['question_id']].relevance.get(m['source_id'])
        assert old[pid]['previously_judged'] == (m['source_id'] in originals[m['question_id']].relevance)
    views = {qid: question_view(originals[qid], overlay[qid]) for qid in originals}

    comparisons = []
    new = []
    downgraded = []
    cm = [[0]*4 for _ in range(4)]
    binary = [[0]*2 for _ in range(2)]
    for pid, original in old.items():
        m = pair_map[pid]; grade = annotations[pid]['relevance_grade']; previous = original['existing_grade']
        row = m | {'original_grade': previous, 'model_grade': grade, 'model_rationale': annotations[pid]['rationale'], 'supporting_quote': annotations[pid]['supporting_quote']}
        if original['previously_judged']:
            comparisons.append(row)
            cm[previous][grade] += 1
            binary[int(previous >= 2)][int(grade >= 2)] += 1
        if grade >= 2 and (previous is None or previous < 2):
            new.append(row | {'discovery_type': 'previously_unjudged' if previous is None else 'previously_nonrelevant'})
        if previous is not None and previous >= 2 and grade < 2:
            downgraded.append(row)
    assert len(comparisons) == 76
    disagreements = [x for x in comparisons if x['original_grade'] != x['model_grade']]
    def kappa(power):
        n = 76
        observed = sum(cm[i][j] * abs(i-j)**power for i in range(4) for j in range(4))/n
        expected = sum(sum(cm[i])*sum(cm[k][j] for k in range(4))*abs(i-j)**power for i in range(4) for j in range(4))/(n*n)
        return None if expected == 0 else 1-observed/expected
    agreement = dict(compared_pairs=76, exact_agreement=76-len(disagreements), disagreements=len(disagreements), exact_agreement_fraction=(76-len(disagreements))/76,
        confusion_matrix_rows_original_columns_model=cm, grade_axis=[0, 1, 2, 3], relevant_threshold=2,
        binary_matrix_rows_original_columns_model=binary, binary_axis=['nonrelevant', 'relevant'], binary_agreement=binary[0][0]+binary[1][1],
        binary_disagreement=binary[0][1]+binary[1][0], linear_weighted_cohens_kappa=kappa(1), quadratic_weighted_cohens_kappa=kappa(2),
        kappa_definition='1 - observed weighted disagreement / expected disagreement from grade marginals; weights |original-model|^p / 3^p, p=1 or 2, over only 76 shared graded pairs.',
        kappa_limitation='Agreement with sparse, highly grade-3-skewed original labels; neither independent human reliability nor correctness. No interval or significance claim.',
        newly_relevant_pairs=len(new), newly_relevant_previously_unjudged=sum(x['original_grade'] is None for x in new),
        newly_relevant_previously_nonrelevant=sum(x['original_grade'] is not None for x in new), new_distinct_source_ids=len({x['source_id'] for x in new}),
        original_relevant_downgraded=downgraded, disagreements_detail=disagreements)
    save('judgment_agreement.json', agreement)
    save_lines('original_76_judgments_preserved.jsonl', comparisons)
    save_lines('all_2008_original_model_comparison.jsonl', [m | {'original_grade': old[pid]['existing_grade'], 'model_grade': annotations[pid]['relevance_grade'], 'previously_judged': old[pid]['previously_judged']} for pid, m in sorted(pair_map.items())])
    save_lines('newly_relevant_sources.jsonl', new)
    save_csv('newly_relevant_sources.csv', new, ['question_id', 'question_review_id', 'pair_review_id', 'source_id', 'source_review_id', 'original_grade', 'model_grade', 'discovery_type', 'model_rationale', 'supporting_quote'])

    raw_runs = {}; canonical_reports = {}
    for strategy in STRATEGIES:
        run_path = BASE / f'phase35-threeway-{strategy}-20261205' / 'run.json'
        ev_path = BASE / f'phase35-threeway-{strategy}-20261205-evaluation' / 'evaluation.json'
        input_paths += [run_path, ev_path]
        assert sha(run_path) == package_manifest['artifact_sha256'][strategy]
        raw_runs[strategy] = load(run_path); canonical_reports[strategy] = load(ev_path)
        raw = raw_runs[strategy]; cfg = raw['configuration']; report = canonical_reports[strategy]
        assert raw['artifact_schema_version'] == 2 and raw['chunk_hash_convention'] == 'sha256-exact-utf8-no-normalization'
        assert cfg['split'] == 'development' and cfg['top_k'] == 5 and cfg['repetitions'] == 1 and cfg['mode'] == 'retrieval_only'
        assert set(cfg['selected_question_ids']) == set(originals)
        assert len(raw['results']) == 60 and all(r['split'] == 'development' and r['question_id'] in originals for r in raw['results'])
        assert hashlib.sha256(canonical(cfg).encode()).hexdigest() == raw['configuration_fingerprint']
        assert raw['dataset_fingerprint'] == report['dataset_fingerprint'] == reviewer_manifest['dataset_fingerprint']
        assert report['raw_artifact_sha256'] == sha(run_path)
        for filename, digest in report['evaluator_code_sha256'].items():
            code = BACKEND / 'app/services' / filename
            assert sha(code) == digest, f'Existing metric implementation changed: {filename}'
            input_paths.append(code)
    first = raw_runs['vector']
    dataset_root = BACKEND / 'evaluation/datasets/enterprise_v1'
    docs = []
    for did, info in doc_data.items():
        path = dataset_root / f'documents/{did}.txt'
        input_paths.append(path)
        assert sha(path) == info['document_content_sha256'] == first['source_file_checksums'][f'documents/{did}.txt']
        docs.append(SourceDocument(document_id=did, title=info['document_title'], inline_content=path.read_text(encoding='utf-8-sig'),
            format='txt', version=info['document_version'], visibility=info['document_classification'], content_sha256=sha(path)))
    sources = [SourcePassageAnnotation(source_id=sid, document_id=s['document_id'], document_version=s['document_version'], text=s['source_text'], location=s['source_location'], provenance='synthetic') for sid, s in source_data.items()]
    doc_by_id = {d.document_id: d for d in docs}
    for sid, s in source_data.items():
        alignment = align(normalized(doc_by_id[s['document_id']].inline_content), s['source_text'])
        assert alignment.status == 'mapped' and (alignment.start, alignment.end) == (s['source_start'], s['source_end'])
    dataset_view = SimpleNamespace(documents=docs, sources=sources)
    # Preserve caches/snapshots by byte hashing only; never connect to SQLite.
    preserved = load(RESTRICTED / 'preserved_inputs.json')
    for name, digest in preserved.items():
        path = Path(name)
        if path.name == 'evaluation_manifest.json':
            continue  # Mixed-split question manifest stays unopened, including no hash read.
        assert sha(path) == digest
        input_paths.append(path)
    for name in ('benchmark_mapping.py', 'benchmark_dataset.py'):
        input_paths.append(BACKEND / 'app/services' / name)
    input_hashes = {str(p): sha(p) for p in sorted(set(input_paths))}
    save('input_preservation_before.json', input_hashes)

    evaluated = {'canonical': {}, 'provisional': {}}
    verified_rows = {}; source_coverage = {}; candidate_max_grades = {}
    corpus_checks = []
    for strategy, raw in raw_runs.items():
        assert raw['source_file_checksums'] == first['source_file_checksums']
        verified_rows[strategy] = {}
        evaluated['canonical'][strategy] = {}; evaluated['provisional'][strategy] = {}
        original_rows = {x['question_id']: x for x in canonical_reports[strategy]['per_query']}
        for row in raw['results']:
            qid = row['question_id']; q = originals[qid]
            assert row['status'] == 'success' and row['role'] == q.role and row['category'] == q.category
            assert row['repetition'] == 1 and len(row['retrieved_evidence']) == 5
            assert row['outcome'] == 'retrieved' and not row.get('supplied_evidence')
            verified = _verified_row(row, raw['corpus']['mapping'], dataset_view, dataset_root / 'UNOPENED_MANIFEST.json', schema_version=2)
            # Failure here stops evaluation instead of silently discarding bad evidence.
            assert verified['retrieved_evidence'] == row['retrieved_evidence']
            verified_rows[strategy][qid] = verified
            for candidate in verified['retrieved_evidence']:
                assert len(candidate['passages']) == 1
                passage = candidate['passages'][0]; mapping_row = passage['mapping']
                key = [mapping_row['dataset_document_id'], mapping_row['dataset_version'], mapping_row['ordinal'], mapping_row['chunk_text_sha256']]
                found = [(cr, v) for cr, v in mapping['chunks'].items() if v['question_id'] == qid and v['stable_chunk_identity'] == key]
                assert len(found) == 1
                cr, membership = found[0]
                assert any(v['strategy'] == strategy and v['original_rank'] == candidate['rank'] and v['score'] == candidate['score'] for v in membership['origins'])
                chunk = next(c for c in question_map[qid]['pooled_chunks'] if c['chunk_review_id'] == cr)
                assert chunk['chunk_text'] == mapping_row['chunk_text'] and chunk['chunk_text_sha256'] == mapping_row['chunk_text_sha256']
            for label, question in [('canonical', q), ('provisional', views[qid])]:
                result = evaluate(question, verified, docs, sources)
                evaluated[label][strategy][qid] = result
                if label == 'canonical':
                    assert recursive_equal(result['metrics'], original_rows[qid]['metrics']), (strategy, qid, 'canonical metrics differ')
                    assert recursive_equal(result['evaluation'], original_rows[qid]['evaluation']), (strategy, qid, 'canonical evaluation differs')
            provenance = {s.source_id: (s.document_id, s.document_version) for s in sources}
            for pid, m in pair_map.items():
                if m['question_id'] != qid:
                    continue
                sid = m['source_id']; complete, partial, unknown = _coverage(verified['retrieved_evidence'], {sid}, provenance)
                assert not unknown
                ranks = []
                for candidate in verified['retrieved_evidence']:
                    c, _, _ = _coverage([candidate], {sid}, provenance)
                    if sid in c:
                        ranks.append(candidate['rank'])
                source_coverage[pid, strategy] = dict(status='complete' if sid in complete else 'partial' if sid in partial else 'none', first_complete_rank=min(ranks) if ranks else None, complete_candidate_ranks=ranks)
        macro = aggregate(list(evaluated['canonical'][strategy].values()))
        assert recursive_equal(macro, canonical_reports[strategy]['aggregate']), strategy
        corpus_checks.append(dict(strategy=strategy, canonical_per_query_reproduced=60, canonical_aggregate_reproduced=True, verified_candidate_appearances=300))
        provisional = dict(status='exploratory_model_assisted_pending_human_adjudication', strategy=STRATEGIES[strategy], base_run_id=raw['run_id'],
            base_run_sha256=package_manifest['artifact_sha256'][strategy], base_dataset_fingerprint=raw['dataset_fingerprint'],
            model_annotation_sha256=FROZEN_HASH, review_pool_fingerprint=pool_fingerprint,
            adapter='Development-only in-memory question overlay; no dataset manifest or raw-artifact fingerprint rewritten. Uses existing evaluate_query, _verified_row, ranking_metrics and aggregate unchanged.',
            answerability_policy='Preserve original answerability flags. Exclude ordinary relevance metrics on the same ten unanswerable questions; retain their judgment-coverage diagnostics.',
            metric_configuration=canonical_reports[strategy]['metric_configuration'], evaluator_code_sha256=canonical_reports[strategy]['evaluator_code_sha256'],
            per_query=list(evaluated['provisional'][strategy].values()), aggregate=aggregate(list(evaluated['provisional'][strategy].values())))
        save(f'provisional_{strategy}_evaluation.json', provisional)
        save(f'canonical_{strategy}_reproduced.json', {'aggregate': macro, 'per_query': list(evaluated['canonical'][strategy].values())})

    pairwise = {}
    for label, strategies in evaluated.items():
        pairwise[label] = {f'{a}_versus_{b}': wtl(strategies[a], strategies[b]) for a, b in [('and', 'vector'), ('or', 'vector'), ('or', 'and')]}
    within = {st: wtl(evaluated['provisional'][st], evaluated['canonical'][st]) for st in STRATEGIES}
    save('question_level_wins_ties_losses.json', {'direction': 'Left/provisional relative to right/canonical; higher is better. Complete-source counts are descriptive. Undefined pairs excluded.', 'between_strategies': pairwise, 'provisional_versus_canonical': within})
    aggregates = {}; metric_differences = []
    for st in STRATEGIES:
        before = aggregate(list(evaluated['canonical'][st].values())); after = aggregate(list(evaluated['provisional'][st].values()))
        aggregates[st] = dict(strategy=STRATEGIES[st], canonical=before, provisional=after)
        for metric in before['metrics']:
            a, b = before['metrics'][metric], after['metrics'][metric]
            metric_differences.append(dict(strategy=STRATEGIES[st], strategy_key=st, metric=metric, original=a['mean'], provisional=b['mean'],
                delta=None if a['mean'] is None or b['mean'] is None else b['mean']-a['mean'], original_question_denominator=a['contributing_questions'],
                provisional_question_denominator=b['contributing_questions'], original_undefined=a['undefined_executions'], provisional_undefined=b['undefined_executions']))
    save_csv('original_versus_provisional_metrics.csv', metric_differences, list(metric_differences[0]))
    save('threeway_metrics.json', aggregates)

    coverage_summary = {}
    for label, strategies in evaluated.items():
        coverage_summary[label] = {}
        for st, qrows in strategies.items():
            ordinary = [r for r in qrows.values() if r['answerability'] != 'unanswerable']
            evs = [r['evaluation'] for r in ordinary]
            coverage_summary[label][st] = dict(scored_questions=len(ordinary), known_relevant_pairs=sum(r['known_relevant_sources'] for r in evs),
                completely_covered_pairs=sum(len(r['complete_relevant_sources']) for r in evs), partially_covered_pairs=sum(len(r['partial_relevant_sources']) for r in evs),
                absent_pairs=sum(r['known_relevant_sources']-len(r['complete_relevant_sources'])-len(r['partial_relevant_sources']) for r in evs),
                source_recall_micro_diagnostic=sum(len(r['complete_relevant_sources']) for r in evs)/sum(r['known_relevant_sources'] for r in evs),
                source_recall_reporting='Official metric is question macro; this pooled ratio is separately labeled diagnostic.')
    save('source_coverage_summary.json', coverage_summary)
    no_answer_positives = [dict(question_id=qid, question_review_id=question_map[qid]['question_review_id'], relevant_sources=views[qid].relevant_source_ids,
        interpretation='Useful context marked relevant does not establish a full answer. Original unanswerable status retained; ordinary metrics remain excluded; canonical dataset schema cannot represent these positives without an explicit adjudicated revision.') for qid in views if originals[qid].answerability == 'unanswerable' and views[qid].relevant_source_ids]
    denominator_report = dict(original_graded_pairs=76, provisional_graded_pairs=2008, original_unjudged_pool_pairs=1932, provisional_unjudged_pool_pairs=0,
        original_relevant_pairs=sum(g>=2 for q in originals.values() for g in q.relevance.values()), provisional_relevant_pairs=sum(g>=2 for grades in overlay.values() for g in grades.values()),
        original_scored_questions=50, provisional_scored_questions=50, judgment_coverage_questions=60, unchanged_k=5,
        original_candidate_precision_budget=250, provisional_candidate_precision_budget=250, all_question_judgment_coverage_budget=300,
        unanswerable_questions_with_provisional_positives=no_answer_positives,
        candidate_metrics='Candidate grade is max grade among completely covered judged sources in that candidate. Candidate DCG includes grade-1 gains. Partial coverage never earns complete-source credit.',
        source_coverage=coverage_summary, all_metric_denominators=metric_differences)
    save('metric_denominators_and_exclusions.json', denominator_report)

    # Construct the preregistered targeted queue before deterministic random sampling.
    reasons = defaultdict(set)
    for row in disagreements:
        reasons[row['pair_review_id']].add('original_model_disagreement')
    for row in new:
        reasons[row['pair_review_id']].add('new_relevant_denominator')
    for row in downgraded:
        reasons[row['pair_review_id']].add('original_relevant_downgraded')
    caveats = []
    for qid, question in question_map.items():
        pids = sorted(pid for pid, m in pair_map.items() if m['question_id'] == qid)
        issue = next((annotations[pid]['question_issue'] for pid in pids if annotations[pid]['question_issue']), None)
        if issue:
            selected = [pid for pid in pids if annotations[pid]['relevance_grade'] > 0] or [pids[0]]
            caveats.append(dict(question_id=qid, question_review_id=question['question_review_id'], question_text=question['question_text'], question_role=question['question_role'], original_answerability=originals[qid].answerability, caveat=issue, entry_pair_ids=selected))
            for pid in selected:
                reasons[pid].add('question_interpretation_caveat')
        if originals[qid].category == 'permission_sensitive':
            selected = [pid for pid in pids if annotations[pid]['relevance_grade'] > 0] or [pids[0]]
            for pid in selected:
                reasons[pid].add('authorization_sensitive_verification')
    for entry in no_answer_positives:
        for pid, m in pair_map.items():
            if m['question_id'] == entry['question_id'] and annotations[pid]['relevance_grade'] >= 2:
                reasons[pid].add('unanswerable_positive_overlay_schema_concern')
    comparative_effects = []
    for pid, m in sorted(pair_map.items()):
        qid, sid = m['question_id'], m['source_id']
        without = dict(overlay[qid]); without.pop(sid)
        qview = question_view(originals[qid], without)
        counterfactual = {st: evaluate(qview, verified_rows[st][qid], docs, sources) for st in STRATEGIES}
        effects = []
        for a, b in [('and', 'vector'), ('or', 'vector'), ('or', 'and')]:
            for metric in AUDIT_METRICS:
                av, bv = evaluated['provisional'][a][qid]['metrics'][metric], evaluated['provisional'][b][qid]['metrics'][metric]
                ac, bc = counterfactual[a]['metrics'][metric], counterfactual[b]['metrics'][metric]
                if None in (av, bv, ac, bc):
                    continue
                if not numeric_equal(av-bv, ac-bc):
                    effects.append(dict(comparison=f'{a}_versus_{b}', metric=metric, provisional_difference=av-bv, difference_if_pair_unjudged=ac-bc))
        if effects:
            reasons[pid].add('actual_between_strategy_metric_influence')
            comparative_effects.append(dict(pair_review_id=pid, question_id=qid, source_id=sid, model_grade=annotations[pid]['relevance_grade'], effects=effects))
    save_lines('comparative_annotation_influence.jsonl', comparative_effects)
    named_cases = []
    for pid, m in pair_map.items():
        if m['source_id'] not in ('catalog-s05', 'architecture-s01'):
            continue
        cov = {st: source_coverage[pid, st] for st in STRATEGIES}
        qid = m['question_id']
        if len({canonical(value) for value in cov.values()}) > 1:
            reason = 'catalog_s05_gain_verification' if m['source_id'] == 'catalog-s05' else 'architecture_s01_regression_verification'
            # Explicitly retain known-positive cases and any model-positive cases.
            if old[pid]['existing_grade'] is not None and old[pid]['existing_grade'] >= 2 or annotations[pid]['relevance_grade'] >= 2:
                reasons[pid].add(reason)
                named_cases.append(dict(pair_review_id=pid, question_id=qid, source_id=m['source_id'], original_grade=old[pid]['existing_grade'], model_grade=annotations[pid]['relevance_grade'], coverage=cov, review_reason=reason))
    save('named_catalog_architecture_cases.json', named_cases)
    targeted_ids = set(reasons)
    strata = defaultdict(list)
    for pid in sorted(set(annotations)-targeted_ids):
        qid = pair_map[pid]['question_id']; grade = annotations[pid]['relevance_grade']; role = originals[qid].role
        digest = hashlib.sha256((protocol['sampling_seed']+'\0'+pid).encode()).hexdigest()
        strata[grade, role].append((digest, pid))
    sample = []; stratum_report = []
    for (grade, role), population in sorted(strata.items()):
        ordered = sorted(population)
        chosen = ordered[:5]
        stratum_report.append(dict(model_grade=grade, question_role=role, eligible_population=len(population), selected=len(chosen), inclusion_probability=len(chosen)/len(population)))
        for digest, pid in chosen:
            reasons[pid].add('deterministic_stratified_random_sample')
            sample.append(dict(pair_review_id=pid, model_grade=grade, question_role=role, selection_digest=digest, stratum_population=len(population), inclusion_probability=len(chosen)/len(population)))
    sample_report = dict(protocol_sha256=SAMPLING_HASH, annotation_sha256=FROZEN_HASH, targeted_pair_count=len(targeted_ids), remaining_population=2008-len(targeted_ids), sample_count=len(sample), strata=stratum_report, sample=sample, correctness_inspection='No correctness-based replacement, label change or acceptance performed.')
    save('sampling_selection.json', sample_report)
    save('question_interpretation_review.json', sorted(caveats, key=lambda x: x['question_id']))
    queue = []
    for pid in sorted(reasons, key=lambda p: (pair_map[p]['question_id'], pair_map[p]['source_id'], p)):
        m = pair_map[pid]; qid = m['question_id']; q = originals[qid]; s = pair_sources[pid]; a = annotations[pid]
        # Question context includes all assigned passages in the companion file,
        # allowing zero-only cases to be checked without assuming absence.
        queue.append(dict(queue_id=f'H-{len(queue)+1:04d}', review_status='pending_human_adjudication', human_grade=None, human_rationale=None, human_reviewer=None,
            pair_review_id=pid, question_review_id=m['question_review_id'], source_review_id=m['source_review_id'], question_id=qid, source_id=m['source_id'],
            question_text=q.text, question_role=q.role, original_category=q.category, original_answerability=q.answerability,
            source_document_id=m['document_id'], source_title=s['document_title'], source_version=s['document_version'], source_classification=s['document_classification'],
            source_location=s['source_location'], normalized_source_bounds=m['normalized_source_bounds'], source_passage=s['source_text'],
            original_grade=old[pid]['existing_grade'], model_grade=a['relevance_grade'], model_quote=a['supporting_quote'], model_rationale=a['rationale'],
            question_issue=a['question_issue'], access_finding=a['access_finding'], reasons=sorted(reasons[pid]),
            per_strategy_source_coverage={st: source_coverage[pid, st] for st in STRATEGIES},
            provenance='Frozen model-assisted annotation; original labels retained as comparison, neither set automatically accepted.'))
    assert len(queue) == len(set(row['pair_review_id'] for row in queue))
    assert all(row['human_grade'] is None and row['review_status'] == 'pending_human_adjudication' for row in queue)
    save_lines('human_adjudication_queue.jsonl', queue)
    save_csv('human_adjudication_queue.csv', queue, ['queue_id', 'question_id', 'source_id', 'pair_review_id', 'question_role', 'source_classification', 'original_grade', 'model_grade', 'reasons', 'question_text', 'model_quote', 'model_rationale', 'question_issue', 'source_passage', 'human_grade', 'human_rationale', 'human_reviewer', 'review_status'])
    selected_questions = {row['question_id'] for row in queue}
    save_lines('human_review_question_context.jsonl', [dict(question_id=qid, original_development_context=context[qid], reviewer_context=question_map[qid]) for qid in sorted(selected_questions)])
    queue_summary = dict(unique_pairs=len(queue), targeted_pairs=len(targeted_ids), random_sample_pairs=len(sample), unique_questions=len(selected_questions),
        reason_counts=dict(Counter(reason for row in queue for reason in row['reasons'])), actual_authorization_violations=0,
        authorization_sensitive_queue_is_precautionary=True, question_caveats=len(caveats), comparative_influence_pairs=len(comparative_effects),
        named_case_pairs=len(named_cases), estimated_hours_low=(len(queue)+2*len(selected_questions)+30)/60,
        estimated_hours_high=(3*len(queue)+5*len(selected_questions)+60)/60,
        workload_basis=protocol['workload_assumption'], human_approved=0, random_sampling_protocol_sha256=SAMPLING_HASH)
    save('human_queue_summary.json', queue_summary)
    # Summarize denominator and comparison effects without inferring a preferred configuration.
    report = dict(status='COMPLETE_EXPLORATORY_AUDIT_PENDING_HUMAN_ADJUDICATION', annotation_validation='PASS', annotation_sha256=FROZEN_HASH,
        base_dataset_fingerprint=reviewer_manifest['dataset_fingerprint'], recomputed_review_pool_fingerprint=pool_fingerprint,
        original_model_agreement=agreement, metrics=aggregates, source_coverage=coverage_summary,
        question_level_comparison_counts={label: {pair: {metric: result['counts'] for metric, result in values.items()} for pair, values in pairs.items()} for label, pairs in pairwise.items()},
        within_strategy_original_provisional_counts={st: {metric: value['counts'] for metric, value in values.items()} for st, values in within.items()},
        changed_denominators=denominator_report, human_queue=queue_summary, named_cases=named_cases,
        canonical_reproduction=corpus_checks,
        unsupported_metrics=['candidate recall', 'candidate nDCG', 'essential-source coverage', 'fact/alternative-source coverage', 'answer correctness', 'faithfulness', 'abstention accuracy', 'generated-answer quality'],
        limitations=['All annotations remain model-assisted pending human adjudication, including unchanged original labels.',
            'The same model produced the blind pass and this audit. Structural validation and disagreement discussion are not independent annotation.',
            'The pool is strategy-union/same-document context, not exhaustive corpus-wide relevance; recall uses a provisional known-positive denominator.',
            'Broad sources and nested passages overlap. Source counts are not independent answer facts; graded candidate DCG can reward marginal contextual support.',
            'Some grade-2 contextual claims may be marginal under stricter human interpretation. Their exact quotes prove text presence, not grading correctness.',
            'Two originally unanswerable questions have useful contextual model positives. Answerability flags and ten-question ordinary-metric exclusions are retained; this overlay is not a schema-valid canonical dataset revision.',
            'Stratified sample is targeted plus five per remaining grade/role stratum, not an unweighted estimate of annotation error.',
            'One saved execution per question, no reruns, no statistical significance or generalization claim. No configuration selected or tuned.'],
        readiness=dict(targeted_human_adjudication=True, accept_revised_judgments=False, canonical_dataset_revision=False, final_protocol_freeze=False, held_out_access=False,
            next_gate='Human adjudicator reviews queue, records accepted/rejected changes and interpretation decisions, then explicitly approves any versioned development revision and protocol amendment before final freeze or held-out work.'),
        artifact_directory=str(OUT), created_at_utc=datetime.now(timezone.utc).isoformat())
    save('audit_report.json', report)
    # Verify every originally opened/preserved input again after computation.
    after = {name: sha(Path(name)) for name in input_hashes}
    assert input_hashes == after, 'Original input mutation detected'
    save('input_preservation_after.json', dict(status='PASS', files_verified=len(after), hashes=after,
        canonical_manifest='Not opened, parsed or modified. Its recorded historical digest is retained only in coordinator preserved_inputs.json.',
        retrieval_execution=False, provider_calls=False, canonical_writes=False, production_changes=False, commits_or_pushes=False))
    print(json.dumps(dict(agreement={k: agreement[k] for k in ('exact_agreement', 'disagreements', 'binary_agreement', 'linear_weighted_cohens_kappa', 'quadratic_weighted_cohens_kappa', 'newly_relevant_pairs')},
        metrics={st: {label: {m: aggregates[st][label]['metrics'][m]['mean'] for m in AUDIT_METRICS} for label in ('canonical', 'provisional')} for st in STRATEGIES},
        coverage=coverage_summary, queue=queue_summary, preserved_inputs=len(after)), indent=2))

if __name__ == '__main__':
    main()
