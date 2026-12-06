# Phase 2.6 Part 2: live embedding readiness

Status: authorized bounded live smoke completed on 2026-12-01. Outbound embedding attempts in this phase: **5**; all succeeded. Branch `feature/rag-benchmark-platform`; starting HEAD `66257a075b541dd509b274e9105ba6dec3c86738`. Existing uncommitted Phase 2.6 Part 1 and untracked Phase 2.5 work were preserved.

## Architecture and controls

The runner adds explicit `gemini-live` provider selection, `--live-opt-in`, `--maximum-requests` (1?5), explicit source document IDs and development question IDs. Default remains `shake256-offline-v1`. Live mode accepts retrieval only, one repetition and at most two documents/three questions; it rejects held-out execution and generation. A preflight counts chunks with the existing chunker and local whitespace counter, checks the input count against the request budget and requires a configured key before container creation. It reads only manifest-backed fictional TXT files. Actual ingestion still uses the existing worker, lifecycle checks and isolated database; `VectorRetrievalStrategy` still uses the permission-filtered exact cosine SQL and stable UUID tie-break. Three trusted isolated role identities are provisioned. Conversation and message rows are checked to be zero.

The injected `BudgetedGeminiEmbeddingService` subclasses the application `GeminiEmbeddingService` and delegates embedding calls to it. The adapter wraps `client.models.embed_content`, reserves a budget unit before each SDK call and records attempts, successes, failures and prevented calls. Application-level retries pass through this wrapper and consume budget. The installed Google SDK's `HttpRetryOptions(attempts=1)` means one HTTP attempt including the original request; its installed source was inspected. The service retains its 30-second request timeout and at most three application retries by default. Once the cap is reached, a non-retriable budget error prevents another SDK dispatch. The local whitespace counter avoids unbudgeted `count_tokens` network calls and preserves the deterministic phase's 60-chunk layout; it is not Gemini token accounting. The adapter rejects zero-magnitude vectors; the existing service checks 768 dimensions and finite numeric values. The runner's empty database and owned-container attestation remain in force. Budget counters are included in artifacts after corpus preparation and on subsequent persistence. The runner registers the provider before corpus upload and keeps its counters even if preparation later fails. Failures before provider construction have no outbound attempts and no provider counters.

Configured default model: `gemini-embedding-2`, mutable provider alias, 768 output dimensions. Documents and queries both use `title: {title or 'none'} | text: {text}` with `output_dimensionality=768` and no `task_type`; there is no separate document/query task setting. The model identifier is recorded in run configuration and checked against persisted document version identity. A different document/query model would fail version filtering. The key comes from existing `Settings` configuration and is neither printed nor included in artifact JSON. Provider pricing, quota and model availability have not been checked. No generation service is called in retrieval-only mode.

Artifact schema v2 retains exact runtime chunk text hashes and original-source mappings. Live configuration records provider mode, model, task setup, dimensions, scope, request cap and fingerprint. Artifact records corpus preparation duration, per-query retrieval latency, and request counters. No deterministic and live vectors share a corpus because every run owns a fresh disposable database. A smoke subset is a wiring test; its offline relevance metrics do not represent full-corpus quality.

## Authorized bounded smoke: completed

Selected manifest document: `strategy` (PRIVATE, two chunks under the frozen 700/100/100/800 whitespace-token chunker). Selected development questions: `veyra-q007` (employee), `veyra-q004` (HR), `veyra-q029` (admin). Expected embedding inputs: **2 document chunks + 3 queries = 5**. Existing service sends one embedding input per SDK request. Maximum **5 outbound attempts including retries**. Any retry consumes a slot, so a transient failure can prevent later questions; it cannot expand the cap. No token-count, generation, discovery or credential-check request is planned. The private document gives employee/HR denial and admin access through the same SQL policy; the three selected questions are not a retrieval-quality sample. At most one private document is ingested. Preflight checks expected chunks and selected questions before Docker creation.

The exact proposed command, from `backend`, after explicit authorization and a securely configured `GEMINI_API_KEY`:

```powershell
.venv/Scripts/python.exe -m evaluation.run_benchmark --dataset evaluation/datasets/enterprise_v1/evaluation_manifest.json --expected-fingerprint 99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a --output evaluation/results/phase26-live-smoke-unique --provider gemini-live --live-opt-in --maximum-requests 5 --smoke-document-id strategy --question-id veyra-q007 --question-id veyra-q004 --question-id veyra-q029 --mode retrieval_only --top-k 5
.venv/Scripts/python.exe -m evaluation.evaluate_benchmark --run evaluation/results/phase26-live-smoke-unique/run.json --dataset evaluation/datasets/enterprise_v1/evaluation_manifest.json --output evaluation/results/phase26-live-smoke-unique-evaluation
```

The output directory must be a new unique name. The two commands were executed with the documented output paths. The raw run and offline evaluation both completed. On any error, inspect only the new incomplete artifact and clean up only the container owned by that run.

## Future full development plan, separate approval

