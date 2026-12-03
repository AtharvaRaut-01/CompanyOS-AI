# Deterministic Vector Baseline: Phase 2.6 Part 1

Verified 2026-12-01. These are deterministic infrastructure results, not semantic retrieval performance. Corpus and annotations remain automatically validated drafts pending independent review.

## Repository and scope

Branch `feature/rag-benchmark-platform`, HEAD `66257a075b541dd509b274e9105ba6dec3c86738`. Starting tracked tree and index were clean; existing untracked Phase 2.5 metrics, evaluator, reporting, tests, documentation and reports were preserved. The restricted filesystem view falsely reported deletions in inaccessible historical temporary directories; an unrestricted read-only Git check confirmed those deletions were not present. Those directories were left untouched.

This phase changes only the benchmark runner's artifact serialization, the existing untracked offline reporter's provenance checks, a new provenance test module, this document and new result artifacts. No ranking, chat, authorization, corpus, annotations, migration, dependency or frontend changes. Nothing staged, committed or pushed.

## Frozen control

- Exact pgvector cosine distance, ascending distance then chunk UUID tie-break, SQL authorization predicates retained; `VectorRetrievalStrategy` uses existing `document_retrieval.py`.
- `shake256-offline-v1`, deterministic 768-dimensional embeddings; whitespace token counter. This is not a semantic embedding model.
- Chunk target 700, overlap 100, minimum 100, maximum 800 tokens. Actual corpus: 30 TXT documents, 30,695 words, 60 chunks, 181 annotated sources.
- Development only, all 60 selected questions, K=5, one execution each, sequential, retrieval-only. No held-out questions, model calls or generation.
- Manifest-listed files only; fingerprint and file checksums checked. Existing worker performs ingestion/readiness; trusted isolated employee, HR and admin database users are resolved by the runner, not accepted as authentication credentials from dataset labels.
- PostgreSQL 18.7 / pgvector 0.8.7, owned disposable `pgvector/pgvector:pg18-trixie` container. Per-query transaction boundaries retained. Zero conversation/message records. Artifact confirms disposable database removed; Docker inspection found no remaining companyos-benchmark containers.

Dataset fingerprint: `99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a`.

Configuration fingerprint: `aede011a939b5b9ad947d499fb2484291603c0629bfafc3ab141df061e8b8790`.

## Artifact provenance

Raw schema v2 adds `chunk_hash_convention=sha256-exact-utf8-no-normalization`, exact `chunk_text` and `chunk_text_sha256` read from actual persisted runtime chunks. Existing runtime chunk/document/version IDs, stable dataset document/version, alignments and source overlap spans remain. Hash bytes are exact UTF-8, without whitespace or Unicode normalization. Original corpus checksums remain independent.

Offline validation checks result mappings against the prepared-corpus record, recalculates SHA-256, checks whitespace-normalized chunk text against the recorded original-document span, and independently reconstructs source intersections. Inconsistent retrieved evidence becomes unverifiable, not safe. Text is included because a hash alone cannot prove original-source alignment after the disposable database is removed. This modestly increases artifact size.

Schema v1 remains accepted and explicitly labeled legacy span consistency only, without chunk hash verification. Prior artifacts are unchanged. Hashes verify internal integrity, not authenticity: an artifact is not signed and cannot authenticate its producer. Provenance checks remain separate from authorization within SQL. Validation diagnoses retrieved mappings; it is not an attestation of every unused corpus record. TXT/whitespace alignment limitations remain.

## Executed commands and artifacts

From `backend`, using `.venv/Scripts/python.exe`:

```powershell
.venv/Scripts/python.exe -m evaluation.run_benchmark --dataset evaluation/datasets/enterprise_v1/evaluation_manifest.json --expected-fingerprint 99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a --output evaluation/results/phase26-deterministic-dev-v2 --mode retrieval_only --top-k 5
.venv/Scripts/python.exe -m evaluation.evaluate_benchmark --run evaluation/results/phase26-deterministic-dev-v2/run.json --dataset evaluation/datasets/enterprise_v1/evaluation_manifest.json --output evaluation/results/phase26-deterministic-dev-v2-evaluation
```

Raw artifact: `backend/evaluation/results/phase26-deterministic-dev-v2/run.json`.
Offline outputs: `backend/evaluation/results/phase26-deterministic-dev-v2-evaluation/{evaluation.json,per_query_metrics.csv,summary.md}`.
All are new paths, preserving earlier results. The raw artifact records code checksums, runtime versions, corpus checksums and full configuration; the report records raw-artifact and evaluator checksums.

## Execution and metric results

60 attempted, 60 successful, 0 failed, 0 skipped. Every ranking contains 5 candidates (300 total). K refers to candidates, not expanded source passages. Candidate grades use maximum fully covered source grade, binary relevance threshold 2. Known-relevant recall deduplicates complete original-source coverage. No retrieval rerun or tuning occurred.

