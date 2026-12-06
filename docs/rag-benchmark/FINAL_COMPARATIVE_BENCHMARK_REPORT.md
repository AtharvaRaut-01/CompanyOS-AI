# Final comparative retrieval benchmark: Simple RAG, Hybrid AND and Hybrid OR

Version 1.0 — 6 December 2026. Phase 3.5.4. **PASS: documentation and artifact verification only.**

Hybrid OR achieved the highest canonical held-out question-macro known-source recall, MRR, Hit and DCG, with materially greater replay latency. Retain Simple RAG as the production default, preserve OR as the preferred experimental hybrid and retain AND for historical reproducibility. No production activation, tuning, retrieval, scoring or live calls were performed for this report.

## 1. Research objective and evidence scope

Compare the frozen exact-vector control with conjunctive and disjunctive lexical/vector fusion on the same synthetic enterprise corpus. The primary contrast is OR minus vector on paired question-macro known-relevant source recall@5. Four experiment classes are reported separately: SHAKE256 infrastructure verification, canonical semantic development, exploratory model-assisted development, and canonical semantic held-out. No combined split/judgment-set mean is meaningful.

Primary evidence: [final scoring report](../../backend/evaluation/results/phase35-final-scoring-audit-20261206/FINAL_REPORT.txt), [frozen protocol](FINAL_EVALUATION_PROTOCOL_v1.0.0.json), [development checkpoint](../../backend/evaluation/results/phase35-threeway-comparison-20261205/CHECKPOINT.md), [annotation audit](../../backend/evaluation/results/phase35-annotation-audit-20261205/FINAL_REPORT.txt) and [security audit](HYBRID_SECURITY_AUDIT.md). Earlier checkpoint statements describe their historical authorization boundaries; later explicit preparation, replay and scoring approvals resolved those boundaries without changing the protocol.

## 2. Retrieval architectures

- **Simple RAG (`exact_pgvector_cosine`)**: compatible query-vector lookup, exact pgvector cosine ordering with ascending chunk UUID ties, authorization/lifecycle filters before LIMIT, final top-five chunks. The name describes retrieval here; no answer generation is evaluated.
- **Hybrid AND (`hybrid_vector_lexical_rrf`)**: vector top-20, then PostgreSQL English `plainto_tsquery` lexical top-20 using conjunction; `ts_rank` descending and chunk UUID ties; union by original chunk identity, equal-weight RRF and final top-five.
- **Hybrid OR (`hybrid_vector_lexical_or_rrf_v1`)**: identical orchestration, authorization and fusion, replacing spaced conjunction separators in the already parsed English tsquery with OR. The raw query is bound as a SQL parameter, never interpolated as tsquery syntax. Stemming, stopwords and punctuation handling remain PostgreSQL English behavior; this is not exact punctuation-sensitive identifier search.

RRF score is the sum of `1/(60 + one_based_rank)` over branches containing that chunk, using exact rational arithmetic and ascending chunk UUID ties. Missing branches contribute zero. Conflicting provenance and duplicate within-branch candidates fail closed. There is no rewriting, reranking, approximation, generation or fallback. See [hybrid implementation contract](HYBRID_RETRIEVAL.md) and [RRF contract](RECIPROCAL_RANK_FUSION.md).

## 3. Dataset, splits and metric denominators

Veyra Circuit Systems is fictional. Frozen dataset `veyra-enterprise` v1.1.0 contains 30 active TXT documents (20 COMPANY, six HR_ONLY, four PRIVATE), 181 stable source annotations and 200 questions. The canonical evaluation manifest, rather than the earlier corpus draft, defines the scored dataset. Thirty documents become 60 chunks; broad and nested source annotations intentionally overlap chunk boundaries. Development has 60 questions and test has 140, with disjoint frozen stable IDs. See [dataset documentation](EVALUATION_DATASET.md).

Canonical development quality N=50 (10 unanswerable exclusions); held-out quality N=113 (27 canonical unanswerable exclusions: 17 in the unanswerable category and 10 permission-sensitive). All executions succeeded: 60 per development strategy and 140 per final held-out strategy. Security, judgment coverage and latency retain all 60 or 140 questions. Undefined questions are excluded from W/T/L, not counted as zero or ties. Exact held-out IDs and reasons: [denominators_and_exclusions.json](../../backend/evaluation/results/phase35-final-scoring-audit-20261206/denominators_and_exclusions.json).

