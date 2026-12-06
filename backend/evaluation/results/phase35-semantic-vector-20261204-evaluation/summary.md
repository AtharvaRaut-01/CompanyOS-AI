# Offline retrieval evaluation

Deterministic infrastructure verification; not a semantic quality result.
Independent annotation review pending.

Security status: **verified_safe**.
Executions: {'selected_questions': 60, 'attempted': 60, 'success': 60, 'failed': 0, 'skipped': 0, 'failure_rate': 0.0}

| Metric | Question macro mean | Contributing questions | Undefined executions |
|---|---:|---:|---:|
| candidate_dcg_at_k | 6.559867529337803 | 50 | 10 |
| candidate_hit_at_k | 0.94 | 50 | 10 |
| candidate_judged_at_k | 0.2 | 60 | 0 |
| candidate_judged_precision_at_k | 0.9893617021276596 | 47 | 13 |
| candidate_ndcg_at_k | None | 0 | 60 |
| candidate_precision_at_k | 0.23600000000000002 | 50 | 10 |
| candidate_recall_at_k | None | 0 | 60 |
| candidate_reciprocal_rank_at_k | 0.775 | 50 | 10 |
| candidate_unjudged_count | 4.0 | 60 | 0 |
| complete_relevant_sources | 1.34 | 50 | 10 |
| essential_source_coverage | None | 0 | 60 |
| fact_coverage | None | 0 | 60 |
| known_relevant_source_recall | 0.9333333333333332 | 50 | 10 |
| partial_relevant_sources | 0.02 | 50 | 10 |
| supplied_complete_sources | None | 0 | 60 |
| supplied_partial_sources | None | 0 | 60 |

Candidate recall and nDCG remain undefined. Source recall covers known judgments only.
See evaluation.json for strata, latency samples and security event question IDs.