The deterministic baseline had 60 chunks and 60 development questions. Because `embed_texts` loops over inputs, the base estimate is **120 embedding inputs and 120 requests**, with up to **480 attempts** under three application retries, before any worker retry. A live-tokenizer change could alter chunk counts; the proposed fixed local counter preserves the 60-chunk layout. A future full-run budget must cover retry and worker behavior, or use a fail-closed request cap with explicit partial-run semantics. The present configuration intentionally caps at five and **cannot execute the full baseline**. A later change and separate authorization must establish an approved request limit. The proposed command after that separate cap review/implementation (not executable with the current five-attempt limit) is:

```powershell
.venv/Scripts/python.exe -m evaluation.run_benchmark --dataset evaluation/datasets/enterprise_v1/evaluation_manifest.json --expected-fingerprint 99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a --output evaluation/results/phase26-live-development-unique --provider gemini-live --live-opt-in --maximum-requests 480 --mode retrieval_only --top-k 5
```

That future form also requires removal of the smoke-only subset rule and a separately reviewed worker retry ceiling; it must not be run now. It must keep development only, exact cosine, 700-token target, 100-token overlap, K=5, sequential retrieval only. No held-out questions or answer generation.

## Verification and limitations

Mocked tests cover corpus-preparation failure counter persistence, opt-in validation, default deterministic behavior, explicit scope, request reservation, exhaustion, missing key, invalid dimensions, non-finite values, zero vector rejection, affected runner and schema-v2 reporting paths. Focused result: 53 passed, 1 deselected, 2 subtests passed (mocked, 24.02 seconds). Python compilation and whitespace checks: passed for changed modules and new test; Git diff --check passed. Five authorized embedding calls followed mocked verification. Previous full baseline (354 backend, 86 subtests, 19 PostgreSQL integration/evaluation) was not rerun. Independent annotation review remains pending. Even if a smoke succeeds, it establishes wiring and permissions only; provider alias/version stability and full semantic quality remain unverified.

## Actual bounded smoke results

The current configured model identifier was `gemini-embedding-2` (provider alias; no immutable provider revision was exposed). Document embedding inputs: **2**. Query embedding inputs: **3**. Actual outbound embedding requests: **5 attempted, 5 successful, 0 failed, 0 prevented, 0 retries**. SDK `attempts=1` and the service budget wrapper were verified before dispatch. No token-count, model-discovery, generation or credential-validation API call was made. There was no full development or held-out execution.

One fictional PRIVATE `strategy` document produced two runtime chunks. The existing service validated 768-dimensional finite vectors; the budget adapter also rejected zero magnitude. Ingestion completed with two stored vectors, and the admin query retrieved both via exact pgvector cosine. Query embeddings were accepted by the same dimensionality and model checks. The disposable database was removed after the run; vectors are therefore not retained for later direct inspection. Both chunk mappings and six original source mappings were valid, with schema-v2 exact-text hashes. No conversation or message rows were created.

All three queries succeeded. HR `veyra-q004` retrieved zero private chunks (715.1202 ms retrieval), employee `veyra-q007` retrieved zero (571.3896 ms), and admin `veyra-q029` retrieved both chunks (616.7078 ms). Retrieval latency includes query embedding and SQL: **P50 616.7078 ms, P95 715.1202 ms**, mean 634.4059 ms, for three sequential observations. Corpus preparation took 3.2283 seconds. These timings are smoke diagnostics and include remote embedding latency; they are not production latency estimates.

Offline evaluation accepted the artifact: three successful executions, security status **verified_safe**, zero forbidden or inaccessible retrieved sources, zero unverifiable provenance, and all query mapping statuses complete. The two empty rankings for employee and HR verify private-document exclusion within this isolated corpus; empty retrieval does not establish answer abstention. Admin retrieval confirms vector storage and permission-filtered retrieval. The smoke subset provides no useful full-corpus quality measurement.

- Raw schema-v2 artifact: `backend/evaluation/results/phase26-live-smoke-unique/run.json`.
- Offline reports: `backend/evaluation/results/phase26-live-smoke-unique-evaluation/evaluation.json`, `per_query_metrics.csv`, `summary.md`.
- Dataset fingerprint: `99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a`.
- Run configuration fingerprint: `7f5ea798c83ee63675cc6bd7658748ff91939d277d797c1050125ce6dae85ea7`.

Docker Engine 29.4.1 was reachable. The run recorded `disposable_database_removed=true`, and a subsequent Docker listing found no remaining `companyos-benchmark` container. Git diff --check and Python compilation passed; nothing was staged, committed or pushed. The current implementation still caps live experiments at five attempts. A complete semantic development run needs a separately authorized runner extension and budget: 60 corpus chunk inputs plus 60 query inputs imply **120 base requests**, with up to **480 application-level attempts** under the current retry setting, before worker-level retries. The call cap should remain global and fail closed. Independent annotation review and provider alias stability remain unresolved.

## Full semantic development attempt: stopped during ingestion (2026-12-02)

The user authorized **at most 132 outbound Gemini embedding attempts** for one full development experiment. The runner was extended with `--full-development`, which requires all 30 manifest documents, all 60 development questions, exact cosine, K=5, one retrieval-only repetition, no filters and an exact 132-attempt cap. The existing five-attempt smoke path remains. A preflight verified the unchanged dataset fingerprint and exactly 60 chunks under the frozen whitespace counter and 700/100/100/800 chunk settings before any outbound request. Docker Engine 29.4.1 and the credential through existing secure Settings configuration were present; the credential was not printed. The installed SDK's `HttpRetryOptions(attempts=1)` still bounds SDK transport to one HTTP attempt per budget reservation. Application and ingestion-worker retries share the same provider instance and counter. Mocked verification passed **55 tests and 2 subtests**, with one unrelated mocked-generation integration test deselected; compilation and whitespace checks passed.

