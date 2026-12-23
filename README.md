# CaseFlow AI

AI-powered multi-agent insurance claim processing and intelligence system.

This repository currently contains:

- **Level 1 - Project Foundation**: a clean, scalable full-stack skeleton
  (FastAPI backend, React + TypeScript + Vite frontend, PostgreSQL via Docker
  Compose) with a health-check endpoint.
- **Level 2 - Database & Claim Management**: the insurance domain data model
  (customers, policies, claims and their related records), async CRUD REST APIs,
  Alembic migrations and a synthetic seed script.

No AI agents, OCR, document processing, RAG or LangGraph orchestration are
implemented yet; those belong to later levels.

## Architecture

```
CaseFlow-AI/
├── backend/                 # FastAPI application
│   ├── app/
│   │   ├── main.py          # App factory, CORS, router wiring
│   │   ├── core/            # Configuration + application exceptions
│   │   ├── api/             # HTTP layer
│   │   │   ├── router.py    # Aggregates all routes
│   │   │   ├── deps.py      # Shared dependencies (pagination)
│   │   │   ├── errors.py    # Exception -> JSON handlers
│   │   │   └── routes/      # health, customers, policies, claims, ...
│   │   ├── db/              # Declarative Base + async engine/session
│   │   ├── models/          # SQLAlchemy 2.x ORM models
│   │   ├── schemas/         # Pydantic v2 request/response schemas
│   │   ├── services/        # Business logic / CRUD services
│   │   └── agents/          # AI agents / LangGraph (later levels)
│   ├── alembic/             # Migration environment + versions
│   ├── scripts/             # Utility scripts (seed_data.py)
│   ├── tests/               # Pytest suite (SQLite-backed)
│   ├── alembic.ini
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

## Database (Level 2)

The domain model is built with **SQLAlchemy 2.x** (async, `asyncpg`) using a
common declarative `Base` and reusable mixins (`UUIDPrimaryKeyMixin`,
`TimestampMixin`). All monetary amounts use `Numeric`/`Decimal` (never floats)
and all timestamps are timezone-aware UTC values.

### Data model

| Table              | Purpose                                                  | Key relationships                              |
| ------------------ | -------------------------------------------------------- | ---------------------------------------------- |
| `customers`        | Policyholders                                            | has many `policies`, `claims`                  |
| `policies`         | Insurance policies (`Numeric` coverage/premium)          | belongs to `customers`; has many `claims`      |
| `claims`           | Claims filed against a policy                            | belongs to `customers` + `policies`            |
| `documents`        | File metadata for a claim (uploads arrive in Level 3)    | belongs to `claims`                            |
| `claim_history`    | Audit trail of claim status transitions                  | belongs to `claims`                            |
| `agent_executions` | One run of an AI agent against a claim (used later)      | belongs to `claims`                            |
| `claim_events`     | Structured timeline events (`JSON` payload)              | belongs to `claims`                            |
| `approvals`        | Recorded human review decisions (workflow in Level 8)    | belongs to `claims`                            |
| `claim_snapshots`  | Point-in-time copies of a claim (`JSON`)                 | belongs to `claims`                            |
| `cost_records`     | Token usage / estimated cost per agent run               | belongs to `claims`                            |

Claim statuses: `submitted`, `processing`, `under_review`,
`awaiting_information`, `approved`, `rejected`, `closed`.

**Referential integrity / deletion safety**

- `claims.customer_id` and `claims.policy_id` use `ON DELETE RESTRICT`;
  deleting a customer or policy that still has claims returns **409**.
- Claim child tables (`documents`, `claim_history`, `claim_events`,
  `agent_executions`, `approvals`, `claim_snapshots`, `cost_records`) also use
  `ON DELETE RESTRICT`. Audit and financial records are therefore **never**
  removed by deleting a claim: a physical claim delete is blocked (raises a
  foreign-key integrity error) while any dependent row still exists.
- Claims use **soft deletion** for the normal API `DELETE` flow. The `claims`
  table has `is_deleted` (boolean, indexed) and `deleted_at` (timestamptz)
  columns; `DELETE /api/v1/claims/{id}` sets these instead of removing the row,
  so all dependent history, events, approvals, agent executions, snapshots and
  cost records are preserved for audit.
  - Soft-deleted (archived) claims are hidden from `GET /api/v1/claims` and
    `GET /api/v1/claims/{id}` by default.
  - Pass `?include_deleted=true` to the list endpoint to include archived
    claims.
  - The claim's related-record endpoints (`/history`, `/events`,
    `/approvals`, `/agent-executions`, `/snapshots`, `/cost-records`,
    `/documents`) still return the archived claim's records.
- Status columns are string-backed enums (`native_enum=False`), so the schema is
  portable across PostgreSQL and SQLite.

### Migrations (Alembic)

Alembic is configured for the async engine and reads the database URL from the
application settings (`app.core.config`). Run these from `backend/`:

```bash
python -m alembic upgrade head                 # apply all migrations
python -m alembic current                      # show the applied revision
python -m alembic revision --autogenerate -m "message"   # new migration
python -m alembic downgrade -1                 # roll back one revision
```

The initial revision in `alembic/versions/` creates all Level 2 tables.
`Base.metadata.create_all()` is intentionally not used for schema management.

### Seeding sample data

The seed script inserts fictional customers, policies, claims, claim history
and claim events. It is **idempotent** (natural keys are checked first), so it
is safe to run more than once:

```bash
cd backend
python scripts/seed_data.py
```

Sample set: 5 customers, 6 policies, 12 claims (spread across all statuses)
with related history and events.

## API endpoints (prefix `/api/v1`)

All list endpoints support `?limit=` (1-100, default 20) and `?offset=`
(default 0) and return a page: `{ items, total, limit, offset }`. The claims
list additionally supports `?include_deleted=true` to include archived
(soft-deleted) claims.

| Method   | Path                                   | Description                          |
| -------- | -------------------------------------- | ------------------------------------ |
| `GET`    | `/health`                              | Service + DB health check (LV1)      |
| `POST`   | `/api/v1/customers`                    | Create a customer                    |
| `GET`    | `/api/v1/customers`                    | List customers (paginated)           |
| `GET`    | `/api/v1/customers/{id}`               | Get a customer                       |
| `PUT`    | `/api/v1/customers/{id}`               | Update a customer                    |
| `DELETE` | `/api/v1/customers/{id}`               | Delete a customer (409 if referenced)|
| `POST`   | `/api/v1/policies`                     | Create a policy                      |
| `GET`    | `/api/v1/policies`                     | List policies (paginated)            |
| `GET`    | `/api/v1/policies/{id}`                | Get a policy                         |
| `PUT`    | `/api/v1/policies/{id}`                | Update a policy                      |
| `DELETE` | `/api/v1/policies/{id}`                | Delete a policy (409 if claims exist)|
| `POST`   | `/api/v1/claims`                       | Create a claim                       |
| `GET`    | `/api/v1/claims`                       | List claims (paginated)              |
| `GET`    | `/api/v1/claims/{id}`                  | Get a claim                          |
| `PUT`    | `/api/v1/claims/{id}`                  | Update a claim                       |
| `DELETE` | `/api/v1/claims/{id}`                  | Soft-delete a claim (archives; children kept)|
| `GET`    | `/api/v1/claims/{id}/documents`        | List the claim's documents           |
| `GET`    | `/api/v1/claims/{id}/history`          | List the claim's status history      |
| `GET`    | `/api/v1/claims/{id}/agent-executions` | List the claim's agent executions    |
| `GET`    | `/api/v1/claims/{id}/events`           | List the claim's events              |
| `GET`    | `/api/v1/claims/{id}/approvals`        | List the claim's approvals           |
| `GET`    | `/api/v1/claims/{id}/snapshots`        | List the claim's snapshots           |
| `GET`    | `/api/v1/claims/{id}/cost-records`     | List the claim's agent cost records  |

Errors use a consistent shape: `{"detail": "..."}` (404 not found, 409 conflict,
400 invalid reference, 422 validation).

## Testing

Backend tests run against a throwaway **SQLite** database, so the development
PostgreSQL database is never modified:

```bash
cd backend
python -m pytest -v
```

The suite covers model creation and constraints, Customer/Policy/Claim CRUD,
relationship validation, pagination, invalid/missing IDs, API response shapes,
soft-deletion/archival of claims, and audit-record preservation (dependent
records cannot be removed by deleting a claim).

Frontend type-check + production build:

```bash
cd frontend
npm run build
```

## What's next (later levels)

Document uploads + OCR (Level 3), then RAG, AI agents and LangGraph
orchestration under `backend/app/services/` and `backend/app/agents/`.

