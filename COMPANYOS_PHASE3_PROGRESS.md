# Phase 3.1 progress

## Role-filter investigation — 21 November 2026

Reproduced two distinct filtering paths with synthetic fixtures. Production document retrieval uses `readable_document_predicate`: employee COMPANY, HR COMPANY+HR_ONLY, Admin COMPANY+HR_ONLY+PRIVATE. SQL also excludes deleted documents and inactive versions. A new SQLite predicate regression with COMPANY, HR_ONLY, PRIVATE, deleted and inactive chunks passed for all roles, including upper-case role-name normalization. Existing mocked chat regressions cover unauthorized citations, revalidation and history redaction; designated isolated PostgreSQL URL is absent, so full pgvector retrieval with the same query was not executed here.

Confirmed benchmark-filter defect: the comparison API returned all role/corpus observations and only React filtered them. Added validated optional server-side `role=employee|hr|admin` and `corpus_size=1000|10000|100000` filters, and made the UI request the current selection on every role/size change. Backend test checks all nine role/size combinations, rejects malformed filters, and existing Admin RBAC tests remain intact. Browser test confirms selected HR/10K request parameters and the rendered HR value. No RAG authorization code changed.

Validation: focused backend role predicate, benchmark and chat suites **54 passed, 4 subtests passed**; frontend lint and production build passed; isolated Chrome analytics/benchmark suites **12 passed**. Existing Vite large-bundle warning remains. No Gemini calls or main/benchmark database writes. PostgreSQL integration remains unverified without `DOCUMENT_RETRIEVAL_TEST_DATABASE_URL`.

## Phase 3.2.4 — Retrieval Benchmark Comparison Dashboard

Final full browser rerun after the layout fix: **12 passed**, 25.1 seconds, including existing analytics and new comparison scenarios.

Implemented durable, separate `retrieval_benchmark_runs` and `retrieval_benchmark_observations` tables in Alembic revision `a241bb9306e1` (after metrics revision `e912ab034512`). The importer reads only the repository's fixed `backend/benchmarks/results/retrieval_baseline.json`; it validates all 3 corpora × 3 roles and required timing/sample metadata, stores summary statistics only, omits raw samples and EXPLAIN plans, and deduplicates using SHA-256 of canonical artifact content. Original baseline file was not edited. Fields absent from the artifact (embedding model/dimensions, top K, workload, authorization policy, detailed dataset identity) remain NULL. Strategy defaults to `exact_vector`; the import CLI has no API-supplied path.

Added Admin-only `GET /api/admin/analytics/benchmarks` (bounded list), `GET /api/admin/analytics/benchmarks/{run_id}` (sanitized details), and `GET /api/admin/analytics/benchmarks/compare?baseline_id=…&comparison_id=…`. Existing DB-backed RBAC applies. Comparison requires matching non-null compatibility fields, hardware/methodology and warmup/iterations; missing metadata produces `unverified`, mismatches produce `incompatible`, and percentage change remains NULL. Compatible percentage uses `(baseline-new)/baseline*100`, preserving negative regressions.

Extended `/admin/performance` with run selectors, 1K/10K/100K and role filters, Mean/P50/P95 table and comparison bars only for compatible runs. Explicit no-run, baseline-only, loading, API-error and missing/incompatible metadata states avoid hypothetical results. Narrow-screen overflow found by browser test was fixed in CSS. Existing analytics browser fixtures were updated for the additional endpoint and scoped status selectors; malformed benchmark responses now fail safely instead of crashing.

Validation: backend benchmark/analytics/chat **64 passed, 4 subtests passed**; focused importer/API cases **9 passed**; frontend lint and production build passed (existing large bundle warning); browser suite **11/12 passed initially**, then the affected mobile test passed after the CSS fix. Final affected browser test **1 passed**. `alembic heads` reports `a241bb9306e1`; `git diff --check` passed. Zero Gemini calls. PostgreSQL migration/integration remains unverified because `DOCUMENT_RETRIEVAL_TEST_DATABASE_URL` is absent. No main or benchmark database was modified.

For local import after reviewing the intended database: apply migrations through `a241bb9306e1`, then from `backend/` run `.\.venv\Scripts\python.exe -m benchmarks.import_baseline` with `DATABASE_URL` set to that intended migrated database. Repeating the command reports already imported. The CLI prints no credentials and imports no raw plan. For isolated integration, set `DOCUMENT_RETRIEVAL_TEST_DATABASE_URL` to a dedicated loopback `companyos_test` database; do not use the primary development or `companyos_bench` database for destructive tests. This turn did not execute migrations or import.

## Phase 3.2.3 — Admin Performance Analytics dashboard