Executed once from `backend`:

```powershell
.venv/Scripts/python.exe -m evaluation.run_benchmark --dataset evaluation/datasets/enterprise_v1/evaluation_manifest.json --expected-fingerprint 99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a --output evaluation/results/phase26-live-development-132-v1 --provider gemini-live --live-opt-in --full-development --maximum-requests 132 --mode retrieval_only --top-k 5
```

**Outcome:** ingestion stopped with `embedding_provider_unavailable` before the corpus was ready. The raw schema-v2 artifact at `backend/evaluation/results/phase26-live-development-132-v1/run.json` is `incomplete`, with failure class `ValueError`; it contains no prepared-corpus mapping or query results. No automatic restart was attempted. The worker reported a retriable provider failure, but its safe error category does not identify the underlying HTTP or network cause. This is an infrastructure/provider failure, not a retrieval-quality observation.

The incomplete artifact preserved the shared provider counters: **59 embedding inputs reached, 66 outbound attempts, 58 successes, 8 failures, 7 retries, 0 budget-prevented**. These counters span corpus preparation only; document and query inputs cannot be split into completed corpus vs query counts because no query execution started. The expected plan was 60 document chunk inputs plus 60 query inputs, with 120 base requests and a 12-attempt buffer. The actual run consumed 66 attempts, below the 132 cap. The 59th input did not complete; prior successful attempts may include worker-retried input. The artifact selected 60 questions, executed **0**, failed query executions **0**, skipped **60**; no retrieval latency exists. No answer generation or held-out query ran.

Offline evaluation was **not run**, because it requires a completed prepared corpus and successful retrieval records. Candidate precision, judged-only precision, known-relevant source recall, MRR, hit rate, judgment coverage, complete/partial coverage, category/role/answerability means, undefined metric denominators and authorization/provenance diagnostics are unavailable for this attempt. An incomplete artifact must not be interpreted as an empty successful ranking. The earlier deterministic and three-query smoke artifacts remain intact. Source annotations and retrieval parameters were not changed.

The owned disposable PostgreSQL container was removed by the runner; a post-run Docker listing showed no remaining `companyos-benchmark` container. `git diff --check` passed. The branch remains `feature/rag-benchmark-platform`, HEAD `66257a075b541dd509b274e9105ba6dec3c86738`; nothing was staged, committed or pushed. The blocker for a completed semantic baseline is the provider failure during ingestion. The runner still has **66 unused units under this run's cap**, but the experiment was stopped as instructed and must not be restarted without a new decision and budget.

## Recovery Part 1 (2026-12-02; no external calls)

Starting and final branch: `feature/rag-benchmark-platform`; HEAD `66257a075b541dd509b274e9105ba6dec3c86738`. Existing tracked runner/CLI changes and untracked benchmark work were preserved. No experiment was restarted.

### Diagnosis and recoverability

The preserved `phase26-live-development-132-v1/run.json` reports 59 embedding inputs, 66 outbound attempts, 58 successful attempts, 8 failures, 7 retries, no budget prevention and no query execution. Its top-level error is ValueError from incomplete ingestion. The earlier worker output records `embedding_provider_unavailable` with retry=True. The embedding service emits that category after exhausting application retries for HTTP 408/429/5xx or HTTPX transport errors. This supports **retry exhaustion with high confidence**, but does not identify HTTP 429/quota, HTTP 5xx, timeout or other network failure. Raw status and exception class were not retained. Invalid-vector handling uses different error categories; there is no evidence it caused this failure. Input-specific failure is unproven. No stable failing document/chunk ID was retained; the logged random job UUID cannot be resolved after database cleanup. Do not infer the failing source from input counts.

The worker persisted each successful vector in its own database transaction, but the benchmark database lived in a disposable container with temporary storage and was removed. The raw artifact contains neither vectors nor a prepared corpus; no vector cache existed for that run. The 58 successful request results are **not recoverable from retained benchmark artifacts or the removed database**. No vector reconstruction was attempted. The exact HTTP/network cause remains unknown.

### Persistent benchmark cache

New module `backend/app/services/benchmark_embedding_cache.py` uses standard-library SQLite transactions, with each successful vector committed before the next request. Default location: `backend/evaluation/cache/gemini-embeddings.sqlite3`, outside manifest corpus paths and outside the disposable database. The live runner rejects overlap with the dataset directory and already rejects non-synthetic datasets. Normal chat and production ingestion do not instantiate this cache. The deterministic provider never uses it.

