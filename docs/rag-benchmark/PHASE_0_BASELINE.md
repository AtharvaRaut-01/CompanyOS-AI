# Phase 0 baseline — final verification

Verification date: 2026-11-30. Status: **Phase 0 complete; baseline verification passed**.

## Repository and integrity

- Branch: `feature/rag-benchmark-platform`.
- Candidate baseline: `89f3ba841425475e0ff6fc20dd5729c292a97898` (`cleaned code`).
- Previous baseline: `9a266591beff84c339e1d0df4fcc245a1182c27d`.
- Before this report, staged and unstaged diffs were empty and no untracked files were reported. This report is the only new source candidate; nothing was staged or committed.
- Comparing commits without rename detection yields 205 changed paths, including 186 under `recovery-backup/`. Changes include cleanup, reports/PDFs, the synthetic runner/results, and a broad archived application snapshot. The commit is therefore broader than minimal runtime cleanup. Preserve the archive pending an explicit retention decision.
- Tracked-path inspection found only example environment files, not live `.env` files, private document storage, database dumps, virtual environments, node_modules, bytecode or caches. Credential-pattern scanning found documented placeholder/test database URLs and no recognized provider-key/private-key signatures. PDF text was extracted and scanned for key signatures. This is a scoped source scan, not proof that arbitrary text/images cannot contain sensitive information.
- Existing permission-locked temporary directories were not traversed or altered intentionally; Git emitted access warnings for them.

## Implemented architecture and retained features

FastAPI/Pydantic backend; SQLAlchemy, Alembic, psycopg and PostgreSQL/pgvector; React/TypeScript/Vite frontend; Docker API, worker, database and Nginx frontend deployment. Authentication, role guards, password-change enforcement, document access policy, request size limits, rate limiting and trusted-proxy configuration remain.

The active pipeline still supports PDF/DOCX/TXT extraction (`backend/app/services/document_extraction.py`), token-aware chunking (`document_chunking.py`), embedding generation and validation (`embedding_service.py`), vector storage (`backend/app/models/document.py`), exact retrieval (`document_retrieval.py`), grounded prompts/generation (`llm_service.py`), citation validation and insufficient-evidence fallback (`backend/app/routes/chat.py`). Conversation history and evidence dependencies remain. The ingestion worker retains leases, retry handling, persisted extraction/embedding reuse and active-version lifecycle handling (`backend/app/workers/ingest_documents.py`). Scanned PDFs can be marked `needs_ocr`; OCR execution is not implemented.

## Removed features

Phase 0.3 removed the active `/api/rbac/*` demonstration router, seven endpoint-only tests and three unused starter assets. Actual role enforcement remains in production routes. Three admin-provisioning tests moved to `backend/tests/test_admin_provisioning.py`; document visibility/lifecycle coverage remains in `test_role_filtering.py`. Historical copies remain in the archive.

## Simple RAG configuration

These are source defaults, not a reading of live environment overrides:

- Embedding model `gemini-embedding-2`, 768 dimensions; provider output shape and finite numeric values are validated.
- Exact pgvector cosine distance ascending, then chunk UUID; K=5 by default, supported range 1–100. No production lexical fusion, ANN, reranker or relevance cutoff.
- Before LIMIT, predicates enforce role visibility, non-deleted document, active version, completed extraction/embedding, matching model/dimensions and non-null embedding.
- Employee: COMPANY; HR: COMPANY and HR_ONLY; admin: COMPANY, HR_ONLY and PRIVATE. Grant records do not override this policy.
- Chunk target/overlap/min/max: 700/100/100/800 tokens. Embedding batch 8; retry limit 3 with bounded backoff. Worker ingestion attempts 3, lease 300 seconds, renewal 60 seconds, polling 5 seconds.
- Generation default `gemini-3.5-flash-lite`; conversation history budget 2,400 tokens and 24 messages. Sources: `backend/app/config.py`, `services/document_retrieval.py`, `services/document_access.py`, `services/embedding_service.py`, `services/conversation_memory.py`, `routes/chat.py`.

## Evaluation and experimental infrastructure

Implemented deterministic tests use SHA-256 feature-hash embeddings and synthetic labeled corpora. Retrieval metrics include Recall@K, Precision@K, MRR@K, hit rate and latency summaries. Mocked-answer checks verify explicit facts, citation IDs, abstention, conflict wording and numeric mismatch flags; they do not establish general semantic correctness or faithfulness.

