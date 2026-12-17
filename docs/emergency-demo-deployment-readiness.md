# ClientMind AI — Emergency Demo Deployment Readiness Audit

**Date:** 2026-12-17  
**Target Deadline:** Final Demo Deployment (Today)  
**Scope:** Strictly read-only readiness audit & local baseline verification across repository layout, Git state, FastAPI backend (Render / Docker), Next.js frontend (Vercel), Supabase Auth/DB/Storage, environment variables, CORS, and live demo completeness.  
**Live Changes Made:** **None** (zero deployments, zero migrations, zero DB writes, zero external API calls, zero `.env` / code edits).

---

## 1. Executive Verdict

**STATUS: CONDITIONAL GO (BLOCKERS MUST BE RESOLVED BEFORE PUBLIC DEPLOYMENT)**

The codebase builds and passes offline checks on both sides right now:
- **Backend (`backend/`):** Python `3.13.7`, `staging_config.py` passes all 5 checks, and `pytest` passes **`108 passed, 1 warning`** in `16.44s`.
- **Frontend (`frontend/`):** TypeScript passes (`tsc --noEmit` exit `0`), unit tests pass **`22 passed, 0 failed`**, and `next build` passes cleanly (`17/17` routes, `Middleware` `95.8 kB`).
- **Supabase Database (`pekzbvylferbhtnpaysu`):** Migrations `0001`–`0008` already applied and verified clean empty baseline (`check-6.2C-final.sql` -> `0 rows` per [phase-6.2E.3-independent-acceptance-audit.md](file:///d:/ClientMind%20AI/docs/phase-6.2E.3-independent-acceptance-audit.md)).

However, **6 concrete deployment/demo blockers** will cause runtime failures or an incomplete demo if you push straight to Render + Vercel without fixing them first.

---

## 2. Exact Verified Build & Start Specifications

### Backend (FastAPI — Render Web Service)
- **Recommended Runtime:** **Docker** using [Dockerfile](file:///d:/ClientMind%20AI/backend/Dockerfile) (`FROM python:3.13-slim`), OR Python `3.13` Web Service.
  - Why Docker is safer than native Render Python here: there is no `runtime.txt` / `.python-version` file in `backend/`, whereas [Dockerfile](file:///d:/ClientMind%20AI/backend/Dockerfile) pins `python:3.13-slim`, creates non-root user `api`, and matches verified `.venv` Python `3.13.7`.
- **Render Root Directory:** `backend` (CRITICAL — `Dockerfile` executes `COPY requirements.txt .` and `COPY app ./app`, which fails if built from repository root without specifying `backend`).
- **Docker Build Context (if deploying outside Render UI):** `docker build -t clientmind-api backend` from repo root.
- **Native Python Build Command (if using Render Python instead of Docker):** `pip install -r requirements.txt` (plus pin Python `3.13.7` via Render env `PYTHON_VERSION=3.13.7`).
- **Exact FastAPI Entry Point & Start Command:**
  - App module: `app.main:app` ([main.py](file:///d:/ClientMind%20AI/backend/app/main.py))
  - Start command: `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}`
- **Health Check Path (CRITICAL):** `/api/v1/health` (liveness, `200 OK`) and `/api/v1/health/ready` (config presence check). **There is no `GET /` route** — Render's default `/` probe returns `404`.
- **Swagger / OpenAPI:** Enabled at `/docs` and `/redoc` ONLY when `APP_ENV != "production"`. Note [Dockerfile](file:///d:/ClientMind%20AI/backend/Dockerfile#L2) sets `ENV ... APP_ENV=production` by default; override `APP_ENV=staging` in Render Environment if you want `/docs` visible during the demo.

### Frontend (Next.js App Router — Vercel)
- **Vercel Root Directory:** `frontend` (monorepo — no `vercel.json` exists in the repo).
- **Framework Preset:** Next.js (`next` `15.5.31` built cleanly locally).
- **Install Command:** `npm ci` (`package-lock.json` is present in `frontend/`).
- **Build Command:** `npm run build` (`next build`).
- **Start / Output:** Default Vercel Next.js App Router output (supports `Middleware` + dynamic `/clients/[id]`).
- **Build-Time Security Guard:** [next.config.ts](file:///d:/ClientMind%20AI/frontend/next.config.ts) inspects `NEXT_PUBLIC_SUPABASE_ANON_KEY` during `next build` and aborts if a non-anon / non-publishable key is configured.

---

## 3. Critical Deployment Blockers Identified

### BLOCKER 1 (Backend Runtime — Critical): `PyJWT` lacks `[crypto]` / `cryptography` in `requirements.txt`
- **Observed Evidence:**
  - Supabase staging (`pekzbvylferbhtnpaysu`) signs JWTs with **`ES256`**.
  - [backend/requirements.txt](file:///d:/ClientMind%20AI/backend/requirements.txt#L8) lists `PyJWT>=2.9.0,<3.0.0` (without `[crypto]`).
  - `pip show PyJWT cryptography` in `backend/.venv` confirmed `cryptography 51.0.1` has **`Required-by:` empty** — meaning none of `PyJWT`, `supabase`, `groq`, or `hindsight-client` declare `cryptography` as a transitive dependency.
- **Failure Mode:** On a clean Render Docker / Python build (`pip install -r requirements.txt`), `ES256` JWT verification in [security.py](file:///d:/ClientMind%20AI/backend/app/core/security.py#L98-L106) will fail at runtime when `PyJWT` attempts EC signature verification without `cryptography`.
- **Shortest Fix:** Change `PyJWT>=2.9.0,<3.0.0` to `PyJWT[crypto]>=2.9.0,<3.0.0` in [backend/requirements.txt](file:///d:/ClientMind%20AI/backend/requirements.txt) (or add `cryptography`) before pushing/building Docker.

### BLOCKER 2 (Git / Platform Delivery): Zero Git Commits & No Remote Configured
- **Observed Evidence:** `git remote -v` is empty and `git branch -a` / `git log` reports `fatal: your current branch 'master' does not have any commits yet`; all 6 top-level entries (`.gitignore`, `README.md`, `backend/`, `database/`, `docs/`, `frontend/`) are untracked.
- **Failure Mode:** Render and Vercel Git-based deployments cannot pull code until an initial commit is pushed to a GitHub/GitLab repository.
- **Safety Note:** [.gitignore](file:///d:/ClientMind%20AI/.gitignore) already excludes `.env`, `.env.local`, `.venv/`, `node_modules/`, `.next/`. Still run `git status --ignored` / `git diff --cached` before pushing to guarantee zero secrets are staged.

### BLOCKER 3 (Product Scope vs. Production Mode): Stages 3–4 Pages Are Empty in Vercel Production
- **Observed Evidence:**
  - Stage 1 (Auth + Shell + Workspace Switcher + Accept Invite) and Stage 2 (`/` Overview, `/clients`, `/clients/[id]`) are live and connected to FastAPI.
  - Because [frontend/src/lib/env.ts](file:///d:/ClientMind%20AI/frontend/src/lib/env.ts#L5-L7) hard-gates demo fixtures behind `process.env.NODE_ENV !== "production" && process.env.NEXT_PUBLIC_ENABLE_DEMO_MODE === "true"`, **`auth.isDemoMode` is always `false` in Vercel production builds**.
  - Consequently, all 8 Stage 3–4 UI routes still backed by [useClientMindStore.tsx](file:///d:/ClientMind%20AI/frontend/src/hooks/useClientMindStore.tsx) receive `LIVE_EMPTY_STATE` on Vercel:
    - `/interactions`, `/documents`, `/commitments`, `/memory`, `/assistant`, `/team`, `/portal` (`PortalView` renders `"No client is assigned to this profile."`), `/settings` (renders `"Reset Demo Data"` + empty state).
- **Demo Impact:** Evaluators clicking `/assistant`, `/memory`, `/interactions`, `/documents`, `/commitments`, `/team`, or `/portal` on the live Vercel URL today will see empty views or placeholder buttons, even though the backend APIs (`/api/v1/memory/*`, `/api/v1/clients/{id}/ask`, `/api/v1/clients/{id}/interactions`, etc.) ALREADY exist!
- **Decision Required Before Deploy (see Section 6):** Either (a) keep strict live Stage 1+2 scope for UI + demo `/memory` & `/ask` via FastAPI `/docs`, (b) wire minimal live UI slices for Priority Demo features (`/memory`, `/assistant`) first if deadline permits, or (c) keep `Stage 2` live and pre-approve any separate preview flag decision.

### BLOCKER 4 (CORS & Env Mismatch): Localhost Values Will Fail Browser Calls After Deploy
- **Observed Evidence (keys inspected safely; values never printed):**
  - `backend/.env` has `CORS_ORIGINS` set (`len=21`, i.e., `http://localhost:3000`).
  - `frontend/.env.local` has `NEXT_PUBLIC_API_BASE_URL` set (`len=28`, i.e., `http://localhost:8000/api/v1`).
  - Neither file is committed to Git (`.gitignore`).
- **Failure Mode:** If Vercel builds without Render's HTTPS API URL in `NEXT_PUBLIC_API_BASE_URL`, browsers try calling `http://localhost:8000/api/v1`. If Render does not list the exact Vercel origin (`https://<your-app>.vercel.app`, no trailing `/`) in `CORS_ORIGINS`, every cross-origin call from Vercel will fail CORS preflight (`Authorization`, `Content-Type`, `X-Business-Id`).
- **Ordering Requirement:** Deploy **Render Backend first** -> copy its HTTPS URL -> set `NEXT_PUBLIC_API_BASE_URL=https://<render-service>.onrender.com/api/v1` in **Vercel** -> deploy **Vercel Frontend** -> copy exact Vercel `https://...vercel.app` URL -> set `CORS_ORIGINS=https://<your-app>.vercel.app` in **Render** (and redeploy/restart Render).

### BLOCKER 5 (Supabase Auth Settings): Redirect URLs, Email Confirmation & Rate Limits
- **Observed Evidence:**
  - `backend/.env` leaves `SUPABASE_JWT_SECRET` empty (expected and valid for **ES256** JWKS verification via `SUPABASE_URL/auth/v1/.well-known/jwks.json`).
  - [register/page.tsx](file:///d:/ClientMind%20AI/frontend/src/app/register/page.tsx#L56-L61) + [auth.py](file:///d:/ClientMind%20AI/backend/app/api/v1/auth.py#L43-L67): if Supabase **Confirm email** is enabled, `sign_up` returns `requires_email_confirmation=true` and `access_token=null`, requiring email verification before login (and Supabase's built-in SMTP has tight hourly rate limits).
  - [forgot-password/page.tsx](file:///d:/ClientMind%20AI/frontend/src/app/forgot-password/page.tsx#L30-L31): passes `${window.location.origin}/login` as `redirect_to`.
- **Required Supabase Dashboard Actions:**
  1. Set **Site URL** to `https://<your-app>.vercel.app`.
  2. Add `https://<your-app>.vercel.app/**` (and Vercel preview URL pattern if needed) to **Authentication -> URL Configuration -> Redirect URLs**.
  3. Decide whether **Confirm email** should be disabled on the staging/demo Supabase project or whether a pre-seeded confirmed demo account will be used (avoids Supabase SMTP rate-limit failure during a live presentation!).

### BLOCKER 6 (Unverified Live External Providers & Cold Starts): Hindsight Cloud / Groq / Empty DB Onboarding
- **Observed Evidence:**
  - `backend/.env` has `GROQ_API_KEY`, `GROQ_MODEL` (`len=18`), `HINDSIGHT_BASE_URL`, `HINDSIGHT_API_KEY` populated, and `staging_config.py` passed `OK` offline.
  - However, live HTTPS connectivity and quota/auth against **Groq** and **Hindsight Cloud** have **not** been tested yet (explicitly paused since Phase 6.2E). Good news: [hindsight_service.py](file:///d:/ClientMind%20AI/backend/app/services/hindsight_service.py#L713-L738) catches provisioning exceptions (`bank_status="failed"` rather than crashing `/auth/register`), so registration still succeeds even if Hindsight Cloud is slow/unreachable.
  - **Hosting behavior:** Render Free Web Services spin down after 15 minutes of inactivity (~50s cold start on first request). Pre-warm `/api/v1/health` before the demo or use a paid Render starter instance (`$7/mo`).
  - **Signed-in user without workspace UX ([AppShell.tsx](file:///d:/ClientMind%20AI/frontend/src/components/layout/AppShell.tsx#L136-L141)):** If a user exists in Supabase Auth without a membership row, clicking `Create Workspace` links to `/register` (which creates a *new* Auth user) rather than a dedicated modal calling `POST /api/v1/businesses`. Always onboard demo owners via `/register` with a fresh email or pre-seeded workspace.

---

## 4. Required Environment Variables Matrix

### Render (Backend Service — Secrets Server-Side Only)
| Variable | Required? | Recommended Demo Value / Notes |
| :--- | :--- | :--- |
| `APP_ENV` | Yes | `staging` (keeps Swagger `/docs` enabled for backend demo) or `production` (hides `/docs`; note Dockerfile defaults to `production` unless set in Render env) |
| `API_V1_PREFIX` | Yes | `/api/v1` |
| `LOG_LEVEL` | Yes | `INFO` |
| `CORS_ORIGINS` | Yes | Exact Vercel origin(s), comma-separated, NO trailing slash (e.g. `https://clientmind-demo.vercel.app`) |
| `SUPABASE_URL` | Yes | `https://pekzbvylferbhtnpaysu.supabase.co` |
| `SUPABASE_ANON_KEY` | Yes | Same publishable/anon key as `backend/.env` |
| `SUPABASE_SERVICE_ROLE_KEY` | Yes | Server-side secret from `backend/.env` (NEVER put in Vercel) |
| `SUPABASE_JWT_SECRET` | No (ES256) | Not required for ES256 JWKS projects; only set if HS256 is ever enabled |
| `GROQ_API_KEY` | Yes (for AI Q&A) | Server-side key from `backend/.env` |
| `GROQ_MODEL` | Yes | Value matching `backend/.env` (`len=18`, e.g., `openai/gpt-oss-20b` default in `config.py`) |
| `HINDSIGHT_BASE_URL` | Yes | `https://api.hindsight.vectorize.io` (or configured URL in `backend/.env`) |
| `HINDSIGHT_API_KEY` | Yes (for Memory) | Server-side key from `backend/.env` |

### Vercel (Frontend Project — Root Directory `frontend`)
| Variable | Required? | Value / Notes |
| :--- | :--- | :--- |
| `NEXT_PUBLIC_SUPABASE_URL` | Yes | `https://pekzbvylferbhtnpaysu.supabase.co` |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Yes | Public anon/publishable key only (checked by `next.config.ts`) |
| `NEXT_PUBLIC_API_BASE_URL` | Yes | `https://<your-render-service>.onrender.com/api/v1` (NO trailing slash) |
| `NEXT_PUBLIC_ENABLE_DEMO_MODE` | No (ignored in prod) | Ignored by `env.ts` when `NODE_ENV === "production"` |

---

## 5. Local Verification Results (Run in This Session)

| Check | Command | Result | Notes |
| :--- | :--- | :--- | :--- |
| Backend config hygiene | `backend/.venv/Scripts/python.exe staging_config.py` | **PASS** | All 5 checks (`Supabase public fields`, `server settings`, `Hindsight`, `Groq`, `API prefix`) reported `OK` |
| Backend offline test suite | `backend/.venv/Scripts/python.exe -m pytest tests/ -q` | **PASS** | **`108 passed, 1 warning`** in `16.44s` |
| PyJWT ES256 crypto check | `pip show PyJWT cryptography` | **BLOCKER FOUND** | `PyJWT 2.15.1` does NOT list `cryptography` in `Requires`; `cryptography 51.0.1` has empty `Required-by:` |
| Frontend TypeScript | `npm run typecheck` (in `frontend/`) | **PASS** | `tsc --noEmit` exit `0` |
| Frontend offline tests | `npm test` (in `frontend/`) | **PASS** | **`22 passed, 0 failed`** |
| Frontend Next.js build | `npm run build` (in `frontend/`) | **PASS** | Built `17/17` routes + `Middleware` (`95.8 kB`) cleanly |

---

## 6. Shortest Safe Route to a Public Demo URL Today

1. **Pre-Push Local Fix (needs your approval — 2 minutes):**
   - Update [backend/requirements.txt](file:///d:/ClientMind%20AI/backend/requirements.txt) line 8 from `PyJWT>=2.9.0,<3.0.0` to `PyJWT[crypto]>=2.9.0,<3.0.0` so ES256 JWT verification works inside Render's clean Docker container.
   - *(Optional convenience)* Add `render.yaml` (`rootDir: backend`, `runtime: docker`, `healthCheckPath: /api/v1/health`) and verify zero secrets are tracked via `git status`.
   - *(Demo scope choice — confirm before pushing)* Decide whether to deploy **Stage 1+2 Live as-is** (Auth, Workspace Switcher, Live Overview `/`, Live Clients `/clients` & `/clients/[id]`, plus FastAPI `/docs` if `APP_ENV=staging`) OR wire live UI tabs for `/memory` & `/assistant` before cutover so the signature Hindsight UI pages work live without hitting Stage 3/4 empty screens.
2. **Git Commit & Push:**
   - Initialize/commit cleanly to a private/authorized GitHub repo (`backend/.env` and `frontend/.env.local` remain ignored).
3. **Deploy Backend on Render (First):**
   - Create Web Service -> Repo -> **Root Directory: `backend`** -> **Runtime: Docker** -> **Health Check Path: `/api/v1/health`**.
   - Add all Render env variables (temporarily set `CORS_ORIGINS=http://localhost:3000`, set `APP_ENV=staging` if you want `/docs` live).
   - Verify `GET https://<render-url>/api/v1/health` and `/api/v1/health/ready` return `200 OK` and `status: "ready"`.
4. **Deploy Frontend on Vercel (Second):**
   - Import Repo -> **Root Directory: `frontend`** -> Framework: `Next.js` -> Install: `npm ci` -> Build: `npm run build`.
   - Set `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, and `NEXT_PUBLIC_API_BASE_URL=https://<render-url>/api/v1`.
   - Deploy and copy the exact assigned `https://<app>.vercel.app` URL.
5. **Finalize CORS & Supabase Auth URLs (Third):**
   - Update Render `CORS_ORIGINS` to `https://<app>.vercel.app` and trigger Render restart/redeploy.
   - In Supabase Dashboard (`pekzbvylferbhtnpaysu`) -> Authentication -> URL Configuration: set **Site URL** to `https://<app>.vercel.app` and add `https://<app>.vercel.app/**` to **Redirect URLs**; verify Confirm Email setting vs demo test accounts.
6. **Live Smoke Run (with pre-seeded/synthetic demo business):**
   - Register 1 owner account on Vercel `/register` -> confirm `/` Overview loads live metrics -> create 1 client on `/clients` -> edit & view `/clients/[id]` -> verify `/api/v1/health/ready` and Hindsight bank status (`ready` vs `failed`).

---

**Stopping here per instructions — no files beyond this report were modified, and no live deployment, migration, or database writes were executed.**
