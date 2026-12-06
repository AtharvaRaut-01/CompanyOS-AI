# Offline retrieval evaluation

Deterministic infrastructure verification; not a semantic quality result.
Independent annotation review pending.

Security status: **verified_safe**.
Executions: {'selected_questions': 60, 'attempted': 60, 'success': 60, 'failed': 0, 'skipped': 0, 'failure_rate': 0.0}

| Metric | Question macro mean | Contributing questions | Undefined executions |
|---|---:|---:|---:|
| candidate_dcg_at_k | 7.310355354214605 | 50 | 10 |
| candidate_hit_at_k | 0.98 | 50 | 10 |
| candidate_judged_at_k | 0.20666666666666667 | 60 | 0 |
| candidate_judged_precision_at_k | 0.9897959183673469 | 49 | 11 |
| candidate_ndcg_at_k | None | 0 | 60 |
| candidate_precision_at_k | 0.24400000000000002 | 50 | 10 |
| candidate_recall_at_k | None | 0 | 60 |
| candidate_reciprocal_rank_at_k | 0.8866666666666667 | 50 | 10 |
| candidate_unjudged_count | 3.966666666666667 | 60 | 0 |
| complete_relevant_sources | 1.38 | 50 | 10 |
| essential_source_coverage | None | 0 | 60 |
| fact_coverage | None | 0 | 60 |
| known_relevant_source_recall | 0.97 | 50 | 10 |
| partial_relevant_sources | 0.02 | 50 | 10 |
| supplied_complete_sources | None | 0 | 60 |
| supplied_partial_sources | None | 0 | 60 |

Candidate recall and nDCG remain undefined. Source recall covers known judgments only.
See evaluation.json for strata, latency samples and security event question IDs.
