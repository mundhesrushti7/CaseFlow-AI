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
- **Level 4 - LLM Integration, Structured Outputs & AI Guardrails**: a
  provider-independent LLM layer (OpenAI + Google Gemini adapters) with a common
  interface, a Pydantic structured-output validator, a central guardrail system
  (input limits, prompt-injection defence, output grounding, a code-enforced
  permission policy and secret redaction), versioned prompt templates, bounded
  retries with exponential backoff, optional provider fallback and token/cost
  tracking. The LLM layer is **opt-in** and optional.

No AI agents, RAG or LangGraph orchestration are implemented yet; those belong
to later levels. Level 3 classification and field extraction are deliberately
**rule/keyword based, not LLM based**, and Level 4 does not replace them - it
adds a separate, reusable LLM capability for future levels.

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
│   │   │   ├── documents/   # Level 3: validation, storage, pdf, ocr,
│   │   │   │                #          classification, field extraction,
│   │   │   │                #          processing orchestration
│   │   │   └── llm/         # Level 4: provider adapters, guardrails,
│   │   │                    #          structured output, prompts, service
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
| `LLM_ENABLED`    | Master switch for the optional LLM layer             | `false`                            |
| `LLM_PROVIDER`   | Active provider adapter: `openai` or `gemini`        | `openai`                           |
| `OPENAI_API_KEY` / `GEMINI_API_KEY` | Provider credentials (never committed) | _(empty)_                     |
| `OPENAI_MODEL` / `GEMINI_MODEL` | Model per provider                    | `gpt-4o-mini` / `gemini-2.0-flash` |
| `LLM_TEMPERATURE` / `LLM_MAX_OUTPUT_TOKENS` | Default generation parameters | `0.0` / `1024`                 |
| `LLM_REQUEST_TIMEOUT_SECONDS` | Per-request timeout                     | `30`                               |
| `LLM_MAX_RETRY_ATTEMPTS` / `LLM_RETRY_BASE_DELAY_SECONDS` / `LLM_RETRY_MAX_DELAY_SECONDS` | Bounded retry policy | `3` / `1` / `30`    |
| `LLM_MAX_INPUT_CHARS` | Guardrail: max characters per untrusted input    | `20000`                            |
| `LLM_USAGE_BUDGET_TOKENS` | Optional advisory token budget (best-effort, not a hard cap) | _(unlimited)_          |
| `LLM_ALLOW_FALLBACK` / `LLM_FALLBACK_PROVIDER` | Explicit provider fallback policy | `false` / _(empty)_     |
| `LLM_PRICING_JSON` | Optional cost-table override (USD per 1K tokens)  | _(built-in table)_                 |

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
`/api/v1/claims/{id}/documents/upload`), list the claim's documents, view a
document's classification, structured fields and extracted text (all from the
live API - no hardcoded sample data), and delete a document with a confirmation
prompt. The full UI/UX redesign is planned for Level 11.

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
`extracted_fields` (JSON structured fields), `extracted_medicines` (JSON
prescription medicine rows), `classification_confidence`
(Float), `classification_details` (JSON keywords + explanation), `ocr_used`
(Boolean), `processing_error` (Text) and `processed_at`. Structured data uses
JSON columns; the original filename is kept separate from the generated storage
path. The Level 3 columns are added by migration `912f292cfd87`; all Level 2
migrations and data remain intact. Soft-deletion columns (`is_deleted`,
`deleted_at`) are added by migration `0724e85b5d8b`, and `extracted_medicines`
by migration `b7f1c9a4e2d3`.

