# CompanyOS AI — Project Context Snapshot

Status labels: **IMPLEMENTED** means present in code; **PARTIAL** means a working slice exists with material scope limits; **PLANNED** is stated in repository documentation as future work; **UNKNOWN** means the repository does not establish the answer. Snapshot based on current repository files; no tests or application code were run while preparing it.

## 1. Project Overview

**IMPLEMENTED** CompanyOS AI is an internal, local-first enterprise chat workspace. It targets company employees, HR staff, and administrators. It combines general Gemini chat with role-controlled company document search, persistent conversations, document administration, and account administration. It is not a public self-service product: accounts are provisioned by administrators/operators.

## 2. Technology Stack

- **Frontend — IMPLEMENTED:** React 19, TypeScript 7, Vite 8, React Router 7, Tailwind CSS 4, react-markdown, remark-gfm, Lucide icons. Playwright is present for browser E2E.
- **Backend — IMPLEMENTED:** Python 3.10+, FastAPI, Pydantic Settings, SQLAlchemy 2, Alembic, Uvicorn.
- **Database — IMPLEMENTED:** PostgreSQL via psycopg; pgvector extension and 768-dimensional vectors for document chunk embeddings. SQLite compatibility is used in unit tests, not for vector retrieval.
- **LLM/embeddings — IMPLEMENTED:** Google Gemini through `google-genai`; generation model defaults to `gemini-3.5-flash-lite`; embedding model defaults to `gemini-embedding-2`.
- **Parsing/security — IMPLEMENTED:** pypdf, python-docx, python-multipart, Argon2 (`argon2-cffi`), PyJWT, email validation. Dependencies are pinned in `backend/requirements.txt`; frontend dependencies/scripts are in `frontend/package.json`.
- **Infrastructure — PARTIAL:** separate API, Vite dev server, and polling ingestion worker; local filesystem document storage. No container/orchestrator or hosted production deployment configuration was found in the inspected repository.

## 3. Architecture

The React SPA calls FastAPI `/api/*` routes (Vite proxies to local port 8000). FastAPI routes use SQLAlchemy sessions and PostgreSQL. `app/dependencies/auth.py` resolves bearer-token identity and access checks; route handlers delegate domain work to `app/services/`. The worker independently claims ingestion jobs and processes stored files. Chat uses Gemini and, when relevant documents are available, query embeddings plus PostgreSQL cosine-distance retrieval.

Key layout:

- `backend/app/routes/`: auth, admin, chat, documents, RBAC, health APIs.
- `backend/app/services/`: authentication, audit, LLM, conversation memory, document access/storage/extraction/chunking/embedding/retrieval, RAG evaluation.
- `backend/app/models/`, `schemas/`, `dependencies/`, `middleware/`, `workers/`: persistence, API contracts, authorization, request controls, background processing.
- `backend/alembic/versions/`: ordered schema migrations.
- `backend/tests/`, `backend/evaluation/`: unit/integration tests and synthetic RAG fixtures.
- `frontend/src/{pages,components,layouts,auth,api,types}`: SPA screens, guards, shared layout, auth state, API clients, types.

## 4. Implemented Features

- **IMPLEMENTED:** bearer-token sign-in, profile, password changes, administrator user listing/provisioning/deactivation, role-specific example endpoints, security audit log, admin overview.
- **IMPLEMENTED:** persistent user-owned conversations, general chat and evidence-grounded chat, citations, conversation history, history listing/detail, access-sensitive history redaction.
- **IMPLEMENTED:** administrator upload of PDF/DOCX/UTF-8 TXT; asynchronous extraction and embedding; versioned documents and jobs; document visibility and soft deletion; readable-document listing/detail and source-chunk inspection.
- **IMPLEMENTED:** admin job monitoring, filtered/paginated admin user and job views, rate limits and upload request-size middleware.
- **PARTIAL:** document search is vector retrieval only; no UI-backed editing/version upload or OCR pipeline was confirmed.

## 5. Authentication & Security

- **IMPLEMENTED:** roles `employee`, `hr`, `admin`; public `/api/auth/register` explicitly returns 403. Admin provisioning accepts employee/HR roles; initial admin is provisioned through `python -m app.provision_admin`.
- Passwords use Argon2 hashes. Admin-created accounts receive a generated one-time temporary password and must change it before ordinary protected use. Responses omit password hashes. User accounts have active/verified/password-change/auth-version state.
- JWT bearer tokens use `JWT_SECRET_KEY` and configurable expiry (default 30 minutes). Current role and account state are checked from the database; auth-version invalidates old tokens after password change/deactivation. No refresh-token or HttpOnly-cookie flow exists.
- Frontend stores the token in tab-scoped `sessionStorage`; JavaScript can read it. **Security limitation:** XSS could expose it.
- Route RBAC: employee-level access is open to all roles; HR access to HR/admin; admin routes to admin only. Conversation data is owner-scoped; foreign conversation IDs return 404.
- Document classifications are `COMPANY` (all roles), `HR_ONLY` (HR/admin), and `PRIVATE` (admin). Current document ownership/read grants do not override classification; document management is admin-only. Grounded history redacts answers/citations tied to sources no longer readable.
- **IMPLEMENTED:** explicit validated CORS origins; Argon2; request-size limit; configurable process-local fixed-window limits for login, password changes, chat, provisioning and upload; append-only-style admin audit records. **LIMITATION:** rate counters are process-local, reset at restart, and use ASGI peer IP; forwarded IP is ignored. Multi-instance deployments need shared gateway/limiter and trusted proxy handling.
- Uploads live outside frontend serving path by default. Windows ACLs must be provisioned by deployment operator. Proxy body limits/timeouts are also deployment responsibilities.

