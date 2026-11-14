# CompanyOS browser tests

Run the browser suite with:

```powershell
$env:COMPANYOS_E2E_ADMIN_DATABASE_URL = "postgresql+psycopg://<local-role>:<password>@127.0.0.1:5432/postgres"
npm run test:e2e
```

The URL must target a local PostgreSQL maintenance database named `postgres`;
the role needs `CREATEDB`. The runner deliberately does not fall back to
`DATABASE_URL`. It creates one randomly named `companyos_e2e_*` database,
applies Alembic migrations, seeds synthetic records, then drops only that
generated database. The application database configured in `backend/.env` is
never opened by the runner.

The backend and browser run with synthetic users and document content. Gemini
generation and query embeddings are replaced in the E2E server process, so the
suite makes no external model calls. A local Google Chrome installation is
required (`channel: chrome` in Playwright config).

The API uses an available ephemeral local port; the Vite test server uses
`127.0.0.1:5173` and refuses to reuse an existing server. A failed run still
attempts to stop the API and remove its disposable database.
