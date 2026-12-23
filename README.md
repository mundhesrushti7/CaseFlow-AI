# CaseFlow AI

AI-powered multi-agent insurance claim processing and intelligence system.

This repository currently contains **Level 1 - Project Foundation**: a clean,
scalable full-stack skeleton (FastAPI backend, React + TypeScript + Vite
frontend, PostgreSQL via Docker Compose) with a health-check endpoint. No AI
agents or claim-processing logic are implemented yet.

## Architecture

```
CaseFlow-AI/
├── backend/                 # FastAPI application
│   ├── app/
│   │   ├── main.py          # App factory, CORS, router wiring
│   │   ├── core/            # Configuration (env-driven settings)
│   │   ├── api/             # HTTP layer
│   │   │   ├── router.py    # Aggregates all routes
│   │   │   └── routes/      # Route modules (health.py)
│   │   ├── db/              # Async SQLAlchemy engine + session
│   │   ├── models/          # ORM models            (later levels)
│   │   ├── schemas/         # Pydantic schemas      (later levels)
│   │   ├── services/        # Business logic        (later levels)
│   │   └── agents/          # AI agents / LangGraph (later levels)
│   ├── tests/               # Pytest suite
│   ├── requirements.txt
│   └── pytest.ini
├── frontend/                # React + TypeScript + Vite app
│   └── src/                 # App entry, components, styles
├── docker-compose.yml       # PostgreSQL service
├── .env.example             # Environment template (copy to .env)
└── .gitignore
```

Each backend package is intentionally small and single-purpose so that
document processing, RAG, AI agents and LangGraph orchestration can be added in
later levels without restructuring.

## Prerequisites

- **Python** 3.11+ (developed and tested on 3.14)
- **Node.js** 18+ (developed and tested on 24) with npm
- **Docker** + **Docker Compose** (for PostgreSQL)

## Environment variables

Configuration is environment-driven. Copy the template and adjust as needed:

```bash
cp .env.example .env      # Windows PowerShell: Copy-Item .env.example .env
```

Key variables (see [.env.example](.env.example) for the full list):

| Variable         | Purpose                                              | Default                            |
| ---------------- | ---------------------------------------------------- | ---------------------------------- |
| `POSTGRES_*`     | Database name/user/password/host/port for Compose    | `caseflow` / `5432`                |
| `DATABASE_URL`   | SQLAlchemy async URL used by the backend             | `postgresql+asyncpg://...`         |
| `PROJECT_NAME`   | Service name returned by `/health`                   | `CaseFlow AI`                      |
| `CORS_ORIGINS`   | Comma-separated allowed origins for the frontend     | `http://localhost:5173,...`        |

> Never commit the real `.env` file - it is git-ignored. Only `.env.example` is
> tracked. The frontend uses `frontend/.env.example` (`VITE_API_BASE_URL`).

> **Port conflict tip:** if host port `5432` is already in use, set
> `POSTGRES_PORT` (e.g. `5434`) in `.env` and update `DATABASE_URL` to match.

## Running the project

### 1. PostgreSQL (Docker Compose)

```bash
docker compose up -d
docker compose ps            # wait for "healthy"
```

Stop it with `docker compose down` (add `-v` to also delete the data volume).

### 2. Backend (FastAPI)

```bash
cd backend
python -m venv .venv
.\.venv\Scripts\activate           # Windows
# source .venv/bin/activate        # macOS/Linux
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

- API docs: http://localhost:8000/docs
- Health check: http://localhost:8000/health

### 3. Frontend (React + Vite)

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. The page calls the backend `/health` endpoint and
displays its status.

## Testing

Backend tests (run from `backend/` with the virtual environment active):

```bash
python -m pytest -v
```

Frontend type-check + production build:

```bash
cd frontend
npm run build
```

## What's next (later levels)

Document processing, RAG, AI agents and LangGraph orchestration will be added
under `backend/app/services/` and `backend/app/agents/`. Models and schemas will
live in `backend/app/models/` and `backend/app/schemas/`.