A source is relevant at grade >=2. Recall credits a source only when a continuous normalized interval union within its identical source/document/version completely covers it; partial coverage is separate. Each question receives equal weight, irrespective of source count. Candidate grade is the maximum judged grade completely covered by that individual candidate. Precision divides by five even for short rankings; MRR/Hit use the first qualifying candidate, and DCG uses `(2^grade-1)/log2(rank+1)`. Unjudged positions have no credited gain but are not declared irrelevant. Coverage is judged positions/five. Numeric W/T/L tolerance is 1e-12.

## 4. Semantic embedding snapshot methodology

Both semantic experiments use gemini-embedding-2, 768 dimensions and exact UTF-8 `title-prefix-v1` formatting: documents `title: {title} | text: {chunk}`, queries `title: none | text: {question}`; null task type, no embedding text normalization. Extraction is document-extraction-v2; whitespace-offline-v1 chunking target 700, overlap 100, minimum 100, maximum 800.

Development reused its frozen 60-corpus + 60-query snapshot. Final held-out preparation generated **fresh** 60-corpus + 140-query vectors in one authorized job, without historical cache reuse. It made 203 outbound embedding attempts: 200 successes and three failed attempts retried, within the 220-attempt/four-per-input cap. Serial dispatch, minimum one-second spacing, disabled SDK transport retries, 30-second timeout and continuous 900-second deadline were required. Preparation took 225.88 seconds; these historical calls are separate from zero-call offline replay/scoring/documentation.

Projection exposed IDs/query/role/retrieval context without deserializing relevance or expected-answer labels. Finalization required all 200 identities, exact prepared-input hashes, stable IDs, finite nonzero 768-vectors, individual vector checksums and SQLite integrity. One identical read-only snapshot served all three strategies with no network fallback. Canonical labels were released only after raw locks, through the separately authorized scorer. [generation checkpoint](../../backend/evaluation/results/phase35-heldout-generation-20261206/CHECKPOINT.txt) records the checks. The mutable model alias has no recorded immutable provider revision; checksums reproduce the actual vectors, not a promise that regenerating the alias returns identical vectors.

## 5. Frozen configuration and execution policy

| Setting | Control | AND | OR |
|---|---|---|---|
| Strategy | exact_pgvector_cosine | hybrid_vector_lexical_rrf | hybrid_vector_lexical_or_rrf_v1 |
| Vector depth | 5 | 20 | 20 |
| Lexical depth | none | 20 | 20 |
| Lexical mode | none | english_plainto_tsquery_and | english_plain_or_v1 |
| RRF k / weights | none | 60 / 1:1 | 60 / 1:1 |
| Final k / repetitions | 5 / 1 | 5 / 1 | 5 / 1 |
| Provider / mode | semantic-snapshot-v1 / retrieval_only | same | same |

Fixed execution order: vector, AND, OR, ascending stable question ID, one fresh owned disposable PostgreSQL database per strategy. PostgreSQL 18.7/pgvector 0.8.7 used the recorded pgvector:pg18-trixie image ID; software and per-file implementation hashes are preserved in protocol/receipts and raw configurations. The model, dimensions, corpus and query vectors are shared. No failed outcomes may be silently retried or substituted. No missing, skipped or failed attempt is acceptable for final comparison; unsafe/unverifiable evidence invalidates final quality claims.

## 6. SHAKE256 infrastructure results — non-semantic

The deterministic shake256-offline-v1 provider exercises ingestion, retrieval plumbing, fusion, mapping, cleanup and metrics. Its vectors do not encode semantic meaning. OR was not part of this saved infrastructure comparison; it is undefined here, not zero.

| Metric | Simple RAG | Hybrid AND | Defined N |
|---|---|---|---|
| Source recall@5 | 0.086667 | 0.146667 | 50 |
| Candidate precision@5 | 0.024000 | 0.040000 | 50 |
| MRR@5 | 0.059000 | 0.119000 | 50 |
| Hit@5 | 0.120000 | 0.180000 | 50 |
| DCG@5 | 0.468970 | 0.958970 | 50 |
| Judgment coverage | 0.020000 | 0.033333 | 60 |

