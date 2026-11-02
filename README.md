# CompanyOS AI

CompanyOS AI is a local AI chat workspace with a React/Vite frontend and a
FastAPI backend powered by Google's Gemini API.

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

The default model is `gemini-3.5-flash-lite`. To select another model that is
available to your Gemini API account, set `GEMINI_MODEL` in `backend/.env`.
The configured model can be checked against the account's available models
before use.

Start the API from the `backend` directory:

```powershell
uvicorn app.main:app --reload
```

The API and interactive docs are available at `http://127.0.0.1:8000` and
`http://127.0.0.1:8000/docs`. The health check is `GET /health`; protected chat
requests use `POST /api/chat` with a JSON body such as `{"message":"Hello"}`.
Check the PostgreSQL connection with `GET /health/database`.

## Authentication API

- `POST /api/auth/register` accepts `name`, `email`, and a password between
  12 and 128 characters. New accounts are assigned the least-privileged
  `employee` role; the role is created if it does not exist. Clients cannot
  submit a role or role ID.
- `POST /api/auth/login` accepts `email` and `password`, returning a bearer
  access token and safe user profile.
- `GET /api/auth/me` returns the authenticated user profile. Send the token in
  the `Authorization: Bearer <token>` header.

Passwords are stored as Argon2 hashes. User responses never include the
password hash. JWT access tokens are signed using `JWT_SECRET_KEY`.

The frontend provides a sign-in screen for existing accounts. It stores the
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

Conversation lists and histories are scoped to their owner. Accessing a
conversation that belongs to another user returns `404`, the same response
used for a conversation that does not exist. Missing, invalid, or expired
tokens return `401`. Conversations and their user/assistant messages are
stored in PostgreSQL.

## Role-based access control

The supported roles are `employee`, `hr`, and `admin`. Public registration
always assigns `employee`; callers cannot provide a role. Authorization reads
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
python -m unittest discover -s tests -v
python -m compileall -q app tests
python -m pip check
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
- This project is intended for local development. Add rate limiting, email
  verification, HTTPS, and deployment-specific CORS/origin settings before
  exposing the API to other users or the public internet.
