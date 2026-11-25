# CompanyOS AI

CompanyOS AI is a local AI chat workspace with a React/Vite frontend and a
FastAPI backend powered by Google's Gemini API.

## Run the isolated Docker stack

Docker Compose runs a separate PostgreSQL 18/pgvector database, API, ingestion
worker, and Nginx-served frontend. It does not connect to or copy data from the
Windows development database. PostgreSQL has no host port; only the frontend is
published, on `http://localhost:8080`.

1. Install Docker Desktop with Compose support.
2. Copy `.env.docker.example` to `.env.docker`. Set unique, strong values for
   `POSTGRES_PASSWORD` and `JWT_SECRET_KEY`, and add your `GEMINI_API_KEY`.
   Keep `.env.docker` private; it is ignored by Git and excluded from images.
3. Start the stack from the repository root:

   ```powershell
   docker compose --env-file .env.docker up --build -d
   ```

   Compose waits for PostgreSQL health, runs Alembic to `head` using the same
   backend image, then starts the API and worker after migration succeeds. The
   frontend starts after the API health check passes.
4. Open `http://localhost:8080`. Check status/logs with
   `docker compose --env-file .env.docker ps` and
   `docker compose --env-file .env.docker logs -f db migrate backend worker frontend`.
5. Stop containers with
   `docker compose --env-file .env.docker down`. Named volumes
   `companyos-ai-pgdata` and `companyos-ai-documents` persist database contents
   and private uploads across restarts. Do not remove these volumes unless you
   intend to permanently delete this Docker stack's data.

For a schema change, the normal startup migration service applies pending
migrations. To apply explicitly, run
`docker compose --env-file .env.docker run --rm migrate`. Troubleshoot startup
by checking `db` health first, then `migrate` logs; API readiness is available
internally at `/health/database`. The Nginx proxy accepts uploads up to 11 MiB
to allow the default 10 MiB file plus multipart overhead, and gives API
requests up to 120 seconds to complete.

The Compose database uses the fixed `companyos_docker` database and
`companyos_app` role, and its URL targets the internal `db` service. If you
change the Compose project/resource names, verify the new volume/network names
before startup so an unrelated existing Docker resource is never reused.

## Requirements