## 6. RAG Pipeline

1. **IMPLEMENTED:** admin uploads PDF, DOCX, or UTF-8 TXT. Files are streamed into private storage with configured size/type checks; API returns 202 and document/version/job IDs.
2. A separate `python -m app.workers.ingest_documents` worker claims leased jobs with retries. Extraction preserves page/paragraph/table/heading locations; PDFs with no extractable text become `needs_ocr` (OCR absent).
3. Chunking prefers paragraph/sentence boundaries, uses Gemini token counting, and configurable target/overlap/min/max (defaults 700/100/100/800 tokens). Structural source metadata is retained.
4. Each chunk gets an individual Gemini Embedding 2 request, explicitly 768 dimensions, persisted in `vector(768)`. Job, extraction, and embedding status are tracked separately; only fully ingested versions can become active. Retries reuse completed extraction/chunks/vectors.
5. Chat builds contextual query from recent user questions, embeds it, and queries active, complete chunks with PostgreSQL cosine distance. Authorization predicates and document visibility/deletion checks are applied in retrieval. **No vector index/ANN is configured;** retrieval uses the cosine operator.
6. Gemini receives retrieved excerpts as untrusted evidence and must return structured answer plus source IDs. Citations are validated against supplied evidence and persisted with evidence dependencies. History is bounded by configured message/token budget and marked untrusted. If a source becomes unreadable, history response redacts dependent answer/citations.

## 7. Database

Migrations start with roles/users and add conversations/messages, pgvector document models, audit logs, auth-version, persisted extraction, verification/password state, OCR state, inherited memory evidence, and message evidence dependencies. Apply via Alembic (`backend/alembic.ini`, `backend/alembic/`).

Main entities: `roles` 1:N `users`; `users` 1:N `conversations`; conversations 1:N `messages`; messages 1:N `message_evidence_dependencies`; users own documents; documents 1:N `document_versions`; versions 1:N `document_chunks` and 1:1 `ingestion_jobs`. Documents also have read/management grant tables (classification rules currently govern effective access). Admin audit logs reference actor and optional target IDs. Versions include extraction text/locations, content hash, storage key, model/dimension/status metadata. Chunks store text, token count, source metadata and nullable 768-d vector. Migrations create pgvector extension and database triggers/constraints to ensure active versions are fully ingested.

## 8. API Endpoints

- **Health:** `GET /health`, `GET /health/database`.
- **Authentication:** `POST /api/auth/register` (disabled), `/login`, `/change-password`; `GET /api/auth/me`.
- **Users/admin:** `GET/POST /api/admin/users`, `POST /api/admin/users/{user_id}/deactivate`; `GET /api/admin/overview`, `/ingestion-jobs`, `/audit-logs`.
- **RBAC examples:** `GET /api/rbac/employee`, `/hr`, `/admin`.
- **Chat/history:** `POST /api/chat`; `GET /api/chat/conversations`, `/api/chat/conversations/{conversation_id}`.
- **Documents:** `POST /api/documents`; `GET /api/documents`, `/{document_id}`; source chunk `GET /api/documents/{document_id}/versions/{version_id}/chunks/{chunk_id}`; job detail `GET /api/ingestion-jobs/{job_id}`; `PATCH /api/documents/{document_id}/visibility`; `DELETE /api/documents/{document_id}`. Document detail/job access requires applicable readability/admin rules.

## 9. Frontend

**IMPLEMENTED:** routes/screens for login, mandatory password change, chat, document list/detail, admin dashboard, ingestion-job list/detail. `ProtectedRoute`, `PasswordChangeCompleteRoute`, and `AdminRoute` guard navigation; `AuthenticatedLayout` provides sidebar/profile/logout navigation. API clients are separated by auth/chat/documents/admin. Chat renders Markdown/code and citations; document screens support admin upload and visibility management. UI routes live in `frontend/src/App.tsx`.

## 10. Testing

**IMPLEMENTED:** backend uses `unittest` discovery and has tests for auth, RBAC, chat/memory/LLM, admin functions, rate limits, security config, models, document handling/chunking/embedding/retrieval, and database health. PostgreSQL retrieval integration tests use an explicitly configured disposable test database with pgvector. Deterministic RAG fixtures report retrieval metrics and fixed answer-quality checks; this is not a general semantic faithfulness score. Frontend offers TypeScript/Vite build, oxlint, and Playwright E2E scripts using isolated synthetic DB/data and mocked Gemini. **Latest results: UNKNOWN**; no test run was performed for this snapshot and no verified recent result is recorded here.

