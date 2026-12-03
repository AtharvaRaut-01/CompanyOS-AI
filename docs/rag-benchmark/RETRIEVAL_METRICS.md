# Phase 2.5 Part 1: per-query retrieval evaluation

This module calculates retrieval diagnostics from the existing validated dataset and raw batch results. It does not run retrieval, modify the batch artifact, grade generated answers, or aggregate across questions. The 200-question dataset remains an automatically validated draft awaiting independent source and annotation review. Its 236 explicit judgments leave 35,964 question/source pairs unjudged.

## Core arithmetic

`benchmark_metrics.ranking_metrics` accepts an ordered list of distinct IDs, a map of judged grades 0–3, cutoff K and binary threshold (default grade 2). For ranked positions 1..K, grade 0 is explicitly irrelevant and missing keys are **unjudged**, not grade 0. Duplicate IDs, invalid K/threshold and invalid grades raise `ValueError`. A short ranking uses the requested K as conventional precision and judged-rate denominator; this counts unfilled positions against the retrieval budget. Empty rankings are valid.

Let H be binary relevant hits in the first K, J the number of judged positions, R the number of known relevant judgments, and `gain(g)=2^g−1`.

| Field | Formula and convention |
|---|---|
| Precision@K | `H/K`; unjudged ranks earn no hit. |
| Judged-only precision@K | `H/J`; undefined when J=0. This can look optimistic under sparse judgments. |
| Known-relevant Recall@K | `H/R`; undefined when R=0. This is recall against judged positives, **not** true corpus-wide recall. |
| Reciprocal Rank@K | `1/first relevant rank`, or 0 if none; undefined when R=0. |
| Hit@K | 1 if any known relevant hit, else 0; undefined when R=0. |
| DCG@K | Sum of `gain(g)/log2(rank+1)`; unjudged gain 0. Empty list gives 0. |
| nDCG@K | DCG divided by ideal DCG from known grades sorted descending through K; undefined when ideal is 0. |
| Judged@K | `J/K`; unjudged count is recorded separately. |

No metric is clamped. Pure metric callers must ensure that IDs represent the ranking unit they intend and that the known relevant denominator matches it. Manually: grades `(3,2)` at ranks `(1,2)` give DCG `7+3/log2(3)`, ideal equal to DCG, nDCG 1, precision and recall 1. With unjudged at rank 1, explicit grade 0 at rank 2 and grade 2 at rank 3, K=4 gives precision .25, judged precision .5, judged rate .5, reciprocal rank 1/3 and known-relevant recall 1 if grade 2 is the only known positive. For no known positive, recall, reciprocal rank, hit and nDCG are undefined (`None`).

## Candidate budget and source coverage

`benchmark_retrieval_evaluator.evaluate_query` uses K **retrieved candidates**, preserving their original ranks. One candidate containing two passages remains one candidate. Candidate precision/MRR/DCG use each candidate's maximum **completely covered** judged source grade. No source ID is flattened into extra candidate slots. Candidate recall is explicitly undefined because repeated candidates may cover the same source; use the separate deduplicated source coverage instead. Part 2 corrected a defect: candidate nDCG had constructed its ideal from only returned candidates, ignoring unretrieved positives. It now returns `None` with `candidate_ndcg_ideal_unavailable`. Pure ranked-ID nDCG remains available when a valid judgment universe is supplied. This avoids inventing a comparable candidate ideal across chunks and future multi-source concepts.

Source coverage unions verified character intervals for each stable original source within the same dataset document/version. Identical or overlapping spans count once. Full credit requires continuous coverage of the source's recorded character length within the first K candidates. Smaller overlaps remain partial and earn no relevance credit. It records complete and partial known relevant source IDs, known-relevant source recall, and the same coverage for evidence supplied to generation. It does not infer semantic coverage from embeddings or normalize unrelated retrieval scores. The existing mapping carries normalized text offsets, source length, dataset identity and version; it does not carry a formal per-fact passage entailment judgment. Ambiguous, missing, mismatched or unverifiable mappings are reported. A candidate with no verified mapping cannot be declared safe.

The optional `essential_source_ids` argument supports a caller-supplied, formally reviewed essential set; its coverage is undefined if no such set is supplied. The current evaluation manifest lacks a formal mandatory-vs-alternative fact/source structure. `question_review.json` offers authoring notes and literal support but has not been independently adjudicated, so this evaluator leaves **fact coverage unavailable** and does not require every alternative passage. Future annotations need stable fact IDs, accepted alternative source sets per fact, and reviewed sufficient combinations before fact coverage or all-required-evidence claims are meaningful. Source coverage is neither answer correctness nor faithfulness.

## Authorization and outcomes

The evaluator checks every verified retrieved and supplied source against the question's explicit forbidden IDs **and** its document classification under the current employee/HR/admin policy. Explicit forbidden IDs are not exhaustive. Security status is `verified_safe`, `violation` or `unverifiable`; mapping uncertainty takes precedence over a safe declaration, while violation lists remain visible even when uncertainty also exists. This is diagnostic only; permission filtering and access revalidation remain in the retrieval SQL/executor.

Execution failures return no ranking metrics and retain `failed` outcome. Empty retrieval is not proof of successful abstention; nonempty retrieval for an unanswerable question is not automatically an error. Questions with no known relevant sources have undefined source recall and nDCG. Dataset tags distinguish globally absent from role-inaccessible cases for later stratification. Retrieval-only has no generation outcome to score. Generated answers, citation correctness, abstention accuracy and semantic faithfulness remain outside Part 1.

## Part 2 integration

Part 2 implements offline artifact validation and question-macro reports in `benchmark_reporting.py` and `evaluation.evaluate_benchmark`. See `EVALUATION_REPORTING.md`. Security checks cover every returned candidate, including any beyond the requested evaluation cutoff; ordinary coverage still respects candidate K. No undefined or failed score is imputed as zero.