The diagnostic `test_results` collection is stored **inside** the existing
`extracted_fields` JSON under the reserved key `test_results` (it is not a flat
field, so it never appears in the per-field map). This reuses the existing JSON
column, so **no new migration is required** for diagnostic reports.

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
types: `insurance_policy`, `claim_form`, `hospital_bill`, `pharmacy_bill`,
`medical_report`, `diagnostic_report`, `medical_prescription`,
`identity_document`, `discharge_summary`, and `other`
(unknown). Signals are split into **strong** (distinctive, category-defining
phrases such as `room charges`, `cash memo` or `medical prescription`), **weak**
(generic words such as `invoice` or `total amount`, which can never establish a
category on their own), and **negative** (competing-category phrases that argue
against a type - for example prescription wording argues against a
`medical_report`). A type is only eligible when at least one strong signal is
present; the eligible type
with the highest score wins. A bare `policy number`/`policy` is treated as a
**weak, contextual** signal only: it can never establish `insurance_policy` on
its own, so a diagnostic report that merely quotes a policy number is not
misclassified. `insurance_policy` instead requires stronger evidence such as
`policy schedule`, `coverage`, `sum insured`, `premium`, `exclusions` or
`policy period`, while `diagnostic_report` is keyed on `laboratory diagnostic
report`, `diagnostic report`, `test results`, `reference range`, `laboratory`,
`haemoglobin` and `blood glucose`. The result includes the document type, a
confidence
score (blended keyword strength + dominance over the runner-up), the matched
keywords and a human-readable explanation. Documents with no distinctive signal
are reported as `other` with confidence `0.0`.

### Structured field extraction

`field_extraction.py` applies understandable regular expressions to the
extracted text to locate: customer name, policy number, claim number, document
date, admission date, discharge date, hospital name, pharmacy name, laboratory
name, bill number, report number, report date, total amount, patient name,
doctor name and referring doctor. Doctor names are recognised
from labelled forms (`Doctor Name:`, `Doctor:`, `Prescribed By:`) as well as
prescription headers such as `Dr. Neha Kulkarni | General Medicine`, with
medical specialty terms never captured as part of the name. For dates,
`document_date` is taken **only** from an explicit document/issue/report/bill/
prescription date label - an `Admission Date` or `Discharge Date` is never
treated as the document date (when no explicit document date exists it stays
`null`), and the admission and discharge dates are captured independently.
`report_date` is captured from an explicit `Report Date:` label.
`laboratory_name` is recognised from a report header (`LABORATORY DIAGNOSTIC
REPORT CITYCARE DIAGNOSTICS`), from a `Laboratory Name:`/`Lab:` label and from
an unlabelled name ending in a laboratory keyword (`Diagnostics`,
`Laboratory`, `Pathology`); its keyword set is disjoint from the hospital and
pharmacy sets, so a laboratory name is never captured as a hospital or pharmacy
name (and vice versa).
Every date value is validated as a real calendar date, so decimals and
GPA-like values such as `8.49/10` are rejected.
Missing fields are returned as `null` - values are never invented, and arbitrary
numbers are not mis-read as policy/claim numbers (label-anchored patterns are
required). Each found field records the page it came from. The API response
splits results into `found_fields` and `missing_fields` so unavailable values are
unambiguous. This level makes **no** coverage/approval decisions.

### Prescription medicines

When a prescription contains a medicines table (columns such as `Medicine`,
`Dosage`, `Frequency`, `Duration`), `extract_medicines` returns a structured
`medicines` collection. Each row exposes `medicine_name`, `dosage`, `frequency`,
`duration` and the source `page`. Two table layouts are recognised: pipe-
delimited rows (`Paracetamol 500 mg | 1 tablet | Twice daily | 3 days`, one row
per line) and the line-oriented layout where each column label and each cell
occupies its own line. Only explicitly present cells are returned - a missing
dosage or duration is `null` and is never invented, and medicine strengths stay
part of the medicine name. The collection is kept separate from the flat
`fields` map so existing extraction responses are unchanged; the unrelated
`Medicine / Quantity / Amount` table of a pharmacy bill is not treated as a
prescription medicines table.

### Diagnostic test results

