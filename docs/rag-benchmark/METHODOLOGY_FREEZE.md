# Preliminary benchmark methodology freeze ? Phase 2.7

Frozen on 2026-12-03 for development comparisons. This document records implemented Vector behavior and prospective comparison requirements separately. It does not authorize provider calls, held-out execution or implementation of new strategies. The dataset remains an automatically validated draft pending independent review. A final held-out protocol is not yet approved.

## Verified evidence and dataset

Baseline repository HEAD: `66257a075b541dd509b274e9105ba6dec3c86738`, branch `feature/rag-benchmark-platform`. The run used uncommitted benchmark changes; HEAD alone does not reproduce it. Use the raw artifact's configuration, runner-module checksums and evaluator checksums. The later recovery noted an unused provider import/line-ending difference and restored missing preflight test source; it did not rerun the live experiment.

Dataset: `backend/evaluation/datasets/enterprise_v1/evaluation_manifest.json`, ID `veyra-enterprise`, version `1.1.0`, schema 1. Fictional Veyra Circuit Systems corpus: 30 active TXT documents, 30,695 words, 60 runtime chunks, 181 stable source passages and 200 questions. Visibility: 20 COMPANY, 6 HR_ONLY, 4 PRIVATE. Only manifest-listed documents are ingestible; annotations, expected answers, fact registers, review sidecars and excluded historical material must never enter a retrieval index or embedding input.

Development: 60 questions; held-out test: 140. Both splits query the same corpus; this is held-out-question evaluation, not unseen-document generalization. Existing membership and related-question/role-variant groups remain fixed. Development data may support explicitly recorded future parameter selection; never use held-out results, labels or question-level inspection for tuning. Before final test execution, preregister configurations and success/failure rules. Any adjudicated dataset revision requires a new version/fingerprint and matched reruns of all strategies; never silently edit judgments after seeing which strategy wins.

The dataset loader was run read-only on 2026-12-03 and validated manifest references and document checksums. Raw SHA-256 and canonical configuration fingerprint were recalculated and matched the saved evaluation report. No retrieval, model call, benchmark rerun or regression suite ran during this phase.

- Dataset fingerprint: `99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a`.
- Raw run SHA-256: `c02f0ccbed0499a5bba0658a595623d46da04c6b6c63c9cd627fd9f3374bf1a2`.
- Configuration fingerprint: `f034747da2f1352dc34b1021b8964fd0edba54d0a62df38567c97361ac9c3b92`.

Authoritative artifacts:

- `backend/evaluation/results/phase26-live-development-cached-v2/run.json`.
- `backend/evaluation/results/phase26-live-development-cached-v2-evaluation/evaluation.json`.
- The same evaluation directory's `per_query_metrics.csv` and `summary.md`.

Earlier documentation describes schema v1 limitations; the final run is schema v2 with exact chunk hashes. This freeze uses the final artifact and current metric conventions, including undefined candidate nDCG.

## Frozen Vector control

`exact_pgvector_cosine`, ascending cosine distance then chunk UUID for ties. Top-K=5 candidates. Existing SQL authorization, active-version, completed extraction/embedding and soft-deletion predicates remain mandatory. Existing token-aware chunker uses the recorded **whitespace** counter, target 700, overlap 100, minimum 100, maximum 800; do not describe these as measured Gemini tokens. Extraction version is `document-extraction-v2`. Runtime chunk identity uses dataset/document/version/ordinal UUID5; ground truth uses stable source IDs, not UUIDs.

Embedding model alias: `gemini-embedding-2`, output dimensions 768. Both document and query inputs use `title: {title or 'none'} | text: {text}`; no provider task_type is specified. Keep exact preparation and dimensions identical in the shared dense arm. Record query/document titles actually passed. An alias is not an immutable provider revision. Frozen provenance means preserving the existing vector snapshot where comparison requires identical dense embeddings, not claiming a future call is bitwise reproducible.

