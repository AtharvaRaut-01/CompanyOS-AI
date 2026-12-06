"""Record post-selection model audit observations and prepare the human handoff.

No grades are revised, no selected pair is replaced, and no human approval is set.
"""
from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent

def load(name):
    return json.loads((OUT / name).read_text(encoding='utf-8'))

def save(name, value):
    (OUT / name).write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    report = load('audit_report.json')
    sample = load('sampling_selection.json')
    queue = [json.loads(x) for x in (OUT / 'human_adjudication_queue.jsonl').read_text(encoding='utf-8').splitlines()]
    sample_ids = {x['pair_review_id'] for x in sample['sample']}
    assert len(sample_ids) == 37 and len(queue) == 208
    observations = []
    for row in queue:
        tags = set(row['reasons'])
        row['priority_tier'] = 1 if tags & {'original_model_disagreement', 'actual_between_strategy_metric_influence', 'unanswerable_positive_overlay_schema_concern', 'catalog_s05_gain_verification', 'architecture_s01_regression_verification'} else 2 if row['pair_review_id'] not in sample_ids else 3
        if row['pair_review_id'] in sample_ids:
            grade = row['model_grade']
            if grade == 0:
                finding = 'No obvious answer-support statement was identified in this model spot check. This does not constitute human verification of irrelevance or approval.'
                action = 'Read the complete passage and question; confirm whether any answer fact or useful contextual guidance warrants a nonzero grade.'
                kind = 'no_obvious_contradiction_in_model_spot_check'
            elif grade == 3:
                finding = 'An exact answer-bearing policy statement is present. Scope, conditions and broad/nested-source boundaries still require human confirmation; no approval inferred.'
                action = 'Verify applicability and whether this whole source directly supports a requested fact, independently of its retrieved chunk coverage.'
                kind = 'literal_support_present_pending_human_check'
            elif grade == 2:
                finding = 'Grade-boundary concern despite agreement with the original grade 2: the architecture passage describes Lumen telemetry authentication but does not itself state the pre-restart check or name the owner. A human should decide whether this contributes answer evidence or only marginal entity context.'
                action = 'Adjudicate grade 1 versus 2, including whether the question actually needs this service-function statement. Preserve the original and model grade until adjudicated.'
                kind = 'grade_1_2_boundary_concern'
            else:
                finding = 'Marginal-context grade requires verification: the quoted fact does not directly answer the requested condition. A human should decide whether it is useful context or merely topical similarity.'
                action = 'Adjudicate grade 0 versus 1 without converting contextual similarity into direct support.'
                kind = 'grade_0_1_boundary_check'
                if row['question_id'] == 'veyra-q062' and row['source_id'] == 'troubleshooting-s01':
                    finding = 'Identifier mismatch concern: this question asks about LUM-71, while the source defines LUM-E17. The model calls this disambiguation context, but it may be too remote even for grade 1.'
            observations.append(dict(pair_review_id=row['pair_review_id'], question_id=row['question_id'], source_id=row['source_id'], original_grade=row['original_grade'], frozen_model_grade=grade,
                selection='preregistered deterministic stratified random sample', observation_type=kind, observation=finding, human_action=action, human_approved=False))
            row['model_audit_observation'] = finding
            row['human_verification_prompt'] = action
        elif 'original_model_disagreement' in tags:
            prompts = {
                ('veyra-q005', 'performance-s02'): 'Does requiring two work examples contribute to a question asking only the lookback duration, or is grade 1 more appropriate than 2?',
                ('veyra-q013', 'expenses-s06'): 'Does the lost-receipt frequency limit provide useful context for a purchase-to-submission deadline, or is it irrelevant?',
                ('veyra-q061', 'catalog-s02'): 'Does the reversed LUM-71 mapping help interpret LUM-17, or is the alternative identifier irrelevant to this question?',
                ('veyra-q062', 'catalog-s01'): 'Does the contrasting LUM-17 mapping contribute to explicitly choosing telemetry versus learning uploads for LUM-71, or is it only marginal/irrelevant?'
            }
            row['model_audit_observation'] = 'Original/model disagreement remains unresolved; neither judgment takes precedence.'
            row['human_verification_prompt'] = prompts[row['question_id'], row['source_id']]
        else:
            row['model_audit_observation'] = 'Selected for the recorded targeted reasons. Exact-quote validation does not establish the relevance grade.'
            row['human_verification_prompt'] = 'Verify source support, relevance grade, scope/conditions, question-role authorization and the recorded caveat independently of strategy outcome.'
        assert row['human_grade'] is None and row['human_reviewer'] is None and row['review_status'] == 'pending_human_adjudication'
    assert {x['pair_review_id'] for x in observations} == sample_ids
    (OUT / 'human_adjudication_queue.jsonl').write_text(''.join(json.dumps(row, ensure_ascii=False)+'\n' for row in queue), encoding='utf-8')
    fields = ['queue_id', 'priority_tier', 'question_id', 'source_id', 'pair_review_id', 'question_review_id', 'source_review_id', 'question_role', 'source_classification', 'original_grade', 'model_grade', 'reasons', 'question_text', 'model_quote', 'model_rationale', 'question_issue', 'model_audit_observation', 'human_verification_prompt', 'source_passage', 'human_grade', 'human_rationale', 'human_reviewer', 'review_status']
    with (OUT / 'human_adjudication_queue.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fields, extrasaction='ignore'); writer.writeheader()
        for row in queue:
            writer.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v for k, v in row.items() if k in fields})
    spot_check = dict(status='Model audit observations only; all selected judgments remain pending human adjudication', sample_protocol_sha256=sample['protocol_sha256'], sample_unchanged=True,
        checked_pairs=37, grades=dict(Counter(str(x['frozen_model_grade']) for x in observations)),
        observations=observations, no_correctness_based_replacement=True, grades_changed=0, human_approvals=0,
        limitations='Same-model spot check, not a second independent review. No annotation error prevalence or accuracy rate is estimated. Boundary concerns are questions for a human, not accepted label revisions.',
        completed_at_utc=datetime.now(timezone.utc).isoformat())
    save('post_selection_model_spot_check.json', spot_check)
    report['post_selection_spot_check'] = {k: v for k, v in spot_check.items() if k != 'observations'}
    report['human_queue']['priority_tier_counts'] = dict(Counter(str(x['priority_tier']) for x in queue))
    report['human_queue']['sampled_grade_boundary_checks'] = 11
    save('audit_report.json', report)
    agreement = report['original_model_agreement']
    metrics = report['metrics']
    lines = [
        'CompanyOS Phase 3.5.3d.3c - Annotation audit and provisional re-evaluation',
        'EXPLORATORY MODEL-ASSISTED RESULTS. All annotations remain pending human adjudication.', '',
        '1. Validation and freeze: PASS',
        f'Annotation SHA-256: {report["annotation_sha256"]}',
        'The current file, uploaded digest and original bundle hash lock match. A byte-for-byte frozen copy was created before coordinator mappings or old judgments were opened.',
        'Validated 2008 unique pairs, all template fields and identities, 60 questions, 181 sources, 216 exact nonzero quotes, question-role eligibility, 65 reviewer-package hashes, and the recomputed composite pool fingerprint.',
        f'Base dataset fingerprint: {report["base_dataset_fingerprint"]}',
        f'Pool fingerprint: {report["recomputed_review_pool_fingerprint"]}',
        'All 180 saved canonical strategy/question evaluations and all three aggregate reports reproduced exactly with the existing evaluator. No retrieval was rerun.', '',
        '2. Original versus model-assisted agreement',
        'Only 76 originally graded pairs enter agreement; 1932 previously unjudged pairs are not treated as negatives.',
        f'Exact agreement: {agreement["exact_agreement"]}/76 (94.7368%). Disagreements: {agreement["disagreements"]}.',
        f'Binary threshold >=2: {agreement["binary_agreement"]}/76 (97.3684%); two nonrelevant-to-relevant changes, zero reverse changes.',
        f'Weighted Cohen kappa: linear={agreement["linear_weighted_cohens_kappa"]:.6f}; quadratic={agreement["quadratic_weighted_cohens_kappa"]:.6f}. Weights and caveats are in judgment_agreement.json.',
        'Grade confusion matrix (rows original 0..3, columns model 0..3):',
        *['  '+str(row) for row in agreement['confusion_matrix_rows_original_columns_model']],
        'Disagreements:',
        *[f'  {x["question_id"]} / {x["source_id"]}: {x["original_grade"]} -> {x["model_grade"]}' for x in agreement['disagreements_detail']], '',
        '3. Newly identified relevant sources',
        '38 new relevant question/source pairs across 19 distinct source IDs: 36 previously unjudged and two originally below threshold. Original relevant sources downgraded: zero.',
        'Examples include conditional executive salary approval (compensation-s03), alternative supplier/summary classification support, registration-store identification (catalog-s04), and broad/nested Reef function support (architecture-s01/s04). The two upgrades of old nonrelevant grades are performance-s02 for q005 and catalog-s01 for q062.',
        'All 38 exact pair identities, original/model grades, rationales and quotes are preserved in newly_relevant_sources.jsonl/.csv and the human queue. These are discoveries requiring adjudication, not accepted ground truth.', '',
        '4. Original versus provisional benchmark means (K=5)',
        'Metric                             Simple RAG                Hybrid AND               Hybrid OR',
    ]
    labels = [('known_relevant_source_recall','Known-relevant source recall@5'), ('candidate_precision_at_k','Candidate precision@5'), ('candidate_reciprocal_rank_at_k','MRR@5'), ('candidate_hit_at_k','Hit@5'), ('candidate_dcg_at_k','DCG@5'), ('candidate_judged_at_k','Judgment coverage@5'), ('complete_relevant_sources','Complete relevant sources/question'), ('partial_relevant_sources','Partial relevant sources/question')]
    for key, title in labels:
        cells = [f'{metrics[st]["canonical"]["metrics"][key]["mean"]:.6f} -> {metrics[st]["provisional"]["metrics"][key]["mean"]:.6f}' for st in ('vector','and','or')]
        lines.append(f'{title:36} '+ '    '.join(cells))
    lines += [
        'Quality means and complete/partial counts use 50 questions; judgment coverage uses all 60. Candidate precision retains a denominator of five per question. Ten original unanswerable questions remain excluded from ordinary relevance means.',
        'Complete/partial/absent relevant pair totals on the 50 scored questions:',
        '  Simple RAG and Hybrid AND: original 67/1/3 of 71; provisional 96/1/9 of 106.',
        '  Hybrid OR: original 69/1/1 of 71; provisional 103/1/2 of 106.',
        'Full coverage requires a continuous union in the same document/version; partial coverage earns no complete-source recall credit.',
        'The question-macro recall rises, but the separate pooled source-coverage diagnostic for Simple RAG/AND falls from 67/71=.943662 to 96/106=.905660. Do not substitute this diagnostic for the frozen macro metric.',
        'Question wins/ties/losses for Hybrid OR versus either Simple RAG or Hybrid AND (50 quality questions):',
        '  Recall and precision: original 3/46/1; provisional 5/44/1.',
        '  MRR: original 13/36/1; provisional 8/41/1.',
        '  Hit: original 2/48/0; provisional 0/50/0.',
        '  DCG: original 18/30/2; provisional 22/21/7.',
        '  Simple RAG versus AND: 0/50/0 for every reported quality metric in both evaluations. Judgment coverage ties on all 60 provisionally.',
        'Per-question outcomes, within-strategy canonical/provisional wins and all denominators are recorded separately; undefined pairs are excluded, never scored as zero or ties.', '',
        '5. Differences from canonical evaluation and denominator changes',
        'Judged pool pairs 76 -> 2008; known relevant pairs 71 -> 109 over all 60, and 71 -> 106 over the same 50 ordinary-scoring questions. No original positive was removed.',
        'The three contextual positives on originally unanswerable q155 (api-s01) and q169 (credentials-s02/s03) do not establish complete answers. Their flags are unchanged; they remain excluded from ordinary quality means. The overlay is deliberately not a canonical DatasetManifest revision, whose current schema forbids such positives.',
        'Candidate judgment coverage increases from 60/300 (Simple RAG/AND) or 62/300 (OR) to 300/300. It reflects annotation completion, not retrieval improvement. Judged-only precision question denominators increase from 47/49 to 50; all details are in metric_denominators_and_exclusions.json.',
        'Hybrid OR remains higher on mean source recall, precision, MRR and DCG; mean Hit@5 becomes tied. This is exploratory and does not select a configuration or validate ground truth.',
        'Candidate recall, candidate nDCG, essential/fact/alternative-source coverage, generated-answer correctness, faithfulness and abstention accuracy remain undefined/unavailable.',
        'Known catalog-s05 coverage gains persist for q132 (OR rank 4), q191 and q192 (OR rank 2), absent from Simple RAG/AND top five. The q061 architecture-s01 regression persists: complete at rank 5 for Simple RAG/AND, absent for OR. A q064 architecture-s01 rank shift (2 -> 3) and catalog-s05 shift (3 -> 2) are also queued.', '',
        '6. Human adjudication queue and workload',
        '208 unique pairs across 55 questions: 171 targeted plus 37 deterministically sampled from the remaining 1837. Overlapping reasons are deduplicated by exact pair ID.',
        'Reason membership (counts overlap): 4 disagreements, 38 new-positive denominator pairs, 101 caveat-related pairs for 23 questions, 49 actual comparative-metric influence pairs, 26 permission-sensitive checks, six catalog/architecture cases, and three unanswerable-positive schema concerns.',
        'No actual role/forbidden-source violation was found; permission-sensitive entries are verification priorities, not claims of a breach.',
        'Sampling was fixed before correctness inspection: SHA256(seed + U+0000 + pair_review_id), seed companyos-phase35-annotation-audit-v1-20261205, first min(5,N) within each remaining grade-by-role stratum. Nine nonempty strata yielded 37 pairs; populations and inclusion probabilities are saved. No sample was replaced after inspection.',
        'Model spot check of those 37: 15 grade-0, ten grade-1, one grade-2 and eleven grade-3 pairs. All remain pending. The eleven grade-1/2 items have explicit grade-boundary checks; notable cases are q062 troubleshooting-s01 (LUM-E17 versus LUM-71) and q088 architecture-s01 (service description versus the requested check/owner). No error-rate estimate or label correction was made.',
        'Planning estimate: 5.8-16.0 hours: 1-3 minutes per pair, 2-5 minutes per question familiarization, plus 30-60 minutes for recording decisions/protocol work. Actual time depends on passage reuse and review depth.', '',
        '7. Remaining limitations',
        *['  '+x for x in report['limitations']], '',
        '8. Exact artifact locations',
        str(OUT),
        '  frozen_model_assisted_judgments.jsonl / ANNOTATION_FREEZE.sha256 / annotation_validation.json',
        '  judgment_agreement.json / original_76_judgments_preserved.jsonl / all_2008_original_model_comparison.jsonl',
        '  newly_relevant_sources.jsonl and .csv',
        '  provisional_vector_evaluation.json / provisional_and_evaluation.json / provisional_or_evaluation.json',
        '  canonical_vector_reproduced.json / canonical_and_reproduced.json / canonical_or_reproduced.json',
        '  threeway_metrics.json / original_versus_provisional_metrics.csv / source_coverage_summary.json',
        '  metric_denominators_and_exclusions.json / question_level_wins_ties_losses.json',
        '  human_adjudication_queue.jsonl and .csv / human_review_question_context.jsonl / human_queue_summary.json',
        '  human_review_sampling_protocol.json / sampling_selection.json / post_selection_model_spot_check.json',
        '  comparative_annotation_influence.jsonl / named_catalog_architecture_cases.json / question_interpretation_review.json',
        '  audit_report.json / input_preservation_before.json / input_preservation_after.json / AUDIT_SHA256SUMS.txt',
        '  validate_and_freeze.py / audit_pipeline.py / finalize_audit.py / verify_audit.py',
        'Original annotation directory preserved:',
        str(REVIEWER := OUT.parent / 'phase35-relevance-review-20261205/reviewer/model_assisted_20261205'),
        'Original run/evaluation directories preserved: phase35-threeway-{vector,and,or}-20261205 and their -evaluation siblings.', '',
        '9. Readiness and stop boundary',
        'Ready for targeted human adjudication. Not ready to accept revised judgments, revise the canonical dataset or freeze the final protocol. Record human decisions and resolve contextual-positive/answerability/schema and source-alternative questions first; any accepted revision needs explicit versioned approval.',
        'No held-out question access, live Gemini calls, retrieval execution, parameter tuning, production changes, dependency installation, commits or pushes occurred. Original annotations, benchmark artifacts, corpus files, code, snapshots and embedding cache were hash-preserved. The mixed-split canonical question manifest was not opened.',
    ]
    (OUT / 'FINAL_REPORT.txt').write_text('\n'.join(lines)+'\n', encoding='utf-8')
    save('human_queue_summary.json', report['human_queue'])
    print(json.dumps(dict(report=str(OUT/'FINAL_REPORT.txt'), queue_pairs=len(queue), sampled_pairs=len(observations), human_approvals=0, priority_tiers=report['human_queue']['priority_tier_counts']), indent=2))

if __name__ == '__main__':
    main()