`backend/evaluation/benchmark_retrieval.py` measures exact retrieval at 100/1,000/10,000/50,000 chunks across three roles, capturing P50/P95 service/SQL latency and SQL execution plans. Its existing result JSON is historical evidence, not a measurement rerun in this phase.

The test-only PostgreSQL lexical/RRF experiment combines dense top-five and English full-text top-five with reciprocal rank scores 1/(60+rank). It shares authorization predicates. It is exploratory and has no production strategy interface or independent tuning split. Hybrid and OKF are proposed capabilities only.

Infrastructure decisions carried forward from Phase 0.4:

| Component | Decision |
|---|---|
| Exact retrieval, deterministic fixtures and existing artifacts | Retain |
| Evaluation helpers and benchmark run/observation schema | Refactor later into a common versioned experiment framework |
| Chat performance schema | Reuse later for operational telemetry where appropriate |
| Archived benchmark/import/analytics implementations | Reuse selected ideas later; do not restore wholesale |
| DocumentReadGrant/DocumentManagementGrant | Retain physically; deprecate conceptually pending data/policy review |

Migrations `e912ab034512` and `a241bb9306e1` remain unchanged. Active ORM/readers/writers for their metrics tables are absent. Run-level strategy/configuration and aggregate latency fields are partially reusable; future per-query evidence, answers, citations, quality metrics, token usage and cost need explicit design. Archived import formats differ from the current runner.

## Actual verification results

| Check | 2026-11-30 result |
|---|---|
| Complete backend invocation | 197 passed, 86 subtests passed, zero skips (13.72 seconds) |
| Retrieval/ingestion/evaluation subset | 12 passed, zero skips (3.36 seconds) |
| Disposable PostgreSQL startup | Passed: Docker Engine 29.4.1; pgvector/pgvector:pg18-trixie, vector extension 0.8.7; isolated companyos_test database, loopback-only port and temporary storage |
| Test schema cleanup | Passed: zero non-system/non-public schemas and zero public base tables after both test runs |
| Disposable container cleanup | Passed: only companyos-phase05-final-test was stopped and automatically removed; all four existing CompanyOS container IDs remained running |
| Frontend lint | Passed |
| Frontend production build | Passed; existing 1,125.39 kB JS bundle warning |
| Python compilation | Passed for tracked active app, tests, migrations and evaluation Python files, in memory without bytecode writes |
| Python dependency consistency | `pip check`: no broken requirements |
| npm dependency consistency | `npm ls --depth=0`: passed |
| Alembic graph | History resolved; single head `a241bb9306e1`; no migrations applied |
| Git diff whitespace check | Passed after the baseline report update |

Final results exactly match Phase 0.3: 197 passed, 86 subtests, no skips and 12 passing focused integration/evaluation cases. The earlier Phase 0.5 attempt produced 188 passed/9 skipped and 4 passed/8 skipped because Docker was unavailable. After Docker Desktop started, both suites were rerun with DOCUMENT_RETRIEVAL_TEST_DATABASE_URL targeting only the disposable companyos_test database. Application DATABASE_URL and GEMINI_API_KEY were blank; no external provider calls were made. Frontend, compilation, dependency and Alembic results above remain from the preceding successful Phase 0.5 checks; no application, migration or dependency changes occurred between attempts.

## Known limitations and deferred cleanup

There are no remaining Phase 0 verification blockers. No live-model semantic verification has been performed. Preserve archived snapshots, historical results, grant models/migrations and locked temporary directories. Archive duplication and generated PDFs/results warrant a future retention review, not deletion in this phase. The large frontend bundle warning remains. Source defaults may differ from deployment overrides, which were not inspected.

## Security invariants and Phase 1 acceptance criteria

Future strategies must apply the same authorization and lifecycle predicates before candidate selection, including lexical/graph/knowledge retrieval paths. They must never expose unauthorized evidence, storage paths or stale versions; citations must reference supplied authorized evidence, and authorization must be rechecked before answer persistence. Preserve authentication, current-user role resolution, password-change gates, request protections, prompt/evidence separation, abstention behavior and conversation evidence redaction.

The final database regressions have passed. Phase 1 remains a separate authorized task and was not started. Its design should specify a shared strategy interface and evidence representation; versioned datasets/configuration; per-query rankings, answers/citations and stage latency; evaluator provenance and quality metrics; explicit token/cost accounting; and equal authorization/lifecycle coverage for all strategies. Deterministic regressions and authorized live-model evaluations must be reported separately. Hybrid and OKF implementation are outside Phase 0.