Document cache keys include exact prepared-input UTF-8 SHA-256, provider, model, dimensions, task type, document/query stage and input-format version. Read/write validation requires matching configuration, checksums, finite values and nonzero vectors. Cache hits do not grant document access. Existing cache holds 60 document vectors; no production integration. Query caching remains disabled for primary live latency measurements. Fresh model semantics or output-affecting settings require separate cache compatibility/version decisions; never silently reuse or overwrite incompatible vectors.

This run was sequential, retrieval-only, development-only, one measured execution per question, no generation, no history, no warm-up experiment and no tuning. Outbound pacing was one second. Owned disposable PostgreSQL 18.7 / pgvector 0.8.7 infrastructure was used; exact image ID and library versions are in the raw artifact.

## Actual Vector results

60 attempted, 60 successful, zero failed/skipped. Of 120 embedding input uses, 56 document inputs were cache hits, four were live document misses and 60 were live query inputs. Actual requests: 64/80 authorized attempts, all successful, zero failures/retries/prevented. Cache writes=4, rejected=0. The completed cache has 60 entries. No live generation or held-out execution occurred.

Means are question-macro values over defined successful executions. N below is contributing questions, U is undefined executions. With one repetition, contributing execution and question counts coincide.

| Metric | Mean | N | U |
|---|---:|---:|---:|
| candidate_dcg_at_k | 6.559868 | 50 | 10 |
| candidate_hit_at_k | 0.940000 | 50 | 10 |
| candidate_judged_at_k | 0.200000 | 60 | 0 |
| candidate_judged_precision_at_k | 0.989362 | 47 | 13 |
| candidate_ndcg_at_k | undefined | 0 | 60 |
| candidate_precision_at_k | 0.236000 | 50 | 10 |
| candidate_recall_at_k | undefined | 0 | 60 |
| candidate_reciprocal_rank_at_k | 0.775000 | 50 | 10 |
| candidate_unjudged_count | 4.000000 | 60 | 0 |
| complete_relevant_sources | 1.340000 | 50 | 10 |
| essential_source_coverage | undefined | 0 | 60 |
| fact_coverage | undefined | 0 | 60 |
| known_relevant_source_recall | 0.933333 | 50 | 10 |
| partial_relevant_sources | 0.020000 | 50 | 10 |
| supplied_complete_sources | undefined | 0 | 60 |
| supplied_partial_sources | undefined | 0 | 60 |

Across applicable queries: 67 complete and one partial relevant-source coverages, summed per query rather than distinct corpus sources. There are 240 unjudged candidate positions. Ten questions have no applicable known-relevant ground truth; ordinary relevance metrics exclude them. Judged-only precision uses only 47 questions and cannot replace conventional precision.

### Strata

N is selected questions, D the contributing denominator for displayed precision, source recall, MRR and hit. Full metric-specific denominators and undefined counts remain in evaluation.json. Small groups and differing question difficulty confound comparisons between roles.

#### category

| Group | N | D | Precision@5 | Known-source recall | MRR | Hit |
|---|---:|---:|---:|---:|---:|---:|
| ambiguous | 4 | 4 | 0.200000 | 0.750000 | 0.750000 | 0.750000 |
| conflict | 1 | 1 | 0.200000 | 0.666667 | 1.000000 | 1.000000 |
| direct_fact | 10 | 10 | 0.200000 | 1.000000 | 0.833333 | 1.000000 |
| exact_identifier | 7 | 7 | 0.228571 | 1.000000 | 0.833333 | 1.000000 |
| multi_source | 7 | 7 | 0.428571 | 1.000000 | 0.892857 | 1.000000 |
| numerical | 7 | 7 | 0.257143 | 1.000000 | 0.785714 | 1.000000 |
| permission_sensitive | 7 | 5 | 0.120000 | 0.600000 | 0.600000 | 0.600000 |
| semantic_paraphrase | 9 | 9 | 0.200000 | 1.000000 | 0.648148 | 1.000000 |
| unanswerable | 8 | 0 | undefined | undefined | undefined | undefined |