- Python 3.10 or newer
- Node.js 20.19+ or 22.12+
- A Gemini API key created in [Google AI Studio](https://aistudio.google.com/app/apikey)

## Configure and run the backend (Windows)

Open PowerShell in `backend` and create the project virtual environment:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Create a Gemini API key in Google AI Studio and add it to `backend/.env` as
`GEMINI_API_KEY`. Keep this file private and do not commit it.

Set `DATABASE_URL` in `backend/.env` to your PostgreSQL connection URL. For a
local PostgreSQL instance named `companyos`, use the `DATABASE_URL` example in
`backend/.env.example` and replace its password placeholder. URL-encode special
characters in the username or password.

Set `JWT_SECRET_KEY` to a cryptographically random value of at least 32 bytes
and keep it private. For example, generate one locally with
`python -c "import secrets; print(secrets.token_urlsafe(48))"` and store it in
`backend/.env`. `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` defaults to 30 and can be set
from 1 through 1440.

`CORS_ALLOWED_ORIGINS` is a JSON array of explicit frontend origins and defaults
to `["http://localhost:5173"]`. Set it to the deployed HTTPS origin before
production use. Wildcards and non-HTTP origins are rejected. Bearer-token
requests do not require browser credentials, so `CORS_ALLOW_CREDENTIALS`
defaults to `false`.

Private document uploads are stored outside the frontend in
`backend/private_document_storage` by default. Configure `DOCUMENT_STORAGE_DIR`
to use another private location. `DOCUMENT_MAX_UPLOAD_SIZE_BYTES` defaults to
10 MiB, `DOCUMENT_WORKER_POLL_INTERVAL_SECONDS` defaults to 5, and
`DOCUMENT_MAX_INGESTION_ATTEMPTS` defaults to 3.

The upload endpoint enforces the configured file limit while streaming the file
to private storage and rejects request bodies larger than the file limit plus
64 KiB of multipart overhead before FastAPI parses the form. In production,
configure the reverse proxy or API gateway with a request-body limit matching
`DOCUMENT_MAX_UPLOAD_SIZE_BYTES` plus 64 KiB (10 MiB plus 64 KiB by default)
and suitable request timeouts; the application limit does not replace edge
resource controls.

On Windows, the application does not set NTFS ACLs. Provision a dedicated
storage directory and restrict it to the API service identity, `SYSTEM`, and
administrators. For example, from an elevated PowerShell prompt, replace the
path and service identity below with the deployment's actual values, then
inspect the resulting ACL with `icacls`:

```powershell
$StoragePath = 'C:\CompanyOS\private_document_storage'
$ApiIdentity = 'MACHINE\companyos-service'
New-Item -ItemType Directory -Force $StoragePath
icacls $StoragePath /inheritance:r
icacls $StoragePath /grant:r "$($ApiIdentity):(OI)(CI)F" "SYSTEM:(OI)(CI)F" "BUILTIN\Administrators:(OI)(CI)F"
icacls $StoragePath
```

Do not store uploads in a directory served by the frontend or grant access to
untrusted users.

The default model is `gemini-3.5-flash-lite`. To select another model that is
available to your Gemini API account, set `GEMINI_MODEL` in `backend/.env`.
The configured model can be checked against the account's available models
before use.

Start the API from the `backend` directory:

```powershell
uvicorn app.main:app --reload --no-proxy-headers --workers 1
```

The API and interactive docs are available at `http://127.0.0.1:8000` and
`http://127.0.0.1:8000/docs`. The health check is `GET /health`; protected chat
requests use `POST /api/chat` with a JSON body such as `{"message":"Hello"}`.
Check the PostgreSQL connection with `GET /health/database`.

## Authentication API

- Public registration is disabled. Accounts are created through a trusted
  administrator provisioning process; clients cannot submit a role or role ID.
- Administrators create employee and HR accounts with
  `POST /api/admin/users`. The response contains a cryptographically generated
  temporary password once. The new account must call
  `POST /api/auth/change-password` before using normal protected resources.
- Administrators can deactivate accounts with
  `POST /api/admin/users/{user_id}/deactivate`; existing access tokens stop
  working on their next protected request. Administrators cannot deactivate
  themselves.
- Administrators can review paginated security-relevant mutations through
  `GET /api/admin/audit-logs`; employee and HR accounts cannot access it.
- `POST /api/auth/login` accepts `email` and `password`, returning a bearer
  access token and safe user profile.
- `GET /api/auth/me` returns the authenticated user profile. Send the token in
  the `Authorization: Bearer <token>` header.

Passwords are stored as Argon2 hashes. User responses never include the
password hash. JWT access tokens are signed using `JWT_SECRET_KEY`. Existing
accounts remain verified during the verification-status migration; accounts
created through trusted provisioning are explicitly verified before access.
Future ORM/database-created users default to unverified unless the trusted
provisioning workflow explicitly sets verification.

The frontend provides sign-in and mandatory first-login password-change screens
for existing accounts. It stores the
access token in `sessionStorage` and sends it as a bearer token. This keeps the
token scoped to the browser tab session, but JavaScript can still read it; an
XSS vulnerability could expose it. The current bearer-token API does not issue
HttpOnly cookies, and no refresh token is used. Sign out from the profile menu
to remove the stored token.

## Protected chat and history

`POST /api/chat`, `GET /api/chat/conversations`, and
`GET /api/chat/conversations/{conversation_id}` require a valid access token in
the `Authorization: Bearer <access_token>` header. A chat request may include
the `conversation_id` returned by its previous response to continue that
conversation; when omitted, a new conversation is created. The authenticated
user is taken from the JWT, never from a request-body user ID.

Chat messages may contain up to 8,000 Unicode characters (counted as Unicode
code points). Empty and whitespace-only messages, and longer messages, receive
FastAPI's standard `422 Unprocessable Entity` validation response before chat
history, retrieval, model generation, or persistence is reached. Valid input is
stored and sent without trimming or truncation, including intentional leading
and trailing whitespace. This limit applies to both General and Company
Documents mode.

Chat messages are limited to 8,000 Unicode code points after JSON decoding.
This is a character-count limit, not a strict HTTP request-body byte limit.
JSON escaping, whitespace, and other request fields may increase the encoded
payload size. Production deployments should enforce an independently configured
request-body size limit at the reverse proxy.

Conversation lists and histories are scoped to their owner. Accessing a
conversation that belongs to another user returns `404`, the same response
used for a conversation that does not exist. Missing, invalid, or expired
tokens return `401`. Conversations and their user/assistant messages are
stored in PostgreSQL.

## Document upload and extraction

Document endpoints require a bearer access token. Only administrators can
upload a PDF, DOCX, or UTF-8 TXT file with `POST /api/documents` as multipart
form data. The optional `title` and `visibility` fields default to the filename
stem and `COMPANY`. Uploads return `202 Accepted` with document, version, and
ingestion job IDs; extraction is performed by a separate worker:

```powershell
python -m app.workers.ingest_documents
```

`GET /api/documents` lists only documents readable by the current user, and
`GET /api/documents/{id}` applies the same access rules. `COMPANY` documents
are readable by all three supported roles; `HR_ONLY` documents are readable by
HR and administrators; `PRIVATE` documents are readable only by administrators.
Ownership and old read grants do not override classification. Document
management, including deletion and classification changes through
`PATCH /api/documents/{id}/visibility`, is administrator-only. Ingestion job
details are also administrator-only. Grounded conversation history redacts
answers and citations whose source documents are no longer readable to the
current user without changing the stored conversation.

The worker extracts PDF text page-by-page, DOCX paragraphs and table rows in
document order, and UTF-8 TXT paragraphs. Extracted text and source locations
are stored on their `DocumentVersion`. PDFs with no extractable text are
marked `needs_ocr`; OCR is not provided.

## Document chunking and embeddings

The worker chunks extracted text while preferring paragraph and sentence
boundaries. Chunk sizes are counted using Gemini's `count_tokens` API for
`GEMINI_EMBEDDING_MODEL`; no character-to-token estimate is used. Defaults are
700 target, 100 overlap, 100 minimum and 800 maximum tokens. Chunks preserve
page/paragraph/heading and table-row source metadata for later citations.

Each chunk is embedded with `GEMINI_EMBEDDING_MODEL=gemini-embedding-2` and
explicitly requests 768 dimensions. The dimension is fixed because the
existing PostgreSQL column is `vector(768)`. The prompt follows Google's
Embedding 2 document format (`title: ... | text: ...`); the legacy `task_type`
option is not used. Gemini Embedding 2 aggregates multiple inputs into one
vector, so the worker sends one chunk per embedding request. The configured
embedding batch size bounds work groups while saving vectors incrementally;
it is not a provider-side multi-input batch size.

Vectors are persisted in PostgreSQL with pgvector. Extraction, embedding and
job statuses remain distinct; a version is activated only after every chunk
has a valid vector and the completion transaction succeeds. A failed
embedding retry reuses persisted extraction and completed chunk vectors.
The worker renews its five-minute lease before token-count and embedding
requests when the remaining lease reaches the configured renewal interval.
No vector search or approximate index is enabled in this phase.

Check a job with `GET /api/ingestion-jobs/{id}` as an administrator. Start the
separate worker from `backend`:

```powershell
python -m app.workers.ingest_documents
```

Run backend tests, including the mocked embedding and chunking tests, from
`backend`:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -q
```

## Role-based access control

The supported roles are `employee`, `hr`, and `admin`. Public registration is
disabled; only administrators can create employee and HR accounts. Callers
cannot provide arbitrary roles. Authorization reads
the user's current role from PostgreSQL, so role changes apply to existing
access tokens immediately.

Example protected routes:

| Route | Allowed roles |
| --- | --- |
| `GET /api/rbac/employee` | employee, hr, admin |
| `GET /api/rbac/hr` | hr, admin |
| `GET /api/rbac/admin` | admin |

Unauthenticated requests receive `401`; authenticated users without the
required role receive `403`.

To securely provision the initial administrator, run this from `backend` using
an operator-controlled terminal:

```powershell
python -m app.provision_admin --name "Company Administrator" --email "admin@company.example"
```

The command prompts for and confirms the password without echoing it, creates
the supported roles if missing, and assigns the account the `admin` role. It
can be rerun safely for an existing admin account, but refuses to elevate an
existing non-admin account. It is not exposed as an API endpoint. Provision HR
accounts through a trusted operator process; public registration cannot
assign HR or admin roles.

Alembic migrations are configured in `backend/alembic.ini` and the
`backend/alembic/` directory. Run migration commands from `backend`, for
example `alembic upgrade head`.

The SQLAlchemy `User` and `Role` models live in `backend/app/models/`. To
generate a migration after changing models, run
`alembic revision --autogenerate -m "describe the change"` from `backend`, then
apply it with `alembic upgrade head`.

## Run the frontend

In another terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open the local URL printed by Vite (normally `http://localhost:5173`). Vite
proxies `/api` requests to the local backend on port 8000, so both servers need
to be running.

## Checks

Run backend checks from `backend` with its virtual environment activated:

```powershell
python -m pytest -q -rs
python -m compileall -q app tests
python -m pip check
```

Document retrieval uses pgvector's PostgreSQL cosine-distance operator. SQLite
can validate the SQL authorization conditions, but it cannot execute or verify
that vector operation. The PostgreSQL integration test creates and removes a
uniquely named temporary schema in the configured test database. Run it only
against a dedicated test database with pgvector installed:

```powershell
$env:DOCUMENT_RETRIEVAL_TEST_DATABASE_URL = 'postgresql+psycopg://user:password@localhost/companyos_test'
python -m pytest -q tests/test_document_retrieval_postgres.py tests/test_document_ingestion_postgres.py tests/test_rag_evaluation.py tests/test_smoke_protocol.py
```

Run frontend checks from `frontend`:

```powershell
npm run build
npm run lint
```

## Security

- Never put an API key in frontend code or commit a real `.env` file.
- If an API key is exposed, revoke it in Google AI Studio and replace it in
  your local `backend/.env`.
- The API includes configurable process-local sliding-window limits for login,
  password changes, chat, admin provisioning, and document upload. They are
  keyed by the resolved ASGI client IP (see trusted proxy identity below).
  Counters are not
  shared across workers or instances and reset on restart, so use a shared
  limiter or gateway for multi-instance production. Configure
  `CORS_ALLOWED_ORIGINS` for only the deployed frontend origin.

## Trusted proxy identity

Run Uvicorn with `--no-proxy-headers` so application middleware resolves client
identity exactly once. `TRUSTED_PROXY_IPS` is a JSON list of exact IP literals;
it defaults to an empty list (trust nobody). Invalid addresses, names, wildcards
and network ranges fail configuration validation.

Compose supports one Nginx hop: Nginx uses 172.30.42.2 on the dedicated
172.30.42.0/29 proxy network, and the backend trusts only that address.
Reserve this subnet without overlap with host/VPN networks. Only frontend and
backend join this network; do not attach untrusted containers or publish backend
port 8000. Docker host administrators remain trusted. The backend also retains
its application network for database access; peers there are untrusted proxies.

Nginx overwrites X-Forwarded-For with its socket peer and clears X-Real-IP and
Forwarded. The ASGI resolver accepts exactly one bare IPv4/IPv6 address from an
explicit trusted peer. Missing, duplicate, malformed or multiple-hop headers
fall back to the socket peer. All forwarding headers from other peers are
ignored. Direct backend requests use their network address. Additional load
balancers/CDNs are unsupported until their trust chain is designed explicitly.
Docker Desktop/NAT may hide distinct external addresses; quotas then reflect
the address Nginx actually sees. Client identity does not establish authentication.

For rollback, clear TRUSTED_PROXY_IPS and restart the backend, retaining
--no-proxy-headers. Proxied clients then share the proxy quota. Rate limiting
remains process-local: multiple workers/instances have separate counters,
restarts reset counters, and clients sharing a NAT address share a quota.

## Rate limiting deployment decision (Sprint 4.3)

The supported deployment has exactly one API process in one API container.
Compose passes `--workers 1` explicitly, overriding `WEB_CONCURRENCY`, and
sets `container_name: companyos-ai-api`; Compose refuses to scale services with
an explicit container name. The fixed backend proxy address also prevents
replicas on that network. The ingestion worker is a separate service, not an
API worker. Do not bypass these constraints with custom launchers, Compose
overrides, or additional Compose projects pointing at the same application.
The deployment regression tests detect changes to these invariants.

| Option | Correctness and security | Availability / operations | Latency / tests / scaling |
| --- | --- | --- | --- |
| A: one API process (selected) | Existing per-IP quotas work within one process | No new dependency; API restart resets counters; no API redundancy | In-memory checks; concurrency and deployment tests; cannot scale API replicas |
| B: trusted gateway limits | Can cover multiple API workers if every relevant request crosses one enforcing gateway | Gateway becomes quota authority; reload/state behavior needs verification; direct backend paths need controls | No backend store call; must reproduce endpoint windows, JSON 429 and Retry-After; multiple gateways need shared state |
| C: shared store | Atomic counters can enforce quotas across workers | Adds store provisioning, credentials, bounded timeouts, recovery and explicit failure policy | Network round trip; race/failure tests required; supports API scaling |

No repository deployment requirement calls for multiple API instances today.
Option A retains the existing implementation and avoids changing quota semantics.
Before adding API workers, replicas, high availability or rolling deployments
with overlapping instances, reconsider B or C and validate global quotas first.

Limits apply to POST requests, keyed by endpoint policy and resolved client IP:
login 10/60s, password change 5/300s, chat 20/60s, user provisioning 10/60s,
and document upload 10/60s. Existing RATE_LIMIT_* settings remain configurable.
The algorithm is a sliding timestamp window, not an aligned fixed window.
Attempts consume quota before route authentication/validation, including failed
requests. Denied attempts return the existing JSON HTTP 429 and rounded-up
Retry-After seconds without adding a timestamp. Other routes retain their
existing authentication and authorization, but do not acquire new quotas.

Counters expire by elapsed time and reset on process restart. There is no
external limiter store or store-failure mode. API failure makes the API
unavailable; restart restores service with empty quotas. High-cardinality bucket
eviction can discard active history, and NAT users share an IP quota. These
limits are a bounded-memory abuse control, not durable account lockouts.

Deploy with the documented Compose command after stopping the old API container
during a maintenance window; its explicit name changes in this sprint. Preserve
all database/document volumes. Verify one API container and one Uvicorn worker.
For rollback, restore the previous configuration while retaining `--workers 1`
and `--no-proxy-headers`; do not scale replicas. Rollback/restart resets quotas.