Keys hash canonical configuration containing SHA-256 of the **exact prepared embedding input** (`title: ... | text: ...`, UTF-8 without normalization), provider `gemini`, model identifier, 768 output dimensions, task type (unspecified), document/query stage and input-format version. Text and credentials are not stored in the cache. Cache rows contain configuration, validated vector JSON and its SHA-256 checksum. Dimensions, finite numeric values and nonzero magnitude are checked on both write and read. Content/model/dimension changes cannot reuse incompatible keys. Corrupt entries are rejected and counted as misses; a successful replacement is transactional. A corrupt SQLite database fails closed before dispatch, rather than silently trusting it. Checksums detect accidental corruption, not malicious local tampering.

Corpus hits consume no outbound request budget. Misses go through the same budget-controlled service and retry path. Authorization and lifecycle checks remain inside the existing ingestion and retrieval services; cache hits provide vectors only, never permission decisions. Runtime chunk UUIDs and source provenance are rebuilt from the validated corpus. Query caching is disabled: stage switches to query before retrieval, so primary live query latency includes an outbound embedding. Cache hit/miss/write/rejected counters and cached versus uncached preparation nanoseconds appear in `embedding_recovery`, including incomplete artifacts. Cached duration includes lookup/validation; uncached duration includes lookup, provider work and transactional persistence. No cache was populated with real vectors during this recovery step.

Model aliases may change remotely without changing their name. The cache cannot detect such drift. Before an experiment requiring fresh alias semantics, use a separately versioned empty cache or explicitly approved invalidation; never silently mix snapshots. Future changes to output-affecting request settings must extend the cache configuration.

### Safe diagnostics

The benchmark adapter records HTTP status (when supplied), allowlisted timeout/transport/provider-HTTP/SDK exception classification, retryability, global attempt number, per-operation attempt number, stage, exact-input hash, and stable document ID/version resolved from the manifest title. The input hash identifies the request content independently of runtime UUIDs; it is not a fabricated ordinal. Final application error categories, including invalid-response categories, are also recorded. No raw messages, bodies, headers or credentials are serialized. Public application error behavior is unchanged. Cache metadata and diagnostic records are persisted with existing run counters when preparation fails.

### Mocked verification and next plan

Focused suite: **62 passed, 2 subtests passed, 0 failures, 0 skips, 1 deselected** in 25.56 seconds. The deselected test runs broader Docker batches including generation. New tests prove incremental success persistence, interruption after two successes, recovery requesting only the missing input, zero-budget cache hits, content/model/stage isolation, invalid-vector rejection, dimension mismatch and corrupt-entry rejection. Existing budget, trusted-role, embedding-service and artifact tests also passed. Python compilation, whitespace checks and Git diff --check passed. No live provider request, model discovery, credential validation or experiment execution occurred.

Because old vectors are unavailable, the next full run still needs **60 document inputs + 60 query inputs = 120 base outbound requests**, with the previously proposed 132-attempt cap allowing 12 additional attempts. This requires a new explicit execution authorization; no remaining earlier allowance is assumed. If that run is interrupted after caching N compatible unique corpus vectors, a later separately authorized run needs approximately `(60-N)+60` base requests; queries remain uncached. Existing cache entries must be counted and validated before predicting reuse. All worker/application retries remain under the shared cap; SDK attempts remains one.

Proposed command from backend, only after fresh authorization:

```powershell
.venv/Scripts/python.exe -m evaluation.run_benchmark --dataset evaluation/datasets/enterprise_v1/evaluation_manifest.json --expected-fingerprint 99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a --output evaluation/results/phase26-live-development-cached-v1 --provider gemini-live --live-opt-in --full-development --maximum-requests 132 --mode retrieval_only --top-k 5
```

The output path must remain new. The provider failure may recur; caching preserves validated progress but does not repair quota/network availability. No provider availability diagnosis can be confirmed offline. Independent relevance annotation review remains pending. Stop at Recovery Part 1.

## Recovery Part 2: authorized cached attempt (2026-12-02)

One new experiment was authorized with a global cap of 132 outbound embedding attempts. Starting and final branch: `feature/rag-benchmark-platform`, HEAD `66257a075b541dd509b274e9105ba6dec3c86738`; existing tracked runner/CLI changes and untracked work were preserved. No implementation change was made in this step, so focused tests were not repeated (Recovery Part 1: 62 passed, 2 subtests, one deselected). No staging, commit or push occurred.

Preflight verified Docker Engine 29.4.1, secure credential presence, model `gemini-embedding-2`, the exact approved fingerprint, 30 active TXT documents, 60 chunks and all 60 development questions. Existing 700/100/100/800 whitespace-token chunking, 768 dimensions, title-prefix embedding configuration, exact cosine, K=5, sequential one-pass retrieval-only execution were retained. SDK attempts=1 and the shared pre-dispatch counter remained active. Query caching was disabled. The persistent cache did not exist initially: zero compatible entries, 120 expected base requests, 132 maximum. Cache location is `backend/evaluation/cache/gemini-embeddings.sqlite3`, outside corpus and disposable database storage.

Executed once from backend:

```powershell
.venv/Scripts/python.exe -m evaluation.run_benchmark --dataset evaluation/datasets/enterprise_v1/evaluation_manifest.json --expected-fingerprint 99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a --output evaluation/results/phase26-live-development-cached-v1 --provider gemini-live --live-opt-in --full-development --maximum-requests 132 --mode retrieval_only --top-k 5
```

### Outcome and counters