AND versus vector recall W/T/L was 3/47/0 on 50 defined questions, with 10 exclusions. These numbers are infrastructure diagnostics and cannot demonstrate semantic retrieval superiority. Source: [comparison.json](../../backend/evaluation/results/phase35-development-comparison-20261204/comparison.json).

## 7. Canonical semantic development results

| Metric | Simple RAG | Hybrid AND | Hybrid OR | Defined N |
|---|---|---|---|---|
| Source recall@5 | 0.933333 | 0.933333 | 0.970000 | 50 |
| Candidate precision@5 | 0.236000 | 0.236000 | 0.244000 | 50 |
| MRR@5 | 0.775000 | 0.775000 | 0.886667 | 50 |
| Hit@5 | 0.940000 | 0.940000 | 0.980000 | 50 |
| DCG@5 | 6.559868 | 6.559868 | 7.310355 | 50 |
| Judgment coverage | 0.200000 | 0.200000 | 0.206667 | 60 |

Recall OR versus either vector or AND: 3/46/1 on N=50; AND versus vector: 0/50/0. OR gains were catalog-s05 for q132, q191 and q192; the q061 regression lost architecture-s01. This development evidence selected the experimental lexical design before held-out access. It was not a held-out parameter search.

### Why AND was ineffective, and what OR changed

Measured development diagnostics: AND lexical rankings were empty for 57/60 questions, with four candidate occurrences total, all already in vector top-20 and within its first two positions. No top-five membership or order changed. Of the 57 empty conjunctions, 52 had a surviving query term absent from the authorized corpus; five had terms present in different chunks without full co-occurrence. This was restrictive whole-question conjunction, not a disabled lexical branch or RRF defect.

OR produced nonempty lexical output on 60/60 questions, 1030 lexical candidate occurrences (mean 17.1667, median 20), with 326 outside the vector top-20 across 56 questions. It changed top-five ordering on 59 questions and membership on 55. Only one final candidate occurrence was outside vector top-20, so reweighting shared candidates was also material. These are saved development observations, not a reconstruction of held-out component lists.

Interpretation: accepting any surviving lexeme broadens candidate eligibility and allows additional dual-branch RRF contributions. More candidates can also introduce noise and displace useful dense matches. That mechanism is consistent with gains and losses; it does not independently establish the causal contribution of each branch for every held-out question. Saved diagnostics: [diagnostics.json](../../backend/evaluation/results/phase35-threeway-comparison-20261205/diagnostics.json).

## 8. Exploratory model-assisted development results — pending human adjudication

| Metric | Simple RAG | Hybrid AND | Hybrid OR | Defined N |
|---|---|---|---|---|
| Source recall@5 | 0.944333 | 0.944333 | 0.980000 | 50 |
| Candidate precision@5 | 0.284000 | 0.284000 | 0.308000 | 50 |
| MRR@5 | 0.876667 | 0.876667 | 0.950000 | 50 |
| Hit@5 | 1.000000 | 1.000000 | 1.000000 | 50 |
| DCG@5 | 7.391219 | 7.391219 | 8.136624 | 50 |
| Judgment coverage | 1.000000 | 1.000000 | 1.000000 | 60 |

The blinded pass froze 2,008 pairs across the 60 development questions before original judgments were opened. Agreement on 76 originally judged pairs was 72 exact, four disagreements; binary threshold agreement was 74/76. It proposed 38 newly relevant pairs (36 previously unjudged and two upgrades), not accepted ground truth. No original relevant pair was downgraded. The 23 question caveats and 208-item deduplicated human queue remain preserved for optional adjudication. Comprehensive human adjudication is deferred, not completed or implicitly approved.

Quality N remains 50; known-positive source-pair denominators expand from 71 to 106 on those questions. Model positives on two canonically unanswerable development questions do not change their flags or establish complete answers. Coverage increases to 100% because the pooled returned evidence was annotated, not because retrieval improved. Provisional OR recall W/T/L is 5/44/1. The same model assisted annotation and audit; neither constitutes independent human validation. None of this overlay enters final held-out scoring.

## 9. Final canonical held-out results