Implemented protected `/admin/performance` navigation/page using the existing authenticated client and four analytics endpoints. Added typed responses, bounded UTC date/mode filters, API-derived KPI cards, daily latency visualization, stage breakdown, token coverage/unknown semantics and retrieval configuration/count views. Added loading, empty, disabled, unavailable and sanitized error states, aborted stale requests, and responsive styling without new dependencies. Backend remains untouched.

Frontend lint and TypeScript/Vite build passed. **8 mocked-API Chrome UI tests passed**, 16.0 seconds; covers rendering, filters, API errors, Admin navigation/HR-Employee denial, missing/zero metrics, retrieval and narrow-screen overflow. Test-harness interception bug was fixed; sandbox spawn restrictions resolved through execution permission. Diff check passed. Live PostgreSQL integration remains unavailable; no live metrics or Gemini calls were used. See report for files and validation limits. No benchmark comparison or other backend feature work.

## Phase 3.2.2 — Admin Analytics APIs

Final analytics rerun after UTC/time-limit hardening: **12 passed**, 6.33 seconds. Compileall and diff check passed; designated PostgreSQL URL confirmed absent.

Added typed, read-only overview/latency/tokens/retrieval routes under `/api/admin/analytics`, protected by existing DB-backed Admin RBAC. Shared filters use timezone-aware inclusive start/exclusive end, default 7 days/max 31 days, optional general/grounded mode. Results are bounded to 10,000 requests, 256,000 stage entries and 100 retrieval configurations; oversize ranges return 422. Timestamp index predicates and PostgreSQL two-second transaction-local statement timeout limit work. Explicit disabled/unavailable states and observed counts preserve unknown-vs-zero semantics. Daily latency uses UTC. No raw request/user IDs, prompts, answers or document content are returned.

Tests cover all four endpoint role matrices and database role revocation, math/percentiles, mode filtering, null token coverage, empty/disabled/missing-table states, invalid dates/modes, row bounds, privacy and local timestamp index plan. Combined analytics/chat/storage run: **63 passed, 4 subtests passed**. PostgreSQL query/migration verification remains blocked by absent designated isolated URL; no primary/benchmark database or Gemini calls. See report for full endpoint contracts. No frontend or other retrieval features implemented.

## Phase 3.2.1 — final database-validation attempt

Exact blocker: `DOCUMENT_RETRIEVAL_TEST_DATABASE_URL` is absent from the process environment. No fallback to the main CompanyOS database or retrieval benchmark database was used. Migration `e912ab034512` remains unapplied/unverified in this session; PostgreSQL catalog, transaction-isolation, missing-token and write-failure integration checks could not run. The isolated database's schema/history must be inspected when the URL is provided.

Inspected Alembic configuration, complete migration chain, metrics schema/model, persistence/retention code and configuration. `alembic heads/history` reports a single head `e912ab034512` after `c31a7e5b9d20`. Model/migration fields, nullability, UUID PK and created_at index agree on source review; UUID/time defaults are ORM-side only, and missing token counters are JSON null. No confirmed defect warranted a code change.

Local validation: **94 passed, 8 subtests passed** for metrics storage, instrumentation, chat and auth; **12 passed, 6 subtests passed** for RBAC/security configuration. Compileall and diff check passed. These are not PostgreSQL integration results. Persistence defaults to disabled; retention defaults to 30 days and requires an existing deployment scheduler to invoke `python -m app.services.performance_storage`, repeating 1000-row batches until zero. No cleanup job installed or executed. Modified only report/progress documents, made zero external Gemini calls, and did not start Phase 3.2.2. Database validation remains blocked, not passed.

## Phase 3.2.1 — persistent performance metrics

Implemented opt-in `METRICS_PERSISTENCE_ENABLED` (default false), a `chat_performance_metrics` SQLAlchemy model and Alembic revision `e912ab034512` after `c31a7e5b9d20`. Rows contain server-generated UUIDs, request start time, mode, HTTP status/sanitized outcome, actual configured generation model, authorized retrieved/supplied counts, server-derived exact-cosine retrieval configuration, and stage timing/provider counter snapshots. JSON null preserves unavailable provider fields; no estimates or aggregate token double-counting. Client correlation IDs and user identifiers are deliberately not persisted. No content, credentials, raw errors, IPs or URLs are stored.

Persistence uses one bounded local executor (64 pending/in-flight jobs), separate sessions/transactions, and best-effort exception containment. Full queues drop telemetry; process termination may lose pending events. Collection is independent of performance log enablement. No analytics operations run on the response path. Timestamp indexing supports retention/time ranges. `METRICS_RETENTION_DAYS` defaults to 30 (1–365); schedule `python -m app.services.performance_storage` using the existing deployment scheduler to prune at most 1000 expired rows per invocation, repeating until zero. Scheduling is a deployment responsibility; it is not automatically installed.