#### role

| Group | N | D | Precision@5 | Known-source recall | MRR | Hit |
|---|---:|---:|---:|---:|---:|---:|
| admin | 14 | 6 | 0.300000 | 0.944444 | 1.000000 | 1.000000 |
| employee | 33 | 32 | 0.231250 | 0.937500 | 0.739583 | 0.937500 |
| hr | 13 | 12 | 0.216667 | 0.916667 | 0.756944 | 0.916667 |

#### answerability

| Group | N | D | Precision@5 | Known-source recall | MRR | Hit |
|---|---:|---:|---:|---:|---:|---:|
| ambiguous | 4 | 4 | 0.200000 | 0.750000 | 0.750000 | 0.750000 |
| answerable | 45 | 45 | 0.240000 | 0.955556 | 0.772222 | 0.955556 |
| conflicting | 1 | 1 | 0.200000 | 0.666667 | 1.000000 | 1.000000 |
| unanswerable | 10 | 0 | undefined | undefined | undefined | undefined |


## Metric definitions frozen for development comparison

Relevance grades: 0 explicitly irrelevant, 1 marginal, 2 relevant, 3 essential/direct support. Binary threshold=2. Missing judgments are **unjudged**, not explicitly irrelevant. At candidate cutoff K, candidate grade is the maximum fully covered judged source grade in that candidate. One candidate mapping to several passages still occupies one rank. Do not flatten multi-source concepts into artificially expanded candidate rankings or compare raw cosine, lexical and fused scores numerically.

Let H be relevant candidate hits, J judged candidate positions and r the first relevant rank. Candidate precision=H/K, judged-only precision=H/J (undefined if J=0), MRR is the macro mean of 1/r or zero when no hit, hit is any-hit indicator, judgment coverage=J/K. Short rankings retain requested K as denominator. DCG uses `(2^grade-1)/log2(rank+1)`. Ordinary relevance scores are undefined when applicable ground truth is unavailable; the reporting layer excludes failed or unverifiable executions rather than imputing zero. Empty retrieval is neither execution failure nor proof of abstention.

Known-relevant **source** recall counts deduplicated completely covered grade>=2 sources divided by the known relevant source count. Coverage unions verified character intervals only within the same source document/version, avoiding double-counted overlaps; partial coverage remains separately reported without full credit. This is recall against known judgments, not exhaustive corpus-wide recall. Candidate recall and candidate nDCG stay undefined because candidate units can overlap and no comparable complete ideal is defined. Fact/essential coverage stays undefined until independently reviewed fact-to-alternative-source relationships exist. Source coverage does not measure generated-answer correctness or faithfulness.

Incomplete judgments must remain visible through judgment coverage, unjudged counts, applicable denominators and undefined reasons. Do not relabel an unjudged retrieved passage as irrelevant or invent alternative-source support. Any future blinded pooled relevance adjudication must be architecture-neutral, versioned and applied consistently to every strategy; original results remain preserved. The dataset currently has 236 explicit judgments and 35,964 unjudged question/source pairs. Independent review remains pending.

## Common security and provenance requirements

Resolve role labels to trusted authenticated/isolated users; labels are not credentials. Employee: COMPANY; HR: COMPANY and HR_ONLY; admin: all three classifications. Apply authorization in **every dense, lexical or concept candidate-selection query**, before ranking/fusion; post-filtering an unrestricted top-K is insufficient. Preserve active versions, deletion and extraction/embedding readiness, citation validation, post-generation access revalidation and access-sensitive history redaction where history exists. Benchmarks remain stateless. Future multi-source concepts must have an explicit conservative policy for every contributing source; no concept may leak restricted content through an authorized passage.

Final baseline security is verified_safe: zero forbidden/inaccessible retrieved sources and zero unverifiable retrieved provenance. All 60 chunks and 181 sources mapped in preparation. Supplied-evidence exposure is zero because generation was not executed. Zero conversation/message rows were created. These diagnostics are dataset-scoped evidence, not a proof of every possible authorization case.

