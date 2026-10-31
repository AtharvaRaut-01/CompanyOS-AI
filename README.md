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

The default model is `gemini-3.5-flash-lite`. To select another model that is
available to your Gemini API account, set `GEMINI_MODEL` in `backend/.env`.
The configured model can be checked against the account's available models
before use.

Start the API from the `backend` directory:

```powershell
uvicorn app.main:app --reload
```

The API and interactive docs are available at `http://127.0.0.1:8000` and
`http://127.0.0.1:8000/docs`. The health check is `GET /health`; chat requests
use `POST /api/chat` with a JSON body such as `{"message":"Hello"}`.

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
- This project is intended for local development. Add authentication,
  authorization, rate limiting, and deployment-specific CORS/origin settings
  before exposing the API to other users or the public internet.