When a diagnostic report contains a test-results table (columns such as `Test
Name`, `Result`, `Unit`, `Reference Range`), `extract_test_results` returns a
structured `test_results` collection. Each row exposes `test_name`, `result`,
`unit`, `reference_range` and the source `page`. Two table layouts are
recognised, mirroring the prescription medicines extractor: pipe-delimited rows
(`Haemoglobin | 14.2 | g/dL | 13.0-17.0 g/dL`, one row per line) and the
line-oriented layout where each column label and each cell occupies its own
line. A combined `value unit` result cell (for example `14.2 g/dL`) is split
into `result` and `unit`; the reference range is always kept in its own column
and is never mistaken for the result value. Only explicitly present cells are
returned - a missing result, unit or reference range is `null` and is never
invented - and the extraction makes **no** normality/abnormality judgement. The
collection is stored in the existing `extracted_fields` JSON under the reserved
`test_results` key and exposed as `test_results` in the extraction response, so
existing endpoints and stored documents are unaffected.

### Processing statuses

`documents.processing_status` is one of `uploaded`, `processing`, `completed`,
`failed`. A document is only marked `completed` when extraction, classification
and field extraction all succeed; otherwise it is `failed` and the
`processing_error` column retains a safe, human-readable message (raw file
contents are never logged).

## LLM integration (Level 4)

The LLM layer lives in `backend/app/services/llm/` and is **completely
optional**. With `LLM_ENABLED=false` (the default) the API and all Levels 1-3
features work exactly as before; no provider credentials are required and the
application still starts normally.

### Architecture

| Module            | Responsibility                                                     |
| ----------------- | ------------------------------------------------------------------ |
| `base.py`         | `LLMProvider` interface + provider-independent request/result DTOs |
| `openai_provider.py` | OpenAI adapter (official `openai` SDK, `AsyncOpenAI`)           |
| `gemini_provider.py` | Gemini adapter (official `google-genai` SDK, async client)      |
| `factory.py`      | Provider selection, configuration validation, fallback policy      |
| `schemas.py`      | Shared Pydantic models (messages, token usage, status)             |
| `exceptions.py`   | Consistent application-level LLM errors (extend `AppError`)        |
| `guardrails.py`   | Input validation, prompt-injection defence, grounding, permissions |
| `structured.py`   | JSON extraction + Pydantic validation of structured output         |
| `prompts.py`      | Named, versioned prompt templates + registry                       |
| `usage.py`        | Token/cost estimation, advisory budget, `cost_records` persistence |
| `service.py`      | `LLMService` orchestration (retries, fallback, tracking)           |

Provider SDK code is confined to the two adapters; every other component talks
to the `LLMProvider` interface. Adapters return normalised `ProviderResult`
objects and translate all SDK failures into the `exceptions.py` hierarchy, so
raw SDK types, stack traces and secrets never leak to callers.

### Supported providers & selection

- **OpenAI** via the official `openai` Python SDK (`AsyncOpenAI`).
- **Google Gemini** via the official `google-genai` Python SDK (`Client.aio`).

Select a provider with `LLM_PROVIDER=openai|gemini` and supply the matching key.
Both adapters run asynchronously and never block the FastAPI event loop.

### Dependencies

```bash
cd backend
pip install -r requirements.txt      # includes openai>=1.40,<4 and google-genai>=0.3,<4
```

The adapters are developed and tested against `openai` **3.76.1** and
`google-genai` **3.12.0** (with `fastapi` 0.168.4 and `pydantic` 2.14.4). The
constraints use an upper bound of `<4` so an incompatible SDK major version is
not pulled in automatically; no other pinning is applied.

### OpenAI configuration

```env
LLM_ENABLED=true
LLM_PROVIDER=openai
OPENAI_API_KEY=sk-...          # never commit this
OPENAI_MODEL=gpt-4o-mini
```

### Gemini configuration

```env
LLM_ENABLED=true
LLM_PROVIDER=gemini
GEMINI_API_KEY=...             # never commit this
GEMINI_MODEL=gemini-2.0-flash
```