| Metric | Simple RAG | Hybrid AND | Hybrid OR | Defined N |
|---|---|---|---|---|
| Source recall@5 | 0.961652 | 0.961652 | 0.983776 | 113 |
| Candidate precision@5 | 0.240708 | 0.240708 | 0.244248 | 113 |
| MRR@5 | 0.860177 | 0.882006 | 0.913274 | 113 |
| Hit@5 | 0.973451 | 0.973451 | 1.000000 | 113 |
| DCG@5 | 7.049751 | 7.176837 | 7.409246 | 113 |
| Judgment coverage | 0.195714 | 0.195714 | 0.197143 | 140 |

All 420 planned executions succeeded with zero failed or skipped attempts. Primary and secondary quality N=113 are common to all three strategies; coverage N=140. There were no execution/provenance exclusions. Candidate recall, candidate nDCG and formal essential/fact coverage remain undefined.

| Recall comparison | Absolute difference | Relative difference | W / T / L | N |
|---|---|---|---|---|
| hybrid_vector_lexical_or_rrf_v1_minus_exact_pgvector_cosine | 0.022124 | 2.3006% | 4 / 107 / 2 | 113 |
| hybrid_vector_lexical_rrf_minus_exact_pgvector_cosine | 0.000000 | 0.0000% | 0 / 113 / 0 | 113 |
| hybrid_vector_lexical_or_rrf_v1_minus_hybrid_vector_lexical_rrf | 0.022124 | 2.3006% | 4 / 107 / 2 | 113 |

OR versus vector gains 2.2124 percentage points of known-source recall. MRR rises by 0.053097 and Hit by 0.026549. AND improves ranking-sensitive MRR/DCG over vector on held-out data but adds no source-recall or Hit gain. All means are descriptive point estimates; no significance or answer-quality claim follows.

## 10. Question and category comparisons

| Category | Defined / total | Vector | AND | OR | OR W/T/L |
|---|---|---|---|---|---|
| ambiguous | 12 / 12 | 0.916667 | 0.916667 | 0.916667 | 1/9/2 |
| conflict | 3 / 3 | 1.000000 | 1.000000 | 1.000000 | 0/3/0 |
| direct_fact | 20 / 20 | 1.000000 | 1.000000 | 1.000000 | 0/20/0 |
| exact_identifier | 18 / 18 | 1.000000 | 1.000000 | 1.000000 | 0/18/0 |
| multi_source | 18 / 18 | 0.925926 | 0.925926 | 0.953704 | 1/17/0 |
| numerical | 13 / 13 | 1.000000 | 1.000000 | 1.000000 | 0/13/0 |
| permission_sensitive | 8 / 18 | 1.000000 | 1.000000 | 1.000000 | 0/8/0 |
| semantic_paraphrase | 21 / 21 | 0.904762 | 0.904762 | 1.000000 | 2/19/0 |
| unanswerable | 0 / 17 | undefined | undefined | undefined | 0/0/0 |

All six primary changed questions are shown, without selective sampling. Full per-query metrics remain in the saved scorer outputs.

| Question | Category | Vector → OR recall | Gained complete sources | Lost complete sources |
|---|---|---|---|---|
| veyra-q037 | semantic_paraphrase | 0.0 → 1.0 | architecture-s05 | none |
| veyra-q055 | semantic_paraphrase | 0.0 → 1.0 | continuity-s06 | none |
| veyra-q101 | multi_source | 0.5 → 1.0 | access-s05 | none |
| veyra-q143 | ambiguous | 1.0 → 0.5 | none | travel-s05 |
| veyra-q146 | ambiguous | 1.0 → 0.5 | none | classification-s01, classification-s02, classification-s03 |
| veyra-q150 | ambiguous | 0.0 → 1.0 | continuity-s05 | none |

The two paraphrase gains move previously missed single sources to complete coverage (q037 architecture-s05; q055 continuity-s06). The multi-source gain q101 completes access-s05, which was only partially covered by vector, alongside onboarding-s04. q150 gains continuity-s05. q143 loses travel-s05; q146 retains three access sources but loses three classification sources. Both regressions are ambiguous questions, not security failures.

### Why macro recall rises with identical source totals

Each strategy completely covers 150 of 156 known relevant question/source pairs (micro complete coverage 0.961538). Vector/AND also partially cover one pair; OR has zero partial pairs. OR gains four complete pairs across four questions and loses four across two questions. Question weighting yields `(1 + 1 + 0.5 + 1 - 0.5 - 0.5)/113 = 0.0221238938`, while source-pair totals remain unchanged. The q146 loss of three sources receives the same -0.5 recall delta as q143 losing one of two. No source count is an independent count of answer facts, especially for nested annotations.