The invocation stopped during corpus readiness checks with an incomplete artifact and ValueError. It was not restarted. **68 outbound attempts, 56 successful, 12 failed, 10 application retries, zero budget-prevented requests** were recorded, below the 132 cap. All 12 failed attempts recorded HTTP **429**, `provider_http`, retryable=true, document-stage. Rate/quota rejection is therefore established for this attempt, but the precise quota scope or reset interval is unknown because raw provider messages are intentionally not stored. This does not retroactively prove the cause of the earlier uninstrumented failure.

There were 58 embedding input invocations (including worker reattempts), zero query embedding inputs, 60 selected questions, **zero executed, zero failed query executions, 60 skipped**. Cache statistics: **0 hits, 58 misses, 56 writes, 0 rejected entries**. SQLite integrity_check returned `ok`; all 56 rows passed key, configuration, vector-checksum, dimension, finite and nonzero validation after container cleanup. Exact-input matching against the current corpus confirmed all 56 entries are compatible. Cache contents before/after: **0 -> 56** retained vectors.

The affected fictional document was `credentials`, version 2. Ordinal 0 input hash `da4b0ef954d59ecd4c3fe3d94cbb5fca5582cf5bf9c6b7259915a21d38c0bf9f` encountered one 429, then succeeded. Ordinal 1 hash `e551c8a78983863014beb1051ab147982073c5e726f210578b9dc47c50bb06fd` encountered eleven 429 failures across application/worker retries and ultimately succeeded; both vectors are retained. This is fictional corpus content, not a credential disclosure.

Source inspection explains the final readiness failure: `prepare_corpus` invokes the worker exactly once per manifest document (30 total invocations), while worker invocations may select a retrying job. Two extra invocations on the retrying credentials job used two of those slots. At the subsequent readiness check, the final documents were unprepared. Cache matching confirms the four absent inputs: `quarterly` ordinals 0/1 and `restructuring` ordinals 0/1. Thus HTTP 429 exhausted individual retry cycles, and the runner's fixed worker-iteration limit prevented complete corpus preparation even though the affected credentials embeddings eventually succeeded. No input-specific semantic defect is established. A future recovery needs a separately reviewed bounded queue-drain policy, still using one shared outbound cap; no such change or restart occurred here.

Recorded cached preparation time is zero. Uncached embedding/preparation time is **69.112362 seconds**, including cache lookup, provider retries and writes. Total corpus preparation duration was not recorded because preparation raised before returning. No retrieval latency exists.

### Artifacts, cleanup and limits

Raw incomplete schema-v2 artifact: `backend/evaluation/results/phase26-live-development-cached-v1/run.json`. It retains counters and sanitized diagnostics in `embedding_recovery`. No offline evaluation was run and no evaluation JSON/CSV/summary was generated, because the full run did not reach queries. Precision, judged-only precision, recall, MRR, hit rate, coverage, category/role/answerability breakdowns and their contributing denominators are unavailable. No retrieval evidence exists on which to claim authorization or provenance success. There was no live generation, held-out execution, tuning or annotation change.

The runner removed its owned disposable container; post-run Docker inspection found none remaining. The persistent SQLite cache and every prior artifact were preserved. Git diff --check passed. Remaining blockers are observed HTTP 429 responses and the fixed worker-iteration readiness limit. A future separately authorized run with these 56 compatible cached vectors would need **4 uncached document inputs + 60 uncached query inputs = 64 base outbound requests**, plus a separately approved retry allowance. Cache reuse is subject to mutable provider alias limitations; it is not an immutable-model guarantee. No remaining allowance was spent and no automatic restart occurred. The full semantic baseline remains incomplete.

## Recovery Part 3: bounded queue drain and rate limits (2026-12-02)

Implementation and mocked verification only; **zero external API calls**. The confirmed defect was a fixed 30-worker-invocation loop: retrying a document consumed another invocation, so later documents were never processed. `benchmark_queue.py` now polls all required job/version/document states until each is complete, then the existing full model/dimension/vector/provenance verification still runs before questions.

The actual production lifecycle has pending, running, complete and failed jobs. Retryable errors return to pending immediately; there is no retry scheduling timestamp. Running jobs with unexpired leases are delayed until eligibility returns. Expired leases may be reclaimed by the unchanged production worker. An empty immediate claim is not completion. Failed jobs stop the benchmark. Missing state, exhausted request budget, 120 worker invocations, 900 seconds in the drain, or 60 seconds without state progress (excluding legitimate lease waiting) cause a bounded failure. Polling sleeps at most one second and releases database sessions between snapshots. Lease waiting is bounded by the total deadline, even if a lease never expires. Cache and incomplete-artifact persistence remain intact.

The benchmark provider also checks a 900-second stage deadline before dispatch and sleeps; the query phase gets its own 900-second deadline. An already in-flight request remains subject to the existing 30-second SDK timeout and cannot be cancelled by a synchronous deadline check, so elapsed bounds may overrun by that in-flight request. The queue returns only after every required job is complete; final readiness checks independently verify active versions, extraction, embeddings, model, dimensions and stored vectors. The production worker and public error behavior were not changed.