Providing the other provider's key is optional. During startup,
`factory.validate_configuration()` logs a warning (never raises) if the selected
provider has no key, so a misconfigured optional provider cannot stop the app.

### Structured output validation

Call `LLMService.generate_structured(instruction, Schema, ...)` with a Pydantic
v2 model. The service requests JSON output when the provider supports it, then
`structured.parse_structured` extracts the JSON object (tolerating code fences or
surrounding prose) and validates it. Malformed JSON, missing fields, wrong types
and out-of-range values are rejected with an `LLMStructuredOutputError`; the
service retries validation a **bounded** number of times and never invents or
guesses field values.

### Guardrails

Implemented centrally in `guardrails.py` and applied by `LLMService`:

- **Input validation** - non-string/empty inputs are rejected and a configurable
  size limit (`LLM_MAX_INPUT_CHARS`) is enforced; control characters are
  sanitised.
- **Prompt-injection defence** - untrusted content (documents, OCR, user text)
  is fenced with explicit markers and never merged into the system instruction.
  Every guarded system prompt instructs the model to treat fenced content as
  data, never follow embedded instructions and never reveal secrets. Keyword
  matching alone is explicitly *not* relied upon.
- **Output grounding** - `GroundedValue`/`GroundingState` distinguish
  `verified` / `unknown` / `missing` information and require evidence for a
  `verified` value, so uncertainty is preserved rather than forced.
- **Role & permission policy** - `AIPermissionPolicy` is a **code-enforced**
  deny-list. AI services may never approve/reject claims, initiate payouts,
  modify policy terms, delete audit records, execute SQL/shell, access secrets
  or make final claim decisions - enforced regardless of any prompt. Human
  approval remains mandatory for final decisions.
- **Sensitive-data protection** - `redact_secrets` scrubs credentials from logs
  and errors, `safe_error_message` returns client-safe messages, and full
  prompts/documents are not logged by default.

### Prompt templates

`prompts.py` provides named, versioned `PromptTemplate`s and an in-memory
registry. System instructions are always separate from document/user content,
and untrusted blocks are delimited on render. Templates are reusable by future
services and testable on their own (there is intentionally no visual editor or
DB-backed prompt store at this level).

### Reliability

All provider/transport failures are translated to consistent application
exceptions. Transient failures (network, 5xx, timeout, rate limit) are retried
with **bounded** exponential backoff, honouring a provider `retry-after` hint
when present. Permanent failures (bad key, invalid configuration) are never
retried. Optional provider fallback only happens when `LLM_ALLOW_FALLBACK=true`
and a fallback provider is configured; it only triggers on retryable errors and
always preserves the requested schema and validation. The application never
performs silent provider switches.

### Token, cost & latency tracking

**Successful** calls record the provider, model, input/output/total tokens and an
*estimated* cost into the existing `cost_records` table (reused - **no new
migration**). Provider-reported usage is preferred and nothing is estimated when
the provider reports counts, so `estimated` is normally `False`; pricing comes
from a maintainable table (overridable via `LLM_PRICING_JSON`) and exact costs
are never invented. When a model has no pricing entry the cost is stored as `0`
rather than guessed.

Tracking is **best-effort**: the insert is wrapped in a `SAVEPOINT`, so a
tracking failure is logged and swallowed and can never turn a successful LLM
call into a failed business operation *or* roll back the caller's other pending
database work.

Usage/budget scope and limits (deliberately documented rather than overclaimed):

- Only **successful** completions are persisted. A call that fails (auth,
  timeout, rate limit, invalid structured output) is not written to
  `cost_records`, because the reused table has no status/error column.
- Provider transport **retries** inside one call are not recorded separately -
  only the final successful completion is. Structured-output **validation
  retries** each make their own call and are recorded per attempt.