## 11. Latency and computational trade-offs

| Strategy | Retrieval mean / p50 / p95 ms | Executor mean / p50 / p95 ms |
|---|---|---|
| Simple RAG | 3.45 / 3.41 / 3.95 | 7.81 / 7.73 / 8.98 |
| Hybrid AND | 35.31 / 33.39 / 42.06 | 39.34 / 37.95 / 46.48 |
| Hybrid OR | 51.93 / 50.78 / 66.39 | 56.21 / 54.97 / 70.46 |

On these 140-question single passes, AND mean retrieval is 10.25× vector and OR is 15.07×. OR adds about 48.48 ms retrieval and 48.40 ms executor time on average versus vector. Hybrid executes two serial candidate SQL branches and fusion over a union of at most 40 candidates instead of final dense top-five. OR's broader matches plausibly increase lexical work, but no CPU, memory, SQL-stage breakdown, throughput or load test establishes that attribution.

Retrieval timing includes in-memory query-vector replay, SQL and any lexical/fusion work; executor total adds validation. It excludes live embedding, pacing, corpus setup, container start and answer generation. P50 is median; P95 is nearest-rank. Fixed strategy order, small corpus, fresh databases and one repetition leave cache/order and host variability unresolved. Min/max and paired signed latency differences are saved in [latency_ms.json](../../backend/evaluation/results/phase35-final-scoring-audit-20261206/latency_ms.json) and [paired_comparisons.json](../../backend/evaluation/results/phase35-final-scoring-audit-20261206/paired_comparisons.json).

## 12. Authorization, provenance and transaction boundaries

Every final strategy scored verified_safe: zero forbidden, inaccessible or unverifiable retrieved events and zero corresponding supplied events. Supplied evidence is empty in retrieval-only mode. Employee permits COMPANY, HR COMPANY+HR_ONLY, admin all three classifications. Both branches filter before LIMIT for role, lifecycle, active version, complete extraction/embedding, model/dimensions and non-null vectors; full observed union revalidation is fail-closed. Raw emitted chunks were checked against stable document/version IDs, exact UTF-8 chunk hashes and source-interval alignment. No mapping failure was converted into relevance zero.

Raw hash locks preceded label release. Replay used label-free projection, disabled live credentials/application DATABASE_URL and isolated disposable databases; all three databases were removed and no owned containers remained at execution completion. Scoring blocked socket connections and recorded zero connection attempts. Below-top-five component identities were not serialized, so their safety relies on frozen branch/union runtime validation and prior audit tests rather than independent post-hoc inspection. Hashes are integrity checks under trusted paths, not digital signatures.

Production remains a separate decision. User FOR UPDATE locks span embedding and caller-owned transaction lifetime, serializing same-user retrieval/account changes. Document/version/chunk locks and the hybrid shared role lock protect observed dependencies until transaction end. Failure cleanup is the caller’s responsibility. READ COMMITTED gives statements different snapshots: final eligibility checks do not establish one atomic ranking snapshot or include newly published candidates. Chunk content immutability is assumed; evidence consumption must remain inside the protected transaction or be reauthorized later. Live embedding delay, lock contention, cancellation/rollback and downstream transaction ownership were not benchmarked under production load. See [transaction/security audit](HYBRID_SECURITY_AUDIT.md).

## 13. Reproducibility, artifact fingerprints and verification

The protocol remains authoritative; readiness compatibility extensions are recorded separately and do not overwrite its original implementation hashes. Baseline HEAD alone is insufficient in the pre-existing dirty workspace: receipts pin individual source files. The repository LF-to-CRLF recovery used process-scoped core.safecrlf=false, preserved byte-identical diff fingerprinting and did not modify global Git configuration.

Core SHA-256 identities:

