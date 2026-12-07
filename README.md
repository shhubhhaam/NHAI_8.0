# NHAI DPR Review & Verification Platform

A web-based workspace for managing National Highway project submissions and supporting the review of Detailed Project Reports (DPRs). The application brings project/submission management, document registration, extraction review, rule-based DPR verification, publishing, semantic indexing, and independent peer review into one workflow.

> **Important:** This is a decision-support and review-assistance system. Automated findings are evidence-linked and should not be treated as a substitute for approval or engineering judgement by authorized professionals.

## Screenshots

The following screenshots are included in [`ScreenShots/`](./ScreenShots/).

### 1. Reviewer overview

The dashboard summarizes the active project and submission, document counts, and the current workflow status.

![Reviewer overview dashboard](./ScreenShots/1.png)

### 2. Project and submission management

Create and manage highway projects and their DPR submissions/revisions.

![Project and submission management](./ScreenShots/2.png)

### 3. Document register

Upload DPR files, inspect registered documents, and view their classification and processing status.

![Document register](./ScreenShots/3.png)

### 4. Document processing and registry

Shows uploaded files progressing through processing and appearing in the registered-document list.

![Document processing and registry](./ScreenShots/4.png)

### 5. Review queue

Review extracted DPR information, inspect source-linked records, and take human review decisions.

![Review queue](./ScreenShots/5.png)

### 6. DPR verification

Run rule-based checks and inspect findings, severity, evidence, assumptions, limitations, and recommended actions.

![DPR verification](./ScreenShots/6.png)

### 7. Publish and index

Publish approved records and generate selective embeddings for eligible content.

![Publish and index](./ScreenShots/7.png)

---

## Core workflow

1. **Create a project** and register a DPR submission/revision.
2. **Upload DPR documents** into the submission's document register.
3. **Classify and extract** document content using the available format-specific extractors.
4. **Review extracted data** against source evidence; correct, approve, reject, or request re-extraction where applicable.
5. **Publish approved engineering data** to make it available to downstream verification and retrieval workflows.
6. **Run DPR verification** and inspect the generated findings.
7. **Generate embeddings** from approved semantic content for knowledge retrieval.
8. **Conduct independent peer review** through reviewer qualification, assignment, independence declaration, and checklist submission.

## Main capabilities

- **Project and submission management:** Maintain project metadata and submission revisions.
- **Document registry:** Upload files, assign document categories, track processing state, and detect duplicate content using SHA-256 hashes.
- **Multi-format extraction:** The backend includes extractors for PDF text/tables, Excel, PowerPoint, OCR, drawings, and geospatial inputs (including KML/KMZ handling).
- **Extraction quality checks:** Capture extraction warnings and preserve source traceability such as page, sheet, table, cell, or bounding-box references where available.
- **Human-in-the-loop review:** Inspect extracted text blocks, tables, facts, and geometries; record review decisions before publishing.
- **Rule-based DPR verification:** The implemented pilot checks include DPR package completeness, document/extraction quality, pavement-layer thickness baselines, BOQ arithmetic, and cross-document chainage/layer consistency.
- **Evidence-oriented findings:** Verification results include status, severity, observations, expected and observed values, confidence, assumptions, limitations, evidence references, and recommended actions.
- **Publish and index:** Publish approved data and selectively embed approved semantic text blocks for retrieval.
- **Knowledge search:** Backend endpoints support indexing submission content and searching the knowledge base.
- **Independent peer review:** Separate reviewer and administrator workspaces support reviewer profiles, qualification review, assignment, conflict/independence declarations, and checklist-based review.

### Verification scope note

The verification engine defines a pilot mandatory DPR document set consisting of:

- Main DPR
- Pavement report
- Traffic report
- Schedule A
- Schedule B
- BOQ estimate
- Engineering drawing

The pavement check uses conservative IRC:37 baseline minimum layer thicknesses. The implementation itself notes that this is not a complete pavement design check; project-specific design traffic, subgrade CBR, and climate may justify different values. Treat results as review flags requiring professional assessment where indicated.

## Technology stack

| Layer | Technologies |
|---|---|
| Frontend | Next.js 16, React 19, TypeScript |
| Authentication | Supabase Auth (`@supabase/ssr`, `@supabase/supabase-js`) |
| Backend API | Python, FastAPI, Pydantic |
| Persistence | PostgreSQL, SQLAlchemy, Alembic |
| Geospatial database support | PostGIS-enabled PostgreSQL image in the supplied Docker Compose configuration |
| Document processing | PyMuPDF, pdfplumber, openpyxl, python-pptx, pytesseract, GeoPandas, Shapely |
| Vector retrieval | pgvector; BGE-M3 embedding provider in the indexing module |
| Local file storage | Configurable local storage backend |

## Repository structure

```text
.
├── backend/
│   ├── app/
│   │   ├── api/              # FastAPI route modules
│   │   ├── core/             # Settings and authentication
│   │   ├── database/         # SQLAlchemy session and DB connection
│   │   ├── ingestion/        # Classification, extraction, normalization,
│   │   │                     # quality checks, publishing and embeddings
│   │   ├── models/           # SQLAlchemy models
│   │   ├── schemas/          # Pydantic schemas
│   │   ├── services/         # Retrieval services
│   │   ├── storage/          # File-storage abstraction and local backend
│   │   └── verification/     # DPR verification engine
│   ├── migrations/           # Alembic migrations
│   ├── scripts/              # Administrative/bootstrap scripts
│   ├── tests/                 # Backend tests
│   ├── .env.example
│   ├── AUTH_SETUP.md
│   ├── docker-compose.yml
│   └── requirements.txt
├── frontend/
│   ├── src/app/               # Next.js routes and workspace UI
│   ├── src/components/        # Shared UI components
│   ├── src/lib/               # Auth and Supabase client
│   └── .env.example
├── ScreenShots/               # Application screenshots used above
└── README.md
```

