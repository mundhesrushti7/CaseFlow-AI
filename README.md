# CaseFlow AI

AI-powered multi-agent insurance claim processing and intelligence system.

This repository currently contains:

- **Level 1 - Project Foundation**: a clean, scalable full-stack skeleton
  (FastAPI backend, React + TypeScript + Vite frontend, PostgreSQL via Docker
  Compose) with a health-check endpoint.
- **Level 2 - Database & Claim Management**: the insurance domain data model
  (customers, policies, claims and their related records), async CRUD REST APIs,
  Alembic migrations and a synthetic seed script.
- **Level 3 - Document Processing & Text Extraction**: secure document upload,
  PDF text extraction (PyMuPDF), image OCR (Tesseract), a PDF OCR fallback for
  scanned files, rule-based document classification and structured field
  extraction, persisted on the `documents` table with a minimal upload/view UI.

No AI agents, LLM-based extraction, RAG or LangGraph orchestration are
implemented yet; those belong to later levels. Level 3 classification and field
extraction are deliberately **rule/keyword based, not LLM based**.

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
│   │   │   └── documents/   # Level 3: validation, storage, pdf, ocr,
│   │   │                    #          classification, field extraction,
│   │   │                    #          processing orchestration
│   │   └── agents/          # AI agents / LangGraph (later levels)
│   ├── alembic/             # Migration environment + versions
│   ├── scripts/             # Utility scripts (seed_data.py)
│   ├── tests/               # Pytest suite (SQLite-backed)
│   ├── uploads/             # Local uploaded documents (git-ignored, runtime)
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
| `UPLOAD_DIR`     | Local directory for uploaded documents (git-ignored) | `uploads`                          |
| `MAX_UPLOAD_SIZE_MB` | Maximum accepted upload size in MB               | `10`                               |
| `ALLOWED_UPLOAD_EXTENSIONS` | Allowed file extensions (comma-separated)  | `.pdf,.png,.jpg,.jpeg`             |
| `TESSERACT_CMD`  | Absolute path to the Tesseract executable (blank = PATH) | _(empty)_                      |
| `OCR_LANGUAGE`   | Tesseract language(s)                                | `eng`                              |
| `OCR_TIMEOUT_SECONDS` | Timeout per OCR call (resource guard)           | `120`                              |
| `PDF_MAX_PAGES`  | Max PDF pages processed per document                 | `50`                               |
| `PDF_MIN_TEXT_CHARS` | Below this, a PDF is treated as scanned (OCR)    | `40`                               |
| `PDF_RENDER_DPI` | DPI used to rasterise PDF pages for OCR              | `200`                              |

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
displays its status. It also provides a minimal Level 3 document area: pick a
claim, upload a PDF/image (real `multipart/form-data` to
`/api/v1/claims/{id}/documents/upload`), list the claim's documents, and view a
document's classification, structured fields and extracted text (all from the
live API - no hardcoded sample data). The full UI/UX redesign is planned for
Level 11.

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
| `documents`        | Uploaded files + extraction/classification results         | belongs to `claims`                            |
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

**Document columns (Level 3)**

The `documents` table stores file metadata (`file_name` - sanitised original
name, `file_path` - relative storage path, `file_type`, `file_size`,
`document_type`, `processing_status`, `uploaded_at`) plus pipeline output:
`extracted_text` (Text), `extracted_pages` (JSON page-wise text),
`extracted_fields` (JSON structured fields), `classification_confidence`
(Float), `classification_details` (JSON keywords + explanation), `ocr_used`
(Boolean), `processing_error` (Text) and `processed_at`. Structured data uses
JSON columns; the original filename is kept separate from the generated storage
path. The Level 3 columns are added by migration `912f292cfd87`; all Level 2
migrations and data remain intact.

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

## Document processing (Level 3)

Level 3 adds secure document handling to a claim. Uploaded files are treated as
**untrusted input**: they are validated, stored under a generated name and never
executed.

### Processing pipeline

```
Upload -> Validate -> Store -> Extract text -> OCR if needed -> Classify
       -> Extract fields -> Save results
```

Each step is a separate module under
`backend/app/services/documents/`, orchestrated by `document_service.py`
(DB + pipeline) and `processor.py` (in-memory extraction). Route handlers stay
thin.

| Module              | Responsibility                                             |
| ------------------- | ---------------------------------------------------------- |
| `validation.py`     | Extension + magic-byte checks, size limit, filename sanitising |
| `storage.py`        | Safe on-disk storage, path-traversal prevention, cleanup   |
| `pdf_extractor.py`  | Per-page PDF text extraction (PyMuPDF)                     |
| `image_ocr.py`      | Pillow preprocessing + Tesseract OCR for images            |
| `pdf_ocr.py`        | PDF OCR fallback for scanned pages                         |
| `classification.py` | Rule/keyword-based document type + confidence              |
| `field_extraction.py` | Regex-based structured field extraction                  |
| `processor.py`      | Extraction orchestration + status/error handling           |
| `document_service.py` | DB persistence, ownership checks, reprocessing           |

### Supported formats

| Format     | Handling                                             |
| ---------- | ---------------------------------------------------- |
| `.pdf`     | Native text extraction; OCR fallback when scanned    |
| `.png`     | OCR (Tesseract)                                      |
| `.jpg`/`.jpeg` | OCR (Tesseract)                                  |

The extension **and** the leading magic bytes are validated, so the client's
declared MIME type is never trusted. Unsupported/corrupt files are rejected with
**415**; oversized files with **413**; empty files with **400**.

### Upload configuration

- `UPLOAD_DIR` (default `uploads`) - root for stored files. Files are written to
  `<UPLOAD_DIR>/claims/<claim_id>/<uuid>.<ext>`; the client filename is only
  kept as display metadata (`file_name`), never used as a path.