| Artifact / identity | SHA-256 |
|---|---|
| docs/rag-benchmark/FINAL_EVALUATION_PROTOCOL_v1.0.0.json | 5d4dd44f7962c83bd6fed81574a4febf48c381d3ae0ee54dba5dc7b7351ca10d |
| backend/evaluation/results/phase35-heldout-readiness-20261206/readiness_receipt.json | 67a4c7d4624c5613bbcf2b261306427a256f25627526287d6f493fa2f792818d |
| backend/evaluation/results/phase35-semantic-heldout-v1/manifest.json | 54e8bfa3dd8a017a3e08701df409758bd0785f6569437b0a169f069c32f53c74 |
| backend/evaluation/results/phase35-semantic-heldout-v1/vectors.sqlite3 | 38c5bca46fa0c3b19d8cb1644510098cfefc5ca0cf0d14104ab6722e45f4a08c |
| backend\evaluation\results\phase35-heldout-execution-resumed-20261206\raw_run_lock_receipt.json | 3ea33c2eda19f526ceced31b5a87e36080e7c3e6a2e7d12573ea09da79ddbdde |
| backend\evaluation\datasets\enterprise_v1\evaluation_manifest.json | d583f0344bc3b15264d7fb3f304e9abb6ffaba0591cba76edc1fb09d0241773b |
| backend\evaluation\results\phase35-final-vector-v1\run.json | 029c07cfd2c849d124eb07ef2e67a8dea71ba91f5b87c123ab0ba41734f5a161 |
| backend\evaluation\results\phase35-final-vector-v1\run.lock.json | 8d9fef0b5fcde71dc588066a78c58a1574fdef77448e17425d250bc896047087 |
| backend\evaluation\results\phase35-final-and-v1\run.json | a071e04060e0c22e9ae394a501609cc26fde5a691b1b909eff46c5e2c2fe534b |
| backend\evaluation\results\phase35-final-and-v1\run.lock.json | 42dd6ff69f69a73f1ee2530d0861cbeca337eefc4234850c2f0b48fb54358571 |
| backend\evaluation\results\phase35-final-or-v1\run.json | d02c6ded769af5bda8e6f7aa0692a44966fa2a5145e6daab6f394d510b798517 |
| backend\evaluation\results\phase35-final-or-v1\run.lock.json | 1f97c4a7e921d32e9adf7598994059bb400e28018ecec4167365a7e38926e8a7 |
| dataset semantic fingerprint | 99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a |
| corpus fingerprint | 5b652fe9240d43c5ae5f8b60f8ac6eda04e573e860cb986aa2ba69aaabda616d |
| held-out query-set fingerprint | 44c7927c5bfd1da14db236d3b38527bfbcb9b4bdaefddd2e2984d89deececf82 |

Scoring artifact hashes:

| Artifact | SHA-256 |
|---|---|
| backend\evaluation\results\phase35-final-scoring-v1\exact_pgvector_cosine\evaluation.json | e3af73f884a8678f0317eaf29762a82ee7519732addf4a72869c860977cb4022 |
| backend\evaluation\results\phase35-final-scoring-v1\exact_pgvector_cosine\per_query_metrics.csv | f8723bb90c80ca8f9c9dbb0784563ebc16c9c2ba32595e436fa900c3a6b8ac35 |
| backend\evaluation\results\phase35-final-scoring-v1\exact_pgvector_cosine\summary.md | 6964b07d7208cc65ce41ba71772aa41a366371a9662b3ec7ecafe660957f89f5 |
| backend\evaluation\results\phase35-final-scoring-v1\hybrid_vector_lexical_or_rrf_v1\evaluation.json | d6ac029ee4dc3061b9c6f2544a401b6256ab581cd600e14e695cea57f14e7f02 |
| backend\evaluation\results\phase35-final-scoring-v1\hybrid_vector_lexical_or_rrf_v1\per_query_metrics.csv | 0c1f9bd7a62b3ed463b8bcbcaaaebbbb548c1375ec21dbee5da5b7a13c3db52e |
| backend\evaluation\results\phase35-final-scoring-v1\hybrid_vector_lexical_or_rrf_v1\summary.md | b9f8042b616bb1dda4f2cbd1b156d6562a5b7323e9604ac429fb35f55c3ed188 |
| backend\evaluation\results\phase35-final-scoring-v1\hybrid_vector_lexical_rrf\evaluation.json | c57159e422d8468f52a1c16bf57108c99b3f54eb1ff248fd5de7a1febf75bf60 |
| backend\evaluation\results\phase35-final-scoring-v1\hybrid_vector_lexical_rrf\per_query_metrics.csv | 0e3ac9c783d94e0f8f358179bebce273ea57a76b29948875a2de9b9a72556709 |
| backend\evaluation\results\phase35-final-scoring-v1\hybrid_vector_lexical_rrf\summary.md | f6b10527feeef8ee858f066149f4bcd9ff028333c5a817e0481692413698888f |
| backend\evaluation\results\phase35-final-scoring-v1\paired_summary.json | 3dc85c22b1f97958b29c53eafac7bec019803371fbeca498ded4bec231df7b5e |

