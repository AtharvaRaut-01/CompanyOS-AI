# CompanyOS — Phase 1 Baseline

**Assessment date:** 20 November 2026  
**Phase 1:** Complete for the verified local MVP baseline. Live Gemini behavior remains pending explicit approval and verification.

## Architecture

```text
React 19 / TypeScript / Vite ── browser API ──> FastAPI
          │                                      ├── JWT auth, RBAC, REST
          └── Nginx (Compose)                    ├── Gemini generation/embeddings
                                                 ├── SQLAlchemy + Alembic
                                                 └── PostgreSQL + pgvector
                                                        ▲
                                           ingestion worker (leased jobs)
```

Compose defines PostgreSQL/pgvector, migrations, API, worker, and Nginx. The API stores documents in private filesystem storage; the worker extracts PDF/DOCX/TXT, chunks and embeds text, and activates complete versions. Tests use pytest, a dedicated PostgreSQL test database, and Playwright/Chrome. Sources: `compose.yaml`, `backend/app/`, `backend/alembic/`, `frontend/src/`, `frontend/e2e/`.

## Final regression run

| Check | Result |
|---|---|
| Backend, including PostgreSQL/pgvector | **179 passed**, 0 failed, 0 skipped; 69 subtests passed |
| Frontend lint | Passed |
| TypeScript + production build | Passed; Vite warns that the main JS chunk is 1.125 MB minified |
| Playwright, real browser → Vite → FastAPI → isolated PostgreSQL | **6 passed**, 0 failed, 0 skipped |

Playwright exercised admin login, employee and HR provisioning/password changes, role boundaries, source citations/history, conversation ownership denial, logout and invalid-session recovery, and synthetic upload through worker completion. Generation and embeddings were deterministic mocks; the real ingestion worker and PostgreSQL were used. Console, page, failed-request, and HTTP 5xx diagnostics had no unexpected findings. The Vite build required local process permission after sandboxed `spawn EPERM`.

The E2E runner now verifies its maintenance URL matches the dedicated test URL, restricts the cluster database inventory, refuses name collisions, drops only its successfully created random database, and uses temporary document storage. Final cleanup left only `companyos_test` and `postgres`; no E2E database/storage remained.

## Repository changes and hygiene

Working tree has no staged changes. Modified/new files are:

- **Step 1/earlier test setup:** `backend/pytest.ini`, `backend/requirements-test.txt` (untracked); backend test configuration/dependencies.
- **Earlier security tests:** `backend/tests/test_chat.py` (modified; regression coverage for citation authorization).
- **Step 5 RAG evaluation:** `backend/evaluation/README.md`, `rag_corpus.json`, `rag_questions.json`, `backend/tests/test_rag_evaluation.py`, and `backend/tests/test_document_ingestion_postgres.py` (new). The corpus and 24-question set are synthetic.
- **Step 6 browser verification:** `backend/e2e/run_e2e.py`, `frontend/e2e/README.md`, `frontend/e2e/companyos.spec.ts`, and `frontend/.gitignore` (now ignores Playwright outputs).

`git diff --check` is clean. `.env*`, `.venv`, database files, `node_modules`, and build output are ignored. No credentials or API keys are staged or present in the untracked file list; no generated Playwright artifacts remain. No commit or push was made. The only non-Phase-1 changes are the local verification artifacts listed above; no application business logic was changed.

## Current maturity

**Stage: Verified functional MVP.** Authentication, session invalidation, forced password change, role checks, document isolation, upload, worker processing, retrieval, citation IDs, conversation history, migrations, and browser-to-backend flows have automated evidence. The regression baseline is reproducible locally. Production model behavior, operations, and public deployment controls have not been established, so Beta-ready and Production-ready are not supported classifications.

| Area | Score / 10 | Basis |
|---|---:|---|
| Backend | 7.5 | Broad API, ingestion, and PostgreSQL test coverage; operational controls remain |
| Frontend | 7 | Lint/build and core browser flows pass; large bundle and limited UX error-path coverage |
| AI/RAG | 5.5 | Synthetic retrieval metrics and deterministic grounding checks; live model/semantic quality unverified |
| Security | 6.5 | Auth/RBAC/isolation regressions pass; browser-readable bearer token and deployment controls remain |
| Testing | 8.5 | Unit, API, pgvector, ingestion, and browser-to-backend coverage |
| Deployment | 5.5 | Compose/migrations/health checks exist; TLS, backup, and monitoring evidence is incomplete |
| Overall maturity | 6.5 | Credible, verified local MVP; material production readiness work remains |

## RAG baseline and limitations