- `MAX_UPLOAD_SIZE_MB` (default `10`) - enforced while reading the upload, so an
  oversized body is rejected without being fully buffered.
- `ALLOWED_UPLOAD_EXTENSIONS` (default `.pdf,.png,.jpg,.jpeg`).
- Unique generated filenames mean existing files are never overwritten; partial
  writes (`*.part`) are cleaned up on failure, and failed processing deletes the
  stored file so no orphan is left behind.

Uploaded files are **git-ignored** (`uploads/` in `.gitignore`).

### Installing Tesseract (Windows)

Image OCR and the PDF OCR fallback require the Tesseract executable:

1. Download the installer from the
   [UB-Mannheim build](https://github.com/UB-Mannheim/tesseract/wiki)
   (e.g. `tesseract-ocr-w64-setup-*.exe`).
2. Install it (default path: `C:\Program Files\Tesseract-OCR`).
3. Either add that folder to `PATH`, or set it explicitly in `.env`:

   ```env
   TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe
   ```

4. Verify: `tesseract --version`.

If Tesseract is unavailable, OCR requests fail **explicitly** (the document is
marked `failed` with an error message) - the pipeline never reports a silent
success. On Linux/macOS install `tesseract-ocr` via your package manager.

### PDF text extraction

`pdf_extractor.py` opens the PDF with PyMuPDF and calls `get_text("text")` for
each page, preserving page boundaries. It handles corrupted files, invalid
documents and password-protected PDFs gracefully by raising a
`TextExtractionError`. Per-page output is stored as
`[{"page": 1, "text": "..."}, ...]`. OCR is **not** run on PDFs that already
contain readable text.

### OCR fallback

A PDF is treated as *scanned* when its total extractable text is below
`PDF_MIN_TEXT_CHARS`. In that case pages are rasterised to images at
`PDF_RENDER_DPI` and passed to Tesseract; results are merged back preserving page
numbers. `PDF_MAX_PAGES` and `OCR_TIMEOUT_SECONDS` bound resource usage, and all
temporary images are deleted after processing. The `ocr_used` flag records
whether OCR contributed to the result.

### Classification approach

`classification.py` uses transparent keyword/rule scoring (no LLM). Supported
types: `insurance_policy`, `claim_form`, `hospital_bill`, `medical_report`,
`identity_document`, `discharge_summary`, and `other` (unknown). Each keyword
has a weight; the highest-scoring type wins. The result includes the document
type, a confidence score (blended keyword strength + dominance), the matched
keywords and a human-readable explanation. Documents below the minimum score
are reported as `other` with confidence `0.0`.

### Structured field extraction

`field_extraction.py` applies understandable regular expressions to the
extracted text to locate: customer name, policy number, claim number, document
date, hospital name, bill number, total amount, patient name and doctor name.
Missing fields are returned as `null` - values are never invented, and arbitrary
numbers are not mis-read as policy/claim numbers (label-anchored patterns are
required). Each found field records the page it came from. The API response
splits results into `found_fields` and `missing_fields` so unavailable values are
unambiguous. This level makes **no** coverage/approval decisions.

### Processing statuses

`documents.processing_status` is one of `uploaded`, `processing`, `completed`,
`failed`. A document is only marked `completed` when extraction, classification
and field extraction all succeed; otherwise it is `failed` and the
`processing_error` column retains a safe, human-readable message (raw file
contents are never logged).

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

Document endpoints (Level 3):

| Method   | Path                                        | Description                                |
| -------- | ------------------------------------------- | ------------------------------------------ |
| `POST`   | `/api/v1/claims/{claim_id}/documents/upload`| Upload a PDF/image against a claim (201)   |
| `GET`    | `/api/v1/claims/{claim_id}/documents`       | List the claim's documents (paginated)     |
| `GET`    | `/api/v1/documents/{document_id}`           | Get a document's metadata                  |
| `GET`    | `/api/v1/documents/{document_id}/text`      | Extracted text, page by page               |
| `GET`    | `/api/v1/documents/{document_id}/extraction`| Classification + structured fields         |
| `POST`   | `/api/v1/documents/{document_id}/process`   | (Re)run the processing pipeline            |
| `GET`    | `/api/v1/documents/{document_id}/download`  | Download the stored file                   |

Responses never expose the server filesystem path; `download` streams the file
with the sanitised original filename. Reprocessing a document that is currently
`processing` returns **409** to avoid inconsistent results.

Errors use a consistent shape: `{"detail": "..."}` (400 invalid reference/empty
file, 404 not found, 409 conflict, 413 too large, 415 unsupported media type,
422 validation).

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

Level 3 document tests live in `backend/tests/test_documents.py` and use
**synthetic** documents generated at runtime (they never touch real files or the
development database). They cover uploads (valid PDF/image, unsupported types,
oversized, empty, missing/archived claim), corrupted PDFs, PDF text extraction,
classification and field extraction (including missing fields), unsafe
filename/path handling, DB persistence and retrieval, and processing
success/failure. Image-OCR and scanned-PDF-OCR integration tests run only when
the Tesseract executable is available and are **skipped** otherwise (they never
report a silent success):

```bash
cd backend
python -m pytest tests/test_documents.py -v      # Level 3 only
python -m pytest -v                              # full regression (Level 1+2+3)
```

Frontend type-check + production build:

```bash
cd frontend
npm run build
```

## What's next (later levels)

LLM-based extraction and classification (Level 4), then RAG, AI agents and
LangGraph orchestration under `backend/app/services/` and `backend/app/agents/`.
The Level 3 document pipeline (`documents/` services) is the seam those levels
extend.

