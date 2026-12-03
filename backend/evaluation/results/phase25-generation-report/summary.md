# Offline retrieval evaluation

Deterministic infrastructure verification; not a semantic quality result.
Independent annotation review pending.

Security status: **verified_safe**.
Executions: {'selected_questions': 3, 'attempted': 3, 'success': 3, 'failed': 0, 'skipped': 0, 'failure_rate': 0.0}

| Metric | Question macro mean | Contributing questions | Undefined executions |
|---|---:|---:|---:|
| candidate_dcg_at_k | 2.3333333333333335 | 3 | 0 |
| candidate_hit_at_k | 0.3333333333333333 | 3 | 0 |
| candidate_judged_at_k | 0.06666666666666667 | 3 | 0 |
| candidate_judged_precision_at_k | 1.0 | 1 | 2 |
| candidate_ndcg_at_k | None | 0 | 3 |
| candidate_precision_at_k | 0.06666666666666667 | 3 | 0 |
| candidate_recall_at_k | None | 0 | 3 |
| candidate_reciprocal_rank_at_k | 0.3333333333333333 | 3 | 0 |
| candidate_unjudged_count | 4.666666666666667 | 3 | 0 |
| complete_relevant_sources | 0.3333333333333333 | 3 | 0 |
| essential_source_coverage | None | 0 | 3 |
| fact_coverage | None | 0 | 3 |
| known_relevant_source_recall | 0.3333333333333333 | 3 | 0 |
| partial_relevant_sources | 0.0 | 3 | 0 |
| supplied_complete_sources | 15.333333333333334 | 3 | 0 |
| supplied_partial_sources | 2.6666666666666665 | 3 | 0 |

Candidate recall and nDCG remain undefined. Source recall covers known judgments only.
See evaluation.json for strata, latency samples and security event question IDs.