The synthetic retrieval evaluation uses 18 answerable questions from 24 total, deterministic feature-hash vectors, isolated PostgreSQL/pgvector, current top-K retrieval, and K=1/3/5. Recall@K was **0.806 / 0.889 / 1.000**; precision **0.889 / 0.352 / 0.233**; MRR **0.889 / 0.889 / 0.917**; hit rate **0.889 / 0.889 / 1.000**. Mean local service-call latency was **5.03 ms** (median **4.75 ms**), excluding Gemini/network time. All six no-support/inaccessible questions still returned candidates. This is a fixture benchmark, not production relevance or answer-faithfulness measurement.

Citation ID allowlisting and authorization redaction have deterministic test coverage; semantic claim-to-source support and live abstention do not. Scanned PDFs require OCR and remain inactive. Separate duplicate uploads are not deduplicated. Live Gemini embeddings/generation are **pending**, not passed.

## Risks and priority

| Priority / classification | Risk and impact |
|---|---|
| **P1 — Required before public production** | JWTs are held in `sessionStorage`, so an XSS flaw could expose bearer tokens. No confirmed XSS was found. Consider an HttpOnly, Secure, SameSite cookie design and maintain strict output/input protections. |
| **P1 — Required before public production** | Rate limiting is process-local; it does not coordinate across API replicas or persist through restarts. Use shared limiting before horizontal deployment. |
| **P1 — Required before public production** | Compose is local HTTP-oriented; TLS termination, certificate lifecycle, and production secret management/rotation are not demonstrated. |
| **P1 — Required before public production** | No backup/restore procedure or recovery-point evidence was found. Add and rehearse database and document-storage recovery. |
| **P1 — Required before controlled beta** | Worker leases/retries exist, but worker health, alerting, and durable operational recovery are not demonstrated. Add monitoring and an operator recovery runbook. |
| **P1 — Required before controlled beta** | Live Gemini behavior is unverified. Retrieval returned candidates for all six unsupported/inaccessible synthetic questions; model abstention and factual faithfulness need bounded evaluation. |
| **P1 — Required before public production** | Citation IDs are allowlisted, but citation-to-claim entailment is not validated. Establish human-reviewed answer-quality baselines and monitoring. |
| **P2 — Performance/scalability** | Current retrieval orders by cosine distance with top-K but no vector index was found. This is not a present defect at tested scale; measure on representative corpus sizes before selecting an index. |
| **P2 — Optional/coverage** | OCR is unsupported for scanned or mixed PDFs; such documents enter `needs_ocr`. Define user-facing handling or add OCR if corpus needs it. |
| **P2 — Performance** | Production JS bundle is 1.125 MB minified and triggers Vite’s 500 KB warning. Measure route usage and split code if load performance warrants it. |

## Live Gemini smoke proposal — not executed

No approval to make external calls was given, so no Gemini request was made and no key was read. Proposed smoke, using `GEMINI_EMBEDDING_MODEL` (configured default `gemini-embedding-2`) and `GEMINI_MODEL` (configured default `gemini-3.5-flash-lite`): one synthetic chunk embedding, one synthetic query embedding, one supported grounded answer, and one no-evidence abstention request — **4 logical provider calls maximum**, with embedding retries set to zero. A retrieval/authorization check would run in a unique isolated test schema; only authorized synthetic evidence would reach generation. Cleanup would remove only the unique schema and temporary files. Expected billing depends on the active Google project, model pricing, and account terms; check current pricing before approval. No confidential document would be sent. This would not independently prove semantic citation entailment; that requires human review.

## Readiness and next work

| Use | Ready? |
|---|---|
| Local development | **Yes** |
| Portfolio demonstration | **Yes**, using synthetic data and clearly labeling model mocks |
| Controlled private beta | **Not yet** — first verify live Gemini behavior and add operational alerting/recovery controls |
| Public production | **No** — address P1 security, TLS/secrets, backups, monitoring, and model-quality evidence |

Recommended Phase 2 order:

1. Obtain explicit approval, then run the bounded Gemini smoke and human-review its answers/citations.
2. Select a production session strategy that reduces JavaScript token exposure; threat-model XSS and CSRF.
3. Add shared rate limiting and production TLS/secret rotation.
4. Implement and rehearse PostgreSQL plus document-storage backups and restore.
5. Add worker health/alerts and measure retrieval at representative corpus sizes before indexing changes.

**Phase 1 status: COMPLETE** for stabilization and repeatable local verification. Live Gemini remains pending approval; this is an explicit limitation, not a passing check. Phase 2 has not started.