Validation: `python -m pytest tests/test_performance_storage.py tests/test_performance_stages.py tests/test_chat.py -q` — **82 passed, 4 subtests passed**, 5.31 seconds. Covers storage success, failed requests, null/zero counters, disabled persistence, sink/submission failures, privacy, isolation and retention; full chat regressions included. Compileall and diff check run alongside validation. Zero Gemini calls.

Migration status: file implemented, **not applied to PostgreSQL** because `DOCUMENT_RETRIEVAL_TEST_DATABASE_URL` is absent. Isolated migration/schema integration remains blocked on that designated database. SQLite tests validate row storage and pruning only. No main database was used for tests or migrations. Existing middleware timing coverage limits (outer rate/size-limit rejections and abrupt termination) remain; rows represent requests reaching the instrumentation where technically possible. No analytics API/UI or retrieval changes.

## Phase 3.1.2A — PostgreSQL retrieval benchmark tooling

Implemented `backend/benchmarks/retrieval.py`: explicit local `companyos_bench` URL guard, pinned loopback connection and connected-database check, pgvector prerequisite, per-corpus transactional schema rollback, deterministic 768-dimensional vectors, exact 1k/10k/100k chunk options, COMPANY/HR_ONLY/PRIVATE plus deleted/inactive fixtures, production retrieval for employee/HR/admin, category probes and per-result independent allowlist assertions, configurable warmup/iterations, mean/P50/P95 and raw counts/timings, EXPLAIN ANALYZE BUFFERS JSON, hardware/cache/DB settings metadata and sanitized failure output. No provider calls or production application changes.

Added `tests/test_benchmark_retrieval.py`: **16 passed**, 3.11 seconds. Tests cover unsafe/missing database URLs, loopback URLs, deterministic normalized vectors, summary calculations, exact fixture counts and permission/lifecycle partitions, and connected-database failure rollback before DDL. SQLite fixture validation is not a PostgreSQL benchmark. No large-scale benchmarks were run; live PostgreSQL execution/plans remain unverified until a designated local pgvector database and benchmark URL are supplied. Executable commands and setup are in `backend/benchmarks/README.md`.

**Phase 3.8 — Admin Performance and Analytics Dashboard** is a planned milestone only: admin-authorized aggregate latency, throughput, failure, token-usage and ingestion/retrieval health views, with privacy, retention and aggregation requirements to be designed in that phase. No dashboard implementation began.

## Step F — final regression and closure

Phase 3.1.1 implementation complete; local regression verification passed. Cumulative review preserved authentication, RBAC, ownership, authorization predicates, citation validation, evidence provenance and transaction/lifecycle behavior. No confirmed Step F application regression required a code fix. Full backend rerun: **212 passed, 9 skipped, 73 subtests passed**, 21.21 seconds. Compileall, pip check, git diff --check, frontend lint and TypeScript/Vite production build passed. Initial sandbox temporary-file failures (47 failures, 13 teardown errors) and build spawn EPERM resolved with execution permission and no application changes. Existing large-bundle warning remains advisory.

Nine tests skipped for absent dedicated PostgreSQL URL: ingestion (1), retrieval (5), RAG baseline/challenge (2), mocked SDK protocol (1). E2E also lacks its maintenance URL and was not run. Integration verification remains unavailable, not passed. See COMPANYOS_PHASE3_REPORT.md for skip details and timing-scope limitations. Zero external Gemini calls; no primary development database used. Step F closes implementation/local regression only; Phase 3.1.2 and benchmarks were not started.

## Step E — instrumentation reliability and privacy

Completed missing reliability/privacy coverage while reusing Step D metadata, zero-value and repeated-invocation tests. Added 17 executed test cases: nine correlation-ID validation cases, two deliberately overlapping request scenarios (success and exception), four disabled/broken-sink scenarios, and two actual chat route privacy/security regressions. Concurrent requests overlap at a worker-thread barrier; deterministic monotonic clock readings verify separate stage durations alongside request IDs, modes, chunk counts and token usage. Tests assert context restoration after successful and failed requests, disabled performance logging, and original outcomes when the performance sink raises.

Concrete defects fixed in `performance.py`: ASCII-only correlation validation accepted control characters and log-injection punctuation; IDs now require 1–64 ASCII letters, digits, underscores or hyphens, with invalid IDs replaced by generated UUID hex. A logging handler exception could disrupt chat and bypass context reset; performance emission now contains sink exceptions, and middleware context reset runs in a nested finally. No authentication/authorization, response-body schema, citation or generation behavior changed.

Sensitive-data sentinels cover credentials, bearer authorization, raw questions, generated answers, document text, embedding-like numeric arrays and unrelated response metadata. Only approved scalar usage counters are logged. Existing metadata tests distinguish missing values from zero and check success/failure/subsequent invocations without carrying forward or duplicating token counts. Tests use mocked providers; no external Gemini calls, token-count requests, new retries or infrastructure.