## Prerequisites

Install the following before running the application:

- Python 3.11+ (use a version compatible with the pinned/installed packages in your environment).
- Node.js 20+ and npm.
- Docker Desktop / Docker Engine (for the supplied PostgreSQL + PostGIS and Redis services).
- A Supabase project with Email authentication enabled.
- Tesseract OCR installed and available on `PATH` if OCR extraction is required.

The repository uses environment-based configuration. The example files contain placeholders; provide your own Supabase and database credentials.

## Local setup

### 1. Configure the backend

Open a terminal in the repository root:

```bash
cd backend
python -m venv .venv
```

Activate the environment:

**Windows PowerShell**
```powershell
.venv\Scripts\Activate.ps1
```

**macOS / Linux**
```bash
source .venv/bin/activate
```

Install dependencies and create the backend environment file:

```bash
pip install -r requirements.txt
```

Copy `backend/.env.example` to `backend/.env`, then configure at least:

```dotenv
APP_NAME="NHAI DPR Verification API"
APP_ENV=development
DEBUG=true

DATABASE_URL=postgresql+psycopg://nhai:nhai_dev_password@localhost:5432/nhai_dpr

SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_ANON_KEY=<your-supabase-anon-key>
SUPABASE_SERVICE_ROLE_KEY=<your-service-role-key>

STORAGE_BACKEND=local
LOCAL_STORAGE_DIR=./data/storage
```

Keep `SUPABASE_SERVICE_ROLE_KEY` on the backend only. Never expose it through a `NEXT_PUBLIC_` variable or commit it to source control.

### 2. Start local services

From the `backend/` directory:

```bash
docker compose up -d
```

This starts the PostgreSQL/PostGIS database and Redis service defined in `backend/docker-compose.yml`.

The default local database URL above matches the supplied Compose database credentials. For Supabase PostgreSQL, replace it with the connection string for your project.

### 3. Apply database migrations

Still from `backend/`:

```bash
python -m alembic upgrade head
```

### 4. Configure Supabase authentication

Follow [`backend/AUTH_SETUP.md`](./backend/AUTH_SETUP.md) for the full authentication and authorization procedure. In summary:

1. Enable the Email provider in Supabase Authentication.
2. Set the Supabase Site URL and allowed login redirect URLs.
3. Configure the backend Supabase environment variables.
4. Create the first administrator using the backend bootstrap script:

   ```bash
   python -m scripts.bootstrap_supabase_admin
   ```

5. Provision any additional administrator accounts through the private administrative process described in `AUTH_SETUP.md`.

The sign-in role selection is not itself an authorization grant. The API checks the server-side role associated with the authenticated Supabase account.

### 5. Run the backend API

From `backend/` with the virtual environment active:

```bash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Useful endpoints:

- API health: `http://127.0.0.1:8000/health`
- Database health: `http://127.0.0.1:8000/health/db`
- Interactive API documentation: `http://127.0.0.1:8000/docs`

### 6. Configure and run the frontend

Open a second terminal:

```bash
cd frontend
npm install
```

Copy `frontend/.env.example` to `frontend/.env.local` and set:

```dotenv
NEXT_PUBLIC_SUPABASE_URL=https://<project-ref>.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=<your-supabase-anon-or-publishable-key>
NEXT_PUBLIC_API_BASE=http://127.0.0.1:8000
```

Start the development server:

```bash
npm run dev
```

Open `http://localhost:3000`.

## Independent peer-review setup

The independent peer-review workspace is separate from project-owner permissions:

- `/peer-review` is the reviewer workspace.
- `/peer-review-admin` is the administrator workspace.
- A reviewer must submit a qualification profile.
- The documented qualification rule requires retired government-officer status and at least 10 years of highway or bridge experience.
- An administrator must verify the qualification before the reviewer can be assigned a DPR.
- Reviewers must complete independence/conflict declarations before accessing source files.
- Assignments are limited to two active packages per reviewer.
- Checklist decisions marked `PASS` or `REVIEW` require an evidence reference.

Review the migration note in `backend/AUTH_SETUP.md` and apply the peer-review migration through the normal database deployment process before enabling these routes in a deployed environment.

## Tests

### Backend

From `backend/` with the virtual environment active:

```bash
pytest
```

### Frontend

From `frontend/`:

```bash
npm test
```

## Security and deployment notes

- Do not commit `.env`, `.env.local`, service-role keys, database passwords, or other credentials.
- Configure production CORS origins explicitly; the current FastAPI configuration allows the local development origins `localhost:3000` and `127.0.0.1:3000`.
- Use HTTPS and secure Supabase redirect URLs in deployed environments.
- Apply database migrations as a controlled deployment step.
- Configure durable object storage and backups before handling production DPR submissions. The included storage implementation defaults to local filesystem storage.
- Review automated verification findings with qualified engineers; the rule set is a pilot and does not replace formal DPR appraisal or statutory approvals.

## Current implementation boundaries

- The configured storage factory currently implements the `local` backend; selecting `s3` raises `NotImplementedError`.
- BGE-M3 is loaded lazily by the embedding provider. Ensure the required embedding runtime dependency and model availability are configured before using production embedding generation.
- The supplied Docker Compose file starts Redis, but a background-worker/Celery execution workflow is not established by that file alone.
- OCR extraction requires a working Tesseract installation on the host.
- The verification checks are a defined pilot rule set, not an exhaustive implementation of every NHAI, IRC, or MoRTH review requirement.

## License

No license file was present in the supplied project archive. Add an appropriate `LICENSE` file before distributing the project as open source.
