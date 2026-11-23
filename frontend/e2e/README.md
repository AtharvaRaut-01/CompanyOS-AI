# CompanyOS browser tests

Run the browser suite against a dedicated local PostgreSQL cluster, separate
from the development cluster. The local E2E cluster uses `127.0.0.1:5433` and
has only the `postgres` and `companyos_test` databases before a run. Store the
two URLs in an ignored `backend/.env.e2e` file:

```dotenv
DOCUMENT_RETRIEVAL_TEST_DATABASE_URL=postgresql+psycopg://<test-role>:<password>@127.0.0.1:5433/companyos_test
COMPANYOS_E2E_ADMIN_DATABASE_URL=postgresql+psycopg://<test-role>:<password>@127.0.0.1:5433/postgres
```

From `frontend/`, load that local file into the current PowerShell process and
run the suite:

```powershell
Get-Content ..\backend\.env.e2e | ForEach-Object {
  $separator = $_.IndexOf('=')
  if ($separator -gt 0) {
    [Environment]::SetEnvironmentVariable($_.Substring(0, $separator), $_.Substring($separator + 1), 'Process')
  }
}
npm run test:e2e
```

The URL must target a local PostgreSQL maintenance database named `postgres`;
the role needs `CREATEDB`. The runner deliberately does not fall back to
`DATABASE_URL`. It creates one randomly named `companyos_e2e_*` database,
applies Alembic migrations, seeds synthetic records, then drops only that
generated database after a successful create. Before creation it requires the
maintenance cluster to contain `companyos_test` and only the maintenance,
test, and generated E2E databases; it refuses unexpected application databases
and name collisions. The application database configured in `backend/.env` is
never opened by the runner. The test URL anchors the maintenance URL to the
dedicated local test cluster.

The backend and browser run with synthetic users and document content. Gemini
generation and retrieval embeddings are deterministic mocks. The E2E harness
runs the real ingestion worker against uploaded synthetic documents with a
deterministic embedding provider, so the suite makes no external model calls.
A local Google Chrome installation is required (`channel: chrome` in Playwright
config).

The API uses an available ephemeral local port; the Vite test server uses
`127.0.0.1:5173` and refuses to reuse an existing server. A failed run still
attempts to stop the API, remove per-run temporary document storage, and remove
its disposable database.
