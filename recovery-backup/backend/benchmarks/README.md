# PostgreSQL retrieval benchmark

Phase 3.1.2A tooling is implemented. No PostgreSQL benchmark measurements have been collected in this task. Local tests use in-memory SQLite solely to validate synthetic fixture construction, not to measure retrieval.

## Dedicated database setup

On a local disposable PostgreSQL instance, create a separate database named exactly `companyos_bench` and install pgvector there (`CREATE EXTENSION vector`). Give a dedicated benchmark role CONNECT and CREATE privileges on that database and access to the vector extension. The runner does not install extensions or create/drop databases. Do not reuse the application database or `companyos_test`.

Set `COMPANYOS_BENCHMARK_DATABASE_URL` locally to `postgresql+psycopg://<benchmark-role>:<password>@127.0.0.1:<port>/companyos_bench` through your local secret setup. Do not commit or paste credentials into reports. Only loopback addresses or localhost are accepted; query parameters and alternate drivers/databases are rejected. The connection pins a loopback hostaddr and verifies `current_database()` before any DDL. Neither DATABASE_URL nor the ordinary integration-test URL is a fallback.

## Commands (from backend)

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_benchmark_retrieval.py -q
.\.venv\Scripts\python.exe -m benchmarks.retrieval --help
# Run separately when the dedicated database is ready; not executed in tooling work:
.\.venv\Scripts\python.exe -m benchmarks.retrieval --sizes 1000 --warmup 20 --iterations 200 --json benchmark-results/retrieval-1000.json
.\.venv\Scripts\python.exe -m benchmarks.retrieval --sizes 1000 10000 100000 --warmup 20 --iterations 200 --json benchmark-results/retrieval-all.json
```

Output files must be new (existing files are not overwritten). Keep generated result files and bulk data out of source control. Failures return a sanitized message rather than credential-bearing database exceptions. Missing credentials prevent execution, not utility tests.

## Method and JSON format

Each corpus gets a unique schema inside one transaction, always rolled back on success or failure. Table metadata is copied before creation and schema translation qualifies ORM SQL; ordinary application/test tables are never written. Each document contributes 100 chunks, giving exactly 1,000/10,000/100,000 chunks. Deterministic SHAKE-256 vectors contain 768 normalized float values. No SDK client, network embeddings, model generation, token counting or approximate index is used.

The repeating document distribution is 60% COMPANY, 20% HR_ONLY, 20% PRIVATE. Of all documents, 10% are deleted COMPANY documents and 10% have chunks only on an inactive COMPANY version. Independently constructed allowed chunk-ID sets validate every returned result for employee, HR and admin, including ten category-targeting probes per role before warmup. Admin can read private documents per production policy; nobody can retrieve deleted or inactive versions. Empty result lists also fail assertions because these fixtures always contain eligible chunks.

The existing `DocumentRetrievalService` runs with its default K=5 and a deterministic local embedding provider. Timings include query vector generation, production permission-aware SQL and ORM result materialization. They exclude assertion time, seeding, ANALYZE and EXPLAIN. Every corpus is analyzed, probed, warmed, then measured sequentially by role with one client. OS/database caches are not flushed; this is not a cold-cache or concurrent-load benchmark.

JSON includes raw measured milliseconds, per-query result counts, arithmetic mean and nearest-rank P50/P95 for each role; a representative last-query EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON); corpus size, warmup/iteration counts, UTC timestamp, OS/architecture/logical CPU count, PostgreSQL version and selected buffer/memory/parallel-worker settings. Plans and fixture text are synthetic. Results are emitted only after successful assertions and rollback of every requested corpus; failed runs do not produce success results. PostgreSQL execution remains to be validated on the designated database.

## Planned milestone: Phase 3.8 — Admin Performance and Analytics Dashboard

Planned only: an admin-authorized dashboard for aggregate latency, throughput, failures, provider usage and ingestion/retrieval health, using privacy-safe instrumentation and measured baselines. Access control, retention, aggregation and data-source design will be specified in that phase. No dashboard, endpoints, storage or analytics infrastructure are implemented here.
