# ClientMind AI

Multi-tenant AI-powered client relationship and business intelligence platform powered by **Hindsight Cloud** long-term memory, **Groq**, **FastAPI**, **Supabase**, and **Next.js**.

## Reproduce the live memory demo

Open https://clientmind-ai.vercel.app and use an isolated workspace with synthetic records.
Save a shared March preference for yellow packaging, then a private April correction to purple.
Ask staff which packaging color is current. Check the dated sources and repeat as the linked
portal client. Only the shared March record should appear there.

Supabase stores the originals. Set HINDSIGHT_API_KEY on the API server to index new records
in Hindsight Cloud. Check indexed on POST /api/v1/memory/retain and semantic_hits on
POST /api/v1/memory/recall. Staff queries use strict client tags, then recheck returned IDs
against the database. Multi-term questions can include additional semantic matches.
Portal requests use shared database rows only. Groq writes reflections from retrieved evidence.
Older rows and failed index writes remain searchable by text. There is no automatic backfill.
Readiness reports configuration, not a successful call to the cloud.

## Monorepo Structure

```text
clientmind-ai/
├── frontend/          # Next.js (App Router, TypeScript, Tailwind CSS)
├── backend/           # FastAPI (Python 3.13+, Pydantic v2, Hindsight, Groq, Supabase)
├── database/          # PostgreSQL schema & Supabase migrations (Phase 2)
└── docs/              # PRD, architecture, and API docs
```

## Prerequisites

- **Node.js** 20+ (verified on v26.7.0)
- **Python** 3.13 (recommended; verified on Python 3.13.7)
- Accounts/keys for **Supabase**, **Groq**, and **Hindsight Cloud** (configured in Phases 2–3)

## Environment Configuration

Copy the example environment files and populate them with your credentials (never commit `.env` or `.env.local`):

- Backend: `backend/.env.example` -> `backend/.env`
- Frontend: `frontend/.env.example` -> `frontend/.env.local`

## Database Setup (Supabase PostgreSQL)

1. Run [database/migrations/0001_initial_schema.sql](database/migrations/0001_initial_schema.sql) in your Supabase SQL Editor.
2. Run [database/migrations/0002_rls_policies.sql](database/migrations/0002_rls_policies.sql) to enable Row Level Security and the `auth.users` sync trigger.
3. Apply [0003_activity.sql](database/migrations/0003_activity.sql) for private uploads and atomic document approval. Review [staging and deployment](docs/release.md) first.
4. Apply [0004_document_identity.sql](database/migrations/0004_document_identity.sql) before using uploads. Follow the [configuration checklist](docs/configuration.md).
5. See [docs/database.md](docs/database.md) for table definitions and RBAC rules.

## Hindsight Cloud Setup

1. Create an API key in Hindsight Cloud (`https://ui.hindsight.vectorize.io`).
2. Add `HINDSIGHT_BASE_URL=https://api.hindsight.vectorize.io` and `HINDSIGHT_API_KEY=...` to `backend/.env` (never expose this key in `frontend/.env.local`).
3. New businesses automatically provision an isolated bank named `biz_{business_id}`, with per-client tags (`client:{client_id}`) and `memory_audit` logging. See [docs/API.md](docs/API.md) for endpoint details.

## Local Development

### Backend (FastAPI)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Health check: `http://localhost:8000/api/v1/health`

### Frontend (Next.js)

```powershell
cd frontend
npm ci
npm run dev
```

App URL: `http://localhost:3000`

## Testing

```powershell
cd backend
.\.venv\Scripts\pytest.exe -v
```