Validation: `python -m pytest tests/test_performance_stages.py tests/test_chat.py -q` — **74 passed, 4 subtests passed**, 7.12 seconds; no skips/failures. Includes the full chat regression suite. `git diff --check` passed. Step E has no remaining technical blockers. Benchmarking and Step F were not started.

Modified in Step E: `backend/app/middleware/performance.py`, `backend/tests/test_performance_stages.py`, `backend/tests/test_chat.py`, and this progress log.

## Step D — Gemini token usage

Completed metadata-only usage instrumentation for General and grounded Gemini generation. The existing `llm_generation` stage record now contains `token_usage` with `input_tokens`, `output_tokens`, `total_tokens`, `cached_tokens`, and `reasoning_tokens`, mapped respectively from the installed SDK's `prompt_token_count`, `candidates_token_count`, `total_token_count`, `cached_content_token_count`, and `thoughts_token_count`. Each value is copied only when it is a nonnegative integer; absent/invalid values remain null and zero remains zero. No estimates or category sums are produced: cached tokens are a subset of input tokens, and reasoning counts remain separate from candidate output counts.

Usage is scoped to each generation invocation and snapshotted onto that stage event with the existing request ID. Other stages and the total-request event retain null token usage to avoid duplicate accounting. Calls that raise before a response is available record null counters; subsequent calls start fresh. Returned provider metadata is recorded even if later application response validation rejects the answer. No generation retries, token-counting calls, prompts, response schemas, authorization, or transaction behavior changed.

Validation: `python -m pytest tests/test_performance_stages.py tests/test_chat.py tests/test_llm_service.py -q` — **62 passed, 4 subtests passed**, 5.04 seconds, no failures/skips. Tests use mocked providers and actual SDK metadata objects for valid, zero, partial and missing values, and cover failed/repeated invocations, invalid counter values, request correlation and privacy. Includes the full chat regression suite. Zero external Gemini calls; no Step D blockers.

Modified files: `backend/app/middleware/performance.py`, `backend/app/services/llm_service.py`, `backend/tests/test_performance_stages.py`, and this progress log.

## Step C — chat mode and chunk counts

Completed using the existing recorder and correlation context. A fresh request metrics object carries actual general/grounded mode and counts through synchronous route/service execution back to middleware for the total-request log. Authentication mode remains unknown until route execution. Mode denotes the selected execution path; a grounded abstention remains grounded rather than being relabeled general.

Authorized retrieval counts come from materialized query rows and returned results, never the configured top K. Supplied counts come from the evidence sequence at the grounded Gemini invocation, after client acquisition. Stage logs snapshot only measurements available at that boundary. General mode counts are null. Empty grounded retrieval records retrieved=0 and supplied=null because generation was skipped. Blank-text filtering can yield retrieved=2 and supplied=1. Request metric state is reset on completion. No content, document IDs, token tracking, provider calls or API/selection changes were introduced.

Validation: `python -m pytest tests/test_performance_stages.py tests/test_chat.py -q` — **45 passed, 4 subtests passed**, 6.71 seconds; includes the complete chat suite and focused mode/count cases (General, grounded, empty retrieval, and blank evidence filtering). Assertions cover stage/total mode and counts, correlation and log privacy. Zero external Gemini calls. Step C has no technical blockers.

## Step B — stage timing

Validation: `python -m pytest tests/test_performance_stages.py tests/test_chat.py tests/test_auth.py tests/test_llm_service.py -q` — **61 passed, 4 subtests passed**, including all 40 chat regressions. No skips or failures.

Integrated the existing recorder through a monotonic context manager into authentication, authorization/ownership checks, history preparation, query embedding, vector SQL retrieval, prompt construction, provider generation, citation validation, authorization revalidation and database persistence. Failed executed stages emit timing before rethrowing; non-executed stages emit nothing. Existing request IDs are reused; mode is general/grounded after request validation (authentication before route execution reports unknown). No token usage or chunk-count tracking was added. Focused mocked-provider tests cover both generation modes, successful and failed calls, correlation and content-free timing logs. No external API calls.

- Read Phase 2 report/progress and targeted chat, retrieval, worker, middleware, and app entry points.
- Extended `ChatPerformanceMiddleware`: configurable (`COMPANYOS_PERFORMANCE_LOGGING`, default enabled), monotonic total timing, request ID context propagation, response correlation header, and reusable privacy-safe structured stage recorder.
- Added benchmark safety/methodology README. Retrieval/Locust/ingestion runners are not yet implemented; no benchmark numbers are claimed.
- Focused chat/auth/retrieval regression: **51 passed, 5 skipped, 4 subtests passed**. No external provider requests.
- Steps A–E are complete. Earlier Phase 3.1 benchmark tooling and broader verification remain pending.
- Phase 3.1 is **not complete**. No Phase 3.2 work started.