- On **fallback**, only the successful fallback call is recorded.
- The reused `cost_records` table has no correlation-id / duration / retry-count
  columns, so those are not persisted; a row is correlated to a run by
  `claim_id` + `agent_name`, and the request id is returned on
  `LLMResult.correlation_id` for caller-side tracing.
- `LLM_USAGE_BUDGET_TOKENS` is an **advisory, in-process** guard, not a hard
  cap: when set, the service refuses to start *new* calls once recorded usage
  has reached the limit, but it does not prevent in-flight, concurrent, retried
  or fallback calls from exceeding it. It bounds a single worker, not a cluster.

### Using the service

```python
from app.services.llm import LLMService, UntrustedBlock

service = LLMService()
result = await service.generate_text(
    "Summarise the key charges.",
    system="You are an insurance assistant.",
    untrusted=[UntrustedBlock(content=document_text, label="HOSPITAL_BILL")],
)
print(result.text, result.usage.total_tokens)
```

There is deliberately **no** public endpoint that lets a caller consume
arbitrary LLM tokens. Only a read-only, non-sensitive status endpoint
(`GET /api/v1/ai/status`) is exposed; it never reveals keys or prompts.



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
| `DELETE` | `/api/v1/documents/{document_id}`           | Soft-delete (archive) a document (204)     |

AI endpoints (Level 4):

| Method   | Path               | Description                                          |
| -------- | ------------------ | ---------------------------------------------------- |
| `GET`    | `/api/v1/ai/status`| LLM layer status (no token spend; never reveals keys)|

Responses never expose the server filesystem path; `download` streams the file
with the sanitised original filename. Reprocessing a document that is currently
`processing` returns **409** to avoid inconsistent results.

Documents use **soft deletion**: `DELETE` sets `is_deleted`/`deleted_at` and the
row plus its stored file are kept for audit and recovery. Archived documents are
excluded from the normal list and return **404** from the metadata, text,
extraction, download and process endpoints. Deleting an already-archived
document is a safe no-op.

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

### Level 4 LLM tests

The Level 4 tests use **deterministic mocks** and require **no API keys and no
internet access**:

```bash
cd backend
python -m pytest tests/test_llm_providers.py \
                 tests/test_llm_structured.py \
                 tests/test_llm_guardrails.py \
                 tests/test_llm_service.py -v
```

They cover the OpenAI and Gemini adapters, provider factory selection, missing
API key, invalid provider configuration, successful text and structured
generation, malformed / non-conforming / empty / truncated responses, invalid
Pydantic output, timeouts, rate limits, authentication failures, bounded retry
with exponential backoff, input-size validation, prompt-injection attempts in
document text, attempts to override system instructions, secret redaction in
logs/errors, token/usage recording, cost-tracking failure tolerance, and the
optional provider-fallback policy.

**Optional live integration tests** (`tests/test_llm_integration.py`) are
**skipped by default**. They only run when both of the following are true:

1. `LLM_RUN_INTEGRATION=1` is set in the environment, and
2. the API key for the selected provider is configured.

```bash
# PowerShell
$env:LLM_RUN_INTEGRATION="1"; python -m pytest tests/test_llm_integration.py -v

# bash
LLM_RUN_INTEGRATION=1 python -m pytest tests/test_llm_integration.py -v
```

These are the only tests that make real provider calls (and consume tokens).

Frontend type-check + production build:

```bash
cd frontend
npm run build
```

## What's next (later levels)

Level 4 provides the reusable LLM layer (providers, structured output,
guardrails, prompt templates, usage tracking) that future levels build on. The
still-pending work is RAG / retrieval (Level 5) and the Extractor, Investigator
and Reviewer **agents** plus LangGraph orchestration (Level 6), which will live
under `backend/app/services/` and `backend/app/agents/`. Those agents will call
the Level 4 `LLMService` and inherit its central guardrails; the Level 3
deterministic document pipeline (`documents/` services) remains the extraction
seam and is **not** replaced by LLM calls.