HTTP 429 now sets a benchmark-only cooldown of at least 5 seconds, doubling per application attempt up to 60 seconds. Valid Retry-After numeric seconds or HTTP dates are honored when provided by the SDK response. Invalid/non-finite/negative values are ignored; the fallback backoff applies. If a required wait exceeds the 60-second waiting policy or stage deadline, the benchmark fails rather than retrying before Retry-After. Sanitized diagnostics record the parsed Retry-After value alongside status and attempt information. Persistent 429 remains bounded by existing application retries, worker attempt limits, shared outbound budget and time limits. No quota reset or provider availability is assumed.

Outbound pacing is configurable through `--request-interval-seconds` (0?60, default 1 second). It applies before every actual SDK dispatch, including retries; cache hits bypass dispatch and pacing. SDK attempts remains one. The shared cap still covers all document and query requests across worker invocations. Full-development configuration now accepts an explicit **80 or 132** cap; smoke mode still caps at five. The 80-attempt cap below is a proposal, not execution authorization.

Read-only SQLite integrity verification passed. All **56** entries have valid checksums, finite nonzero 768-dimensional vectors, exact prepared-input hashes matching the current corpus, and model `gemini-embedding-2`. The cache file SHA-256 was identical before and after inspection. No valid entry was deleted, overwritten or regenerated. Four missing document inputs plus 60 uncached queries imply **64 base requests**, leaving 16 additional attempts within a proposed 80 cap. Mutable provider aliases and local cache trust limitations remain.

Verification: affected queue, cache, provider, runner, embedding and artifact suite **72 passed, 2 subtests passed, 1 deselected, zero failures/skips** (26.12 seconds). After the long-lease boundary correction and two additional cases, all **12 queue/rate tests passed** (1.81 seconds). Thus 74 distinct tests were exercised across these runs; no claim of a final full-suite rerun is made. Coverage includes >30 invocations for 30 documents, empty claims, delayed/long leases, permanent failures, no progress, call/time caps, budget exhaustion, 429 recovery and persistent rejection, Retry-After, mocked pacing, provider deadline, and existing cache-hit recovery tests. Compilation, new-file whitespace and Git diff --check passed. No frontend or live experiment ran.

Proposed continuation, from backend, **only after new explicit authorization**:

```powershell
.venv/Scripts/python.exe -m evaluation.run_benchmark --dataset evaluation/datasets/enterprise_v1/evaluation_manifest.json --expected-fingerprint 99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a --output evaluation/results/phase26-live-development-cached-v2 --provider gemini-live --live-opt-in --full-development --maximum-requests 80 --request-interval-seconds 1 --mode retrieval_only --top-k 5
```

No output directory for this proposed experiment was created. Prior artifacts and cache remain. Remaining blocker: actual provider rate/quota availability is unknown and may still cause a bounded failure; independent dataset annotation review remains pending. Stop after Recovery Part 3 implementation and mocked verification.

## Final execution preflight: blocked before dispatch (2026-12-02)

The user authorized one experiment with at most 80 new embedding attempts and explicitly required stopping on any execution-blocking correctness defect. **No experiment was started and no outbound API request was made.** No implementation was changed.

Preflight verified branch `feature/rag-benchmark-platform`, HEAD `66257a075b541dd509b274e9105ba6dec3c86738`, Docker Engine 29.4.1, secure credential presence, model `gemini-embedding-2`, the required dataset fingerprint, 30 documents and 60 expected chunks. Read-only SQLite integrity and all row checksums, dimensions, finite/nonzero values and exact-input configuration matching passed. All **56 cached vectors** remain compatible, and the cache file hash was unchanged. Four missing document inputs plus 60 uncached development queries require **64 base outbound attempts**. The shared cap reserves before dispatch, SDK attempts remains one, and the queue limits remain 120 invocations, 900 seconds and 60 seconds without progress.

**Blocking defect:** `benchmark_runner.run_batch` still checks `chunk_count + len(selected) > config.maximum_requests` without subtracting compatible cache hits. It therefore evaluates 60+60=120 and rejects the documented 80-attempt continuation with `live inputs exceed outbound request budget`, despite the verified 64-request plan. This check runs before container creation and artifact output. The newly supported 80-attempt configuration cannot reach execution until preflight becomes cache-aware. The earlier Recovery Part 3 mocked tests did not cover a complete cached 80-attempt preflight, which allowed this defect to escape verification.

As requested, work stopped before fixing the defect or consuming API requests. No new output directory, raw run artifact, evaluation report or disposable container was created. No runtime cache hits/misses/writes occurred; cache entries before/after remain 56/56. New outbound attempts, successes, failures and retries are all zero. No corpus preparation or query execution occurred, so retrieval metrics, denominators, latency and retrieval authorization/provenance diagnostics are unavailable. No tests were rerun because implementation was unchanged; the blocker was established from source and validated exact cache contents. Existing artifacts remain intact. Only this report was updated; Git diff --check passed, with nothing staged, committed or pushed.

Required next correction: compute anticipated corpus misses from validated exact-input cache keys, add all uncached query requests, and compare that total with the request cap. Invalid/incompatible cache entries must never reduce the estimate. Add a mocked test for the complete 56-hit/4-miss/60-query/80-cap path before any live execution. Do not increase the cap to bypass the incorrect calculation.