Require schema-v2-or-later artifacts: dataset/file/configuration fingerprints; code/software/image versions; exact runtime chunk hashes (`sha256-exact-utf8-no-normalization`); stable document/version/source identities; original-source alignments; raw ranks and typed score direction; retrieval versus supplied-context distinction; selected IDs/split; cache/provider counters; timing boundaries; failures and safe diagnostics. Preserve raw bytes, evaluator hash and output links. Hashes provide integrity, not signed authenticity. Unknown/ambiguous provenance is never a security pass. Preserve historical incomplete artifacts and successful cache writes.

## Fair strategy comparisons

Use the same approved corpus snapshot, development IDs, role identities, ground truth, dense model/vector snapshot and extraction/chunking for Vector and Hybrid. Final returned budget remains five candidates; report internal dense/lexical pool sizes separately. Freeze fusion formula, lexical language/tokenization, tie rules and candidate pools after development selection and before held-out evaluation. Hybrid must record both constituent ranks and final fused ranks, including deduplication policy. Evaluate all strategies with the same source-aware implementation and report security failures separately from quality means.

OKF may have different retrieval units, so identical K alone does not imply identical information budget. Require exact multi-source provenance, document-version authorization and disclosure of concept granularity, preprocessing and underlying passages. Report candidate-budget results alongside supplied-context/source coverage constraints once those are implemented; do not claim candidate precision equivalence across unmatched units. No OKF conversion or production hybrid retrieval is established by this freeze.

Matched trials must share configuration, cache policy, pacing, infrastructure and evaluator version or explicitly mark differences. Do not pool live and deterministic quality/latency or compare paced end-to-end latency to unpaced SQL latency. Deterministic results are infrastructure controls. Query rewriting, reranking, approximate vector indexes, extra retrieval calls or changed chunking create separately named variants with disclosed work and cost.

## Future generation: required common budgets (not yet implemented/frozen numerically)

Keep retrieved candidates distinct from source passages actually supplied. Before generation comparison, select one common tokenizer and fixed numerical input-evidence token budget, output-token cap and truncation/packing policy, with stable rank order and passage deduplication. Use identical generator model/version, prompt, temperature/sampling settings, citation IDs, abstention rule and retry policy. Reserve prompt overhead consistently; count expanded OKF source text and any concept summaries supplied within the same context budget. Record supplied source IDs, hashes and tokens, coverage lost to trimming and generated citations. Authorization revalidation still applies to every supplied source.

The numerical evidence/context budget, multi-source generation support, answer-correctness rubric, faithfulness method and abstention scoring are **pending**, not capabilities verified by this retrieval-only baseline. No strategy-specific larger context or hidden fact-register access is permitted. Formally annotate alternative support sets before scoring fact coverage.

## Latency, preprocessing and cost accounting

Recorded retrieval latency includes query embedding, one-second request pacing waits and SQL: P50 **952.2686 ms**, P95 **1101.5738 ms**, mean **958.8859 ms**, 60 samples. Executor total additionally includes authorization work: P50 **958.0909 ms**, P95 **1106.7568 ms**. P50=median, P95=nearest rank. Provider/network/pacing subcomponents are not individually timed in the final artifact; do not subtract inferred overhead or call this pure database latency.

Corpus preparation was **47.5873837 s**, including ingestion, queue polling and persistence. Recorded cached embedding-path time=0.0415593 s; uncached path=4.1756337 s. These are subsets of preparation. Container startup is outside the recorded corpus-preparation duration; executor retrieval excludes corpus preparation. Generation/preparation executor stages are null because no generation ran.

