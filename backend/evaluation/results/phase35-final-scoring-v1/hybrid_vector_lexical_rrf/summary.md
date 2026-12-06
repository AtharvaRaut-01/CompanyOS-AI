# Offline retrieval evaluation

Deterministic infrastructure verification; not a semantic quality result.
Independent annotation review pending.

Security status: **verified_safe**.
Executions: {'selected_questions': 140, 'attempted': 140, 'success': 140, 'failed': 0, 'skipped': 0, 'failure_rate': 0.0}

| Metric | Question macro mean | Contributing questions | Undefined executions |
|---|---:|---:|---:|
| candidate_dcg_at_k | 7.176837369155678 | 113 | 27 |
| candidate_hit_at_k | 0.9734513274336283 | 113 | 27 |
| candidate_judged_at_k | 0.19571428571428573 | 140 | 0 |
| candidate_judged_precision_at_k | 0.9954545454545455 | 110 | 30 |
| candidate_ndcg_at_k | None | 0 | 140 |
| candidate_precision_at_k | 0.24070796460176994 | 113 | 27 |
| candidate_recall_at_k | None | 0 | 140 |
| candidate_reciprocal_rank_at_k | 0.8820058997050148 | 113 | 27 |
| candidate_unjudged_count | 4.021428571428571 | 140 | 0 |
| complete_relevant_sources | 1.3274336283185841 | 113 | 27 |
| essential_source_coverage | None | 0 | 140 |
| fact_coverage | None | 0 | 140 |
| known_relevant_source_recall | 0.9616519174041298 | 113 | 27 |
| partial_relevant_sources | 0.008849557522123894 | 113 | 27 |
| supplied_complete_sources | None | 0 | 140 |
| supplied_partial_sources | None | 0 | 140 |

Candidate recall and nDCG remain undefined. Source recall covers known judgments only.
See evaluation.json for strata, latency samples and security event question IDs.