## 11. Deployment

**PARTIAL:** documented local Windows development and migration/worker commands. No deployment manifests or production hosting setup were identified. Before production: configure HTTPS frontend CORS origin, strong JWT secret, PostgreSQL+pgvector, private storage with restrictive ACLs, edge upload size/time controls, and shared rate limiting/trusted proxy strategy. Gemini model availability depends on the account. Production readiness is **UNKNOWN/not demonstrated**.

## 12. Known Issues & Limitations

- **IMPLEMENTED limitation:** OCR is absent; scanned/image-only PDF becomes `needs_ocr`.
- **IMPLEMENTED limitation:** cosine retrieval has no vector index/approximate search; scalability may be limited as corpus grows.
- **IMPLEMENTED limitation:** rate limit state is per process and peer-IP based, unsuitable alone for multi-instance deployment.
- Browser-held bearer token is readable by JS; no refresh or HttpOnly cookie mechanism.
- No confirmed employee/HR document upload or management UI/API. Document upload is admin-only despite grant tables existing.
- **UNKNOWN:** production deployment, observability/alerting, backup/restore, malware scanning, retention policy, and load behavior are not established by repository evidence.
- No verified current test results; do not infer pass status from test files or README commands.

## 13. Next Development Priorities

1. Add deployment topology and production configuration, secrets management, health/observability, backups and restore procedure.
2. Replace process-local rate limiting with a shared limiter or gateway controls; define trusted proxy behavior.
3. Add vector index strategy and benchmark retrieval latency/quality at realistic corpus sizes.
4. Add OCR or clearly expose OCR workflow for scanned PDFs.
5. Harden browser authentication against XSS/token theft (e.g. evaluate secure cookie/session architecture and CSP).
6. Add upload malware scanning, retention/deletion policy, and storage cleanup/reconciliation for soft-deleted records.
7. Improve retrieval/answer evaluation with representative, permission-sensitive corpora and explicit regression thresholds.
8. Add document version replacement and lifecycle UX if required; test that active-version and evidence-redaction invariants remain intact.

These are recommendations derived from current scope; they are not repository-marked roadmap commitments.

## 14. Local Development

From `backend`: create/activate venv, `python -m pip install -r requirements.txt`, copy `.env.example` to `.env`, then `alembic upgrade head`, `uvicorn app.main:app --reload`, and separately `python -m app.workers.ingest_documents`. Provision initial admin with `python -m app.provision_admin ...`. From `frontend`: `npm install`, `npm run dev`. Documented checks (not run here): backend `python -m unittest discover -s tests -q`; frontend `npm run build`, `npm run lint`; E2E `npm run test:e2e` with isolated DB setup.

Environment variable names: `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_EMBEDDING_MODEL`, `DATABASE_URL`, `JWT_SECRET_KEY`, `JWT_ACCESS_TOKEN_EXPIRE_MINUTES`, `CORS_ALLOWED_ORIGINS`, `CORS_ALLOW_CREDENTIALS`, `DOCUMENT_STORAGE_DIR`, `DOCUMENT_MAX_UPLOAD_SIZE_BYTES`, `DOCUMENT_WORKER_POLL_INTERVAL_SECONDS`, `DOCUMENT_MAX_INGESTION_ATTEMPTS`, `DOCUMENT_CHUNK_TARGET_TOKENS`, `DOCUMENT_CHUNK_OVERLAP_TOKENS`, `DOCUMENT_CHUNK_MIN_TOKENS`, `DOCUMENT_CHUNK_MAX_TOKENS`, `DOCUMENT_EMBEDDING_BATCH_SIZE`, `DOCUMENT_EMBEDDING_MAX_RETRIES`, retry backoff variables, worker lease variables, `CHAT_HISTORY_TOKEN_BUDGET`, `CHAT_HISTORY_MAX_MESSAGES`, `RATE_LIMIT_*`, `DOCUMENT_RETRIEVAL_TEST_DATABASE_URL`, `COMPANYOS_E2E_ADMIN_DATABASE_URL`.

## 15. Critical Design Decisions

- Identity and role are resolved from the database on protected requests; never trust a client-supplied user ID or role. Public role registration stays disabled.
- Authorization is enforced in retrieval queries, not just in the UI. Document classification controls visibility; grants/ownership do not bypass it. Preserve 404 behavior for inaccessible owned resources where used to prevent ID disclosure.
- Treat document content and conversation history as untrusted prompt input. Grounded answers cite only supplied current evidence; persist provenance so subsequent access changes can redact history.
- Keep ingestion asynchronous and status-separated. Do not activate a version until extraction and every vector are complete; preserve idempotent/retry behavior and worker lease safety.
- Embedding dimension is fixed at 768 to match PostgreSQL `vector(768)`; model/dimension compatibility must remain explicit during any model change/migration.
- Keep uploaded files outside frontend-served directories, enforce streaming limits at app and edge, and provision OS-level private storage permissions.
- Keep migrations as the schema source of truth; maintain PostgreSQL-specific retrieval/invariant tests because SQLite cannot validate pgvector behavior or database triggers.