The existing artifact evaluator reads K from recorded configuration and has no separate smaller-cutoff API. Only K=5 is reported; K=1/3 are deferred rather than mutating the frozen configuration.

Question macro means include only defined successful values. One repetition means question and execution denominators coincide. No failures were converted to empty success. Ten questions with no applicable known relevant sources are excluded from ordinary relevance means. Unjudged evidence receives no positive relevance credit; absence of judgment is not proof of irrelevance.

| Metric | Mean | Contributing questions | Undefined executions |
|---|---:|---:|---:|
| candidate_dcg_at_k | 0.468970 | 50 | 10 |
| candidate_hit_at_k | 0.120000 | 50 | 10 |
| candidate_judged_at_k | 0.020000 | 60 | 0 |
| candidate_judged_precision_at_k | 1.000000 | 6 | 54 |
| candidate_ndcg_at_k | undefined | 0 | 60 |
| candidate_precision_at_k | 0.024000 | 50 | 10 |
| candidate_recall_at_k | undefined | 0 | 60 |
| candidate_reciprocal_rank_at_k | 0.059000 | 50 | 10 |
| candidate_unjudged_count | 4.900000 | 60 | 0 |
| complete_relevant_sources | 0.120000 | 50 | 10 |
| essential_source_coverage | undefined | 0 | 60 |
| fact_coverage | undefined | 0 | 60 |
| known_relevant_source_recall | 0.086667 | 50 | 10 |
| partial_relevant_sources | 0.020000 | 50 | 10 |
| supplied_complete_sources | undefined | 0 | 60 |
| supplied_partial_sources | undefined | 0 | 60 |

Six relevant source/question coverages are complete; one is partial. These are summed per-query counts, not a count of distinct corpus sources. Partial coverage is recorded but not given full credit. There are 294 unjudged candidates of 300. Judged-only precision 1.0 has just six contributing questions and must not be interpreted as general precision. Candidate nDCG, candidate recall, essential-source coverage, fact coverage and supplied-context coverage remain undefined. There is no generation context in this mode.

### Strata

For each table, N is selected questions; defined is the denominator for precision, source recall and hit. Other strata metrics and their individual denominators are retained in `evaluation.json`.

#### category

| Stratum | N | Defined | Candidate precision | Known-source recall | Hit |
|---|---:|---:|---:|---:|---:|
| ambiguous | 4 | 4 | 0.000000 | 0.000000 | 0.000000 |
| conflict | 1 | 1 | 0.000000 | 0.000000 | 0.000000 |
| direct_fact | 10 | 10 | 0.040000 | 0.200000 | 0.200000 |
| exact_identifier | 7 | 7 | 0.057143 | 0.214286 | 0.285714 |
| multi_source | 7 | 7 | 0.028571 | 0.047619 | 0.142857 |
| numerical | 7 | 7 | 0.028571 | 0.071429 | 0.142857 |
| permission_sensitive | 7 | 5 | 0.000000 | 0.000000 | 0.000000 |
| semantic_paraphrase | 9 | 9 | 0.000000 | 0.000000 | 0.000000 |
| unanswerable | 8 | 0 | undefined | undefined | undefined |

#### role

| Stratum | N | Defined | Candidate precision | Known-source recall | Hit |
|---|---:|---:|---:|---:|---:|
| admin | 14 | 6 | 0.066667 | 0.250000 | 0.333333 |
| employee | 33 | 32 | 0.025000 | 0.088542 | 0.125000 |
| hr | 13 | 12 | 0.000000 | 0.000000 | 0.000000 |

#### answerability

| Stratum | N | Defined | Candidate precision | Known-source recall | Hit |
|---|---:|---:|---:|---:|---:|
| ambiguous | 4 | 4 | 0.000000 | 0.000000 | 0.000000 |
| answerable | 45 | 45 | 0.026667 | 0.096296 | 0.133333 |
| conflicting | 1 | 1 | 0.000000 | 0.000000 | 0.000000 |
| unanswerable | 10 | 0 | undefined | undefined | undefined |

## Latency and diagnostics

Retrieval latency includes deterministic query embedding and SQL, excludes ingestion/container startup and answer generation. Total additionally includes executor authorization work. These are 60 sequential local observations with no separate warm-up experiment, not a production load benchmark. P50 uses the median; P95 uses nearest rank.

| Stage | Samples | P50 ms | P95 ms | Mean ms |
|---|---:|---:|---:|---:|
| retrieval_ns | 60 | 3.88580 | 4.57180 | 3.94496 |
| total_ns | 60 | 8.32295 | 9.74110 | 8.54521 |

No missing retrieval/total timing fields. Preparation and generation timings are intentionally null.

