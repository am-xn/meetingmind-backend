# MeetingMind API

FastAPI backend for MeetingMind. The frontend is deployed separately from the `meetingmind-frontend` repository.

## Run locally

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload --port 8000
```

Set `AI_PROVIDER=anthropic` and `ANTHROPIC_API_KEY` for real transcript analysis. `AI_PROVIDER=demo` returns clearly labeled sample analysis.

## Deploy to Render

Create a managed PostgreSQL database and a Python web service from the `meetingmind-backend` GitHub repository. Check the current Render pricing and database retention terms before creating resources; do not use the local SQLite database for a hosted deployment.

Configure the web service:

- **Root Directory:** `backend` (if deploying from a combined repository), otherwise leave it as `.`.
- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- **Health Check Path:** `/health`

Set these environment variables in Render:

| Variable | Value |
|---|---|
| `ENVIRONMENT` | `production` |
| `SECRET_KEY` | A newly generated random secret of at least 32 characters; do not reuse the example/development key |
| `DATABASE_URL` | The managed PostgreSQL database's internal connection URL |
| `FRONTEND_ORIGIN` | The deployed Vercel origin, for example `https://your-app.vercel.app` |
| `AI_PROVIDER` | `demo` for sample extraction, or `anthropic` for real extraction |
| `ANTHROPIC_API_KEY` | Required only when `AI_PROVIDER=anthropic`; store it only in Render |
| `GOOGLE_CLIENT_ID` | Optional Google OAuth Web client ID; also configure it in Vercel |

The API creates its tables at startup. Its health endpoint is available at `/health`.