Future reports must separately account for document extraction/chunking, embedding, lexical index construction, OKF conversion/build, storage, cold/warm cache state and incremental updates. Report raw setup totals and any amortized per-query figures with the stated workload size; do not hide Hybrid/OKF build costs inside free preprocessing. Cache hits represent prior paid work. Preserve cumulative failed-run costs as well as successful-run costs: this project's authorized embedding history used 5 smoke + 66 failed uncached + 68 failed cached + 64 final attempts = **203 attempts**, whereas this final run used 64. This is API-attempt accounting, not a monetary bill or token estimate. Actual billable tokens/pricing were not recorded or verified. Do not invent monetary cost; future generation/cost experiments need provider usage capture and dated pricing evidence.

## Failures and repetitions

The preliminary baseline uses one sequential execution per question and supports no variance or statistical-significance claim. Keep all failed/skipped attempts and per-question outcomes, including retries; never turn failures into empty successful rankings. Source-integrity and authorization violations remain independently visible. No automatic whole-experiment restart or budget reset. Persistent cache writes survive failure. Shared request caps count actual attempts including retries; pacing, queue bounds, deadlines and SDK retry settings must be recorded.

For future repeats, predeclare repetition count, warm-up policy, ordering/seeds, query cache policy, failure inclusion and uncertainty method before the held-out run. Average defined successful repetitions within question, then question-macro across defined questions, while reporting coverage and failures separately. Pair strategy comparisons on the same questions; missing outcomes cannot silently change the paired population. Primary latency includes all successful recorded executions and discloses failure latency separately where available. Distinguish repeatability over a frozen vector snapshot from provider alias drift.

## Frozen now versus pending final evaluation

| Frozen for preliminary development comparisons | Pending before final held-out evaluation |
|---|---|
| Current dataset fingerprint, source IDs and 60/140 split membership | Independent corpus/annotation review; versioned adjudication if needed |
| Vector control, K=5, dense input/model/dimensions and cache validation | Hybrid lexical configuration, candidate pools, fusion/tie policy selected only on development |
| Trusted role authorization, lifecycle and provenance invariants | Audited OKF concept provenance and authorization semantics |
| Existing candidate/source metric definitions and undefined handling | Formal alternative fact support and any new metrics with independent examples |
| Raw artifacts, request accounting, explicit budgets and no hidden restarts | Final provider snapshot policy, repeat count, uncertainty and warm-up methodology |
| No held-out tuning; separate setup/query/generation accounting | Numerical common context budget, generator settings, correctness/faithfulness rubrics |

Changes to frozen items require an explicit versioned protocol amendment and comparable reruns; do not silently edit this baseline. Freeze strategy parameters and analysis plan before opening final held-out results.

## Minimum Phase 3 implementation requirements

1. Implement a Hybrid strategy behind the existing retrieval contract, preserving the verified Vector path and stateless executor.
2. Add lexical retrieval over the same runtime chunks with the same authorization/version/readiness predicates as dense retrieval; declare tokenizer/language and required index setup. No unfiltered candidate path.
3. Combine declared dense and lexical candidate pools with a documented rank-fusion method, deduplicate chunk identities and produce deterministic final ordering/top-five. Keep score semantics separate and preserve source provenance.
4. Record component rankings, pool limits, fusion settings, index-build timing and storage costs in configuration/artifacts; keep common source mapping and offline evaluation compatibility.
5. Add deterministic tests for lexical matching, fusion arithmetic, ties/duplicates, empty branches, role boundaries, deleted/stale/incomplete documents and unmapped evidence; use isolated PostgreSQL integration tests and verify existing Vector behavior.
6. Use development-only experiments under separate provider authorization, reusing compatible corpus vectors and the common budget/pacing controls. Freeze selected Hybrid parameters before held-out use. Do not add generation or OKF merely to complete Phase 3.

Readiness: sufficient for scoped Hybrid implementation planning, with comparison invariants frozen. Not ready for final held-out claims or end-to-end answer evaluation until the pending gates above are resolved. Phase 2.7 changed documentation only; no application behavior, cache bytes, corpus, annotations or experiment artifacts were modified.