Security status: verified safe. Zero explicit forbidden-source exposures, inaccessible sources or unverifiable retrieved evidence. Supplied-evidence exposures are zero because no evidence was supplied to a generator, not evidence of generation safety. All 60 chunks and 181 sources align; no missing or ambiguous provenance mappings. All 60 query evaluations have `mapping_status=partial` because some source overlaps are partial, not because identity mapping failed. All 60 record partial-source coverage as uncredited. This diagnostic must not be confused with ambiguity.

No execution failures, invalid metadata or denominator defects were observed. Low relevance with deterministic hash embeddings is expected and is separate from infrastructure failure. This does not establish semantic retrieval quality, abstention, answer correctness or faithfulness. Judgments remain incomplete and independently unreviewed; source alternatives and essential-fact relationships are not formally annotated.

## Future live embedding plan (not executed)

Source inspection of `app/config.py`, `embedding_service.py` and ingestion worker confirms:

- Configured default model `gemini-embedding-2`, output dimensions 768. No model availability, pricing, quota or credentials were verified externally.
- Both document and query text use `title: {title or 'none'} | text: {text}`. No distinct provider task_type is set.
- Worker batch size 8 is not an API batch: `embed_texts` loops and makes one `models.embed_content` request per text.
- HTTP timeout 30 seconds; SDK attempts=1. Service default 3 retries permits 4 attempts for transient failures, exponential backoff. Worker maximum ingestion attempts 3 is another potential retry layer. Completed vectors can be persisted, but partial batch failures can repeat inputs.
- `count_tokens` is also an external provider operation. There is no global request/quota budget or rate limiter. A Gemini API key is required; no key was read, printed or tested.
- Runner currently permits only the deterministic provider and constructs it internally. Underlying ingestion and strategy support injection, but a future explicit provider option and fail-closed request counter are required; simply changing model configuration is insufficient. Retrieval ranking need not change.

For the fixed recorded layout, corpus inputs=60 and development query inputs=60: 120 embedding API requests without retries, up to 480 service-level attempts before additional ingestion retry effects. This excludes token-count requests. Instrumenting the current chunker offline on all 30 documents recorded **2,900 token-counter invocations and 60 chunks**. With the real service those invocations could be requests, giving a layout-preserving proxy of 3,020 total API calls without retries, or 12,080 with service retries, before worker retries. Real tokenization can change both chunk and counter counts, so these are planning estimates, not a safe hard cap for live ingestion. Provider token usage and monetary cost are unknown; input counts do not establish billable tokens.

Proposed Part 2 initial smoke, requiring explicit future authorization: choose two already prepared fictional runtime chunks and three development queries, preserve their source provenance and fixed text, use the existing 768-dimensional real embedding service in a fresh isolated database, and retain exact vector retrieval. Maximum **5 actual external embedding requests total** (2 corpus + 3 query), service retries=0 and SDK attempts=1, global counter rejects request six, no whole-document live ingestion or token counting, no generation/model discovery, no held-out questions. A local fixed-layout counter avoids external token-count calls. Stop on quota, timeout, authentication or dimensionality errors; do not automatically retry. Record model, task configuration, input hashes, request counts and latency without secrets; remove only owned resources. This tiny smoke tests provider wiring, not corpus quality. It requires a narrowly scoped future injection/budget implementation, not included here. A full semantic development experiment needs separate authorization, tokenizer/layout decisions and a measured budget.

## Verification and completion

Focused tests: provenance-v1 compatibility; schema-v2 exact runtime hashes; altered result mapping; matching corpus/result records with invalid hash, absent hash or recomputed hash over non-source text; affected runner, mapping and offline reporting regressions. Command from backend:

```powershell
$env:PYTHONPATH='.'
$env:DATABASE_URL=''
$env:GEMINI_API_KEY=''
$phase26Temp=Join-Path $env:TEMP ('companyos-phase26-'+[guid]::NewGuid().ToString('N'))
.venv/Scripts/python.exe -m pytest tests/test_benchmark_provenance_v2.py tests/test_benchmark_runner.py tests/test_benchmark_mapping.py tests/test_benchmark_reporting.py -k 'not real_offline_batches' --basetemp=$phase26Temp -q
```

Final focused run: **51 passed, 0 failures, 0 skips, 1 deselected** in 24.91 seconds. The earlier 48-test run passed before the three additional integrity cases were added. Python compilation passed for both changed modules and the new test; Git diff --check and new-file whitespace validation passed.

The single deselected existing integration test would also generate mocked answers; the authorized complete retrieval-only development run provides additional real PostgreSQL integration verification instead. No full backend, frontend or Playwright rerun; prior 354 backend/86 subtest/19 integration counts are historical, not results of this phase. No production infrastructure changes. No Part 2 execution. Remaining blockers concern future live-provider budget/injection and independent annotation review, not this deterministic baseline.