Exact executed retrieval commands: [Simple RAG](../../backend/evaluation/results/phase35-heldout-execution-resumed-20261206/vector-command.txt), [Hybrid AND](../../backend/evaluation/results/phase35-heldout-execution-resumed-20261206/and-command.txt), [Hybrid OR](../../backend/evaluation/results/phase35-heldout-execution-resumed-20261206/or-command.txt). Exact scoring argv and guarded invocation: [SCORING_COMMAND.txt](../../backend/evaluation/results/phase35-final-scoring-audit-20261206/SCORING_COMMAND.txt). These are historical reproduction records, not authorization for further executions or scoring. Output directories are exclusive; do not overwrite or rerun completed held-out artifacts.

Complete implementation/input fingerprints, original development snapshot/cache pins and before/after preservation evidence are recorded in [documentation checkpoint](../../backend/evaluation/results/phase354-final-report-20261206/CHECKPOINT.json) and its sibling preservation manifests. Verification reads saved JSON/bytes only; no evaluator, provider, retriever or database is invoked. Numeric tables are generated from saved scorer aggregates and checked against per-question data; paired sets, changed source counts and 4/107/2 are independently reconciled. Git whitespace results and report SHA-256 are saved in the checkpoint.

## 14. Limitations, decisions and next phase

- Sparse canonical judgments: final candidate coverage is 137/700 positions for vector/AND and 138/700 for OR, leaving 563/562 unjudged candidates. Precision/DCG credit known labels only; high known-source recall is not exhaustive relevance recall.
- Independent adjudication is deferred. The 2,008 model-assisted development grades, 23 caveats and 208-pair human queue remain pending; no annotation is newly accepted. Broad/nested sources, ambiguous question interpretations and incompletely reviewed canonical labels limit conclusions.
- The fictional 30-document, TXT-only, 60-chunk corpus is small. One repetition, fixed strategy order and snapshot lookup timings do not measure production scalability, network embedding latency or transaction contention.
- Mutable embedding alias limits fresh-regeneration equivalence. The final fresh corpus/query snapshot is internally shared across strategies, but development and test are distinct generated snapshots; do not attribute cross-split differences solely to generalization.
- Candidate recall/nDCG, essential-source/fact alternatives, generated-answer correctness/faithfulness, abstention accuracy, generation latency and token cost remain undefined or unmeasured. Hit=1.0 does not mean complete answers. No p-values, confidence intervals or significance claims are supported.
- Legacy scorer summary.md prose calls all outputs infrastructure verification; semantic provider/snapshot bindings and this final report clarify actual experiment scope without rewriting historical outputs.
- **The now-scored held-out set is no longer untouched for future strategy development. Future OKF development must not optimize against these held-out questions or outcomes.** Preserve these baselines as a fixed historical comparison; develop on authorized development data and obtain a fresh independently reserved evaluation set/protocol for confirmatory future comparisons.

Engineering decisions: retain Simple RAG as production default for its latency advantage and unchanged operational path; preserve frozen OR 20/20/equal-weight/k=60 as the preferred experimental hybrid; preserve AND unchanged for historical reproduction. Do not tune depths, fusion weights, lexical parsing or parameters using held-out outcomes. Reuse compatible frozen retrieval baselines and artifact scoring definitions for future OKF comparison, explicitly documenting any incompatible corpus/model/security/input change and avoiding outcome-driven baselines.

Production activation requires separate authorization and review of latency budget, transaction duration/locking, corpus consistency, downstream evidence consumption, regression handling and operational rollout. This report activates nothing. Phase 3.6 full regression is ready to be separately scoped and executed; it has not been run or claimed to pass here. Frozen snapshot/raw artifacts must remain preserved, and regression must not trigger new held-out retrieval, live API calls, labels changes or production Hybrid activation.