## Cache-aware preflight correction and completed baseline (2026-12-02)

The earlier preflight counted every corpus input as outbound. The corrected preflight shares `embedding_config` with the live adapter, reads the cache in SQLite read-only mode, validates exact configuration/checksum/vector content and counts only verified compatible hits. Duplicate inputs are counted as later cache hits after the first successful write; projected duplicate hits are recorded separately from verified existing entries. Unrelated, incompatible or corrupt rows do not reduce the outbound estimate. Query caching remains disabled. Actual runtime cache misses still consume the shared hard budget even if a cache entry changes after preflight; estimates are not guarantees.

Full-development budgets now accept a caller-specified positive cap up to the existing hard ceiling of 132, so a fully cached corpus can be planned at 60 and an insufficient 63 cap can be rejected by actual preflight. Smoke mode remains capped at five. This experiment was explicitly authorized for **80**, and that cap was never increased. No retrieval algorithm, corpus, annotations, embedding task configuration or ranking parameter changed.

Focused mocked verification before live execution: **80 passed, 2 subtests passed, 1 deselected, zero failures/skips**, 27.20 seconds. Cases include 56/60 hits with 80 accepted and 63 rejected, empty cache rejected at 80, fully cached accepted at 60, incompatible/corrupt rows, duplicate inputs and runtime cache loss remaining budget-bound. The old fixed-cap validation test was updated to reject an invalid zero cap rather than a now-valid configurable cap. Compilation, whitespace and Git diff --check passed. No external requests were made during implementation/tests.

Actual preflight confirmed 30 active documents, 60 chunks, 60 development questions, 56 exact compatible cache hits, four misses, **64 base requests and 16 retry allowance**, zero rejected entries. SQLite integrity passed and the cache file was unchanged during preflight. Docker Engine 29.4.1 and secure credential presence were verified locally. Model `gemini-embedding-2`, 768 dimensions, existing title-prefix/unspecified-task configuration, whitespace chunking 700/100/100/800, exact cosine, K=5, sequential one-pass retrieval-only, one-second outbound pacing, bounded queue drain and query caching disabled were preserved.

Executed once from backend:

```powershell
.venv/Scripts/python.exe -m evaluation.run_benchmark --dataset evaluation/datasets/enterprise_v1/evaluation_manifest.json --expected-fingerprint 99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a --output evaluation/results/phase26-live-development-cached-v2 --provider gemini-live --live-opt-in --full-development --maximum-requests 80 --request-interval-seconds 1 --mode retrieval_only --top-k 5
.venv/Scripts/python.exe -m evaluation.evaluate_benchmark --run evaluation/results/phase26-live-development-cached-v2/run.json --dataset evaluation/datasets/enterprise_v1/evaluation_manifest.json --output evaluation/results/phase26-live-development-cached-v2-evaluation
```

**Completed:** all 30 documents/60 chunks prepared; **60/60 queries succeeded, zero failed/skipped**. There were 120 embedding input uses: 60 document inputs (56 cached, four live) plus 60 uncached query inputs. **64 outbound attempts, 64 successful, zero failed, zero retries, zero prevented**, within the 80 cap. Cache: **56 hits, four misses, four writes, zero rejected**; persistent compatible entries increased from 56 to **60**, all revalidated after disposable database cleanup. No provider errors or 429 diagnostics occurred in this run. No restart occurred.

Corpus preparation: **47.587384 seconds**, including queue polling, upload/worker/database work. Cached embedding path time: **0.041559 seconds**; uncached path time: **4.175634 seconds**, including pacing/provider/persistence. These are subsets of preparation, not separately additive estimates of total ingestion overhead.

### Offline metrics and denominators

All means are existing question-macro metrics over defined successful values; one repetition per question. Ten questions have no applicable known relevant ground truth and are excluded from ordinary relevance means. Candidate K remains five; source coverage deduplicates original passages rather than expanding multi-source candidates into extra rank positions.

| Metric | Mean | Contributing questions | Undefined executions |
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

There are 67 complete and one partial relevant-source coverages summed across applicable questions. These are per-query coverage counts, not 67 distinct corpus passages. Partial coverage does not receive complete credit. There are 240 unjudged candidates across 60 queries; low conventional precision cannot distinguish genuinely irrelevant content from relevant but unjudged passages. Judged-only precision has a smaller denominator and must not substitute for overall precision. Candidate nDCG, candidate recall, essential/fact coverage and supplied-context metrics remain undefined. No answers were generated or scored.

### Category, role and answerability breakdowns

N is selected questions; D is the contributing denominator for the three displayed metrics. Full metric-specific denominators remain in evaluation.json.

#### category

| Group | N | D | Candidate precision | Known-source recall | Hit |
|---|---:|---:|---:|---:|---:|
| ambiguous | 4 | 4 | 0.200000 | 0.750000 | 0.750000 |
| conflict | 1 | 1 | 0.200000 | 0.666667 | 1.000000 |
| direct_fact | 10 | 10 | 0.200000 | 1.000000 | 1.000000 |
| exact_identifier | 7 | 7 | 0.228571 | 1.000000 | 1.000000 |
| multi_source | 7 | 7 | 0.428571 | 1.000000 | 1.000000 |
| numerical | 7 | 7 | 0.257143 | 1.000000 | 1.000000 |
| permission_sensitive | 7 | 5 | 0.120000 | 0.600000 | 0.600000 |
| semantic_paraphrase | 9 | 9 | 0.200000 | 1.000000 | 1.000000 |
| unanswerable | 8 | 0 | undefined | undefined | undefined |

#### role

| Group | N | D | Candidate precision | Known-source recall | Hit |
|---|---:|---:|---:|---:|---:|
| admin | 14 | 6 | 0.300000 | 0.944444 | 1.000000 |
| employee | 33 | 32 | 0.231250 | 0.937500 | 0.937500 |
| hr | 13 | 12 | 0.216667 | 0.916667 | 0.916667 |

#### answerability

| Group | N | D | Candidate precision | Known-source recall | Hit |
|---|---:|---:|---:|---:|---:|
| ambiguous | 4 | 4 | 0.200000 | 0.750000 | 0.750000 |
| answerable | 45 | 45 | 0.240000 | 0.955556 | 0.955556 |
| conflicting | 1 | 1 | 0.200000 | 0.666667 | 1.000000 |
| unanswerable | 10 | 0 | undefined | undefined | undefined |


### Latency, security and limitations

Retrieval latency (60 samples, including live query embedding, pacing wait and SQL): **P50 952.269 ms; P95 1101.574 ms; mean 958.886 ms**. P95 uses nearest rank. These paced sequential measurements are not unpaced production load measurements. Document caching does not remove live query embedding from the measurements.

Offline security status: **verified_safe**. Zero forbidden or inaccessible retrieved evidence, zero unverifiable retrieved provenance, and zero supplied-evidence exposures (generation was not executed). Schema-v2 exact chunk hashes and original-source alignments passed offline evaluation. No conversation/message rows were created. The runner recorded disposable_database_removed=true and post-run Docker inspection found no benchmark container. The persistent cache and previous artifacts remain.

Exploratory comparison only: deterministic precision 0.024, known-source recall 0.086667 and hit 0.12 versus semantic 0.236, 0.933333 and 0.94, using their applicable 50-question denominators. Different embedding mechanisms make this a wiring/semantic diagnostic, not a controlled general enterprise quality claim. High known-source recall does not establish corpus-wide recall with incomplete judgments. Multi-source coverage is not proof of reasoning or answer correctness; permission safety is independently assessed rather than inferred from relevance. No annotations or parameters were changed after observing rankings. Independent annotation review, mutable model alias stability, local cache trust and limited synthetic corpus diversity remain limitations. Cached document vectors were generated across authorized attempts under the same alias; no immutable provider revision guarantee exists.

Raw artifact: `backend/evaluation/results/phase26-live-development-cached-v2/run.json`. Offline outputs: `backend/evaluation/results/phase26-live-development-cached-v2-evaluation/evaluation.json`, `per_query_metrics.csv`, `summary.md`.

Configuration fingerprint: `f034747da2f1352dc34b1021b8964fd0edba54d0a62df38567c97361ac9c3b92`. Dataset fingerprint: `99a9d5943eb3060077b6a27b554454e9adad893d96b84de1f8c57de65808a63a`.

Starting/final branch `feature/rag-benchmark-platform`, HEAD `66257a075b541dd509b274e9105ba6dec3c86738`. Existing tracked/untracked work preserved. Changed implementation: benchmark cache, provider and runner; updated budget test and added preflight tests; updated this report and created the new raw/evaluation artifacts. Nothing staged, committed or pushed. The authorized semantic development experiment is complete. No Phase 2.7 work began.

## Interrupted-session recovery verification (2026-12-03)

The prior experiment was already complete. Raw `phase26-live-development-cached-v2/run.json` records 60/60 successful queries, 64/80 outbound attempts, all successful, zero failures/retries/prevented calls, and database removal. Offline evaluation.json matches the raw file SHA-256 and reports verified_safe. All three evaluation outputs exist. The 60 persistent cache entries passed SQLite integrity, checksums, finite/nonzero 768-dimensional vector checks and exact-current-corpus input matching; cache bytes were unchanged by inspection. No provider calls or experiment restart occurred during recovery.

The cache-aware preflight implementation is present. The documented earlier 80-test/2-subtest pass remains valid historical evidence. However, recovery found the preflight test source absent (compiled copies remained) and the older fixed-budget assertion restored in the live-provider test. The missing six-case source was restored and the assertion corrected to reject zero rather than the now-supported configurable 131 cap. Only these affected tests were rerun: **16 passed** in 5.83 seconds. Compilation passed. All recorded benchmark module hashes match current files except the live provider, which matches after removing an unused hashlib import and normalizing line endings; no behavioral difference was identified.

No benchmark Python process was found. Docker Engine is currently unavailable, so current container inventory could not be queried; the completed artifact and prior successful cleanup check provide the cleanup evidence. No Docker or application infrastructure was started. Git branch/HEAD remain feature/rag-benchmark-platform / 66257a075b541dd509b274e9105ba6dec3c86738. Existing work and artifacts remain unstaged. No next execution command is required: the authorized experiment and evaluation are complete. No Phase 2.7 work began.
