# ClientMind AI — Environment Variable Checklist (Render & Vercel)

**Date:** 2026-12-18  
**Security Rule:** Never store actual API keys, JWTs, service-role keys, or database passwords in Git or markdown reports.

---

## 1. Backend Environment Variables (Render Docker Web Service — `backend/app/core/config.py`)

| Variable | Required? | Present in `render.yaml` | Format / Allowed Values | Purpose |
| :--- | :---: | :---: | :--- | :--- |
| `APP_NAME` | Yes | Yes (`ClientMind AI`) | String | FastAPI application metadata |
| `APP_ENV` | Yes | Yes (`production`) | `development \| staging \| production \| test` | Environment guard & runtime behavior |
| `APP_VERSION` | Optional | Default `0.1.0` | String | Version stamp returned by health/info |
| `API_V1_PREFIX` | Yes | Yes (`/api/v1`) | String | Base prefix for all REST endpoints |
| `LOG_LEVEL` | Yes | Yes (`INFO`) | `DEBUG \| INFO \| WARNING \| ERROR` | Structured logging threshold |
| `CORS_ORIGINS` | Yes | `sync: false` | Comma-separated or JSON array (`https://clientmind-ai.vercel.app`) | Strict browser origin allowlist |
| `SUPABASE_URL` | Yes | `sync: false` | `https://<ref>.supabase.co` | Supabase Auth, PostgREST, Storage URL |
| `SUPABASE_ANON_KEY` | Yes | `sync: false` | Supabase anon JWT | Public Supabase Auth client operations |
| `SUPABASE_SERVICE_ROLE_KEY` | **Critical** | `sync: false` | Supabase service_role JWT (**backend-only**) | RLS-authorized RPC & DB repository ops |
| `SUPABASE_JWT_SECRET` | Conditional | No | HS256 secret (only needed if HS256 tokens used; ES256 uses JWKS) | Token signature verification fallback |
| `GROQ_API_KEY` | Recommended | `sync: false` | Groq secret key (**backend-only**) | Enables live `/ai/ask` & `/platform/ai/ask` |
| `GROQ_MODEL` | Yes | `sync: false` | e.g. `openai/gpt-oss-20b` or `llama-3.3-70b-versatile` | Default Groq model identifier |
| `HINDSIGHT_BASE_URL` | Recommended | Default `https://api.hindsight.vectorize.io` | HTTPS URL | Hindsight Cloud API base |
| `HINDSIGHT_API_KEY` | Recommended | `sync: false` | Hindsight Cloud API key (**backend-only**) | Per-business memory bank recall/retain |
| `BREVO_API_KEY` | Recommended | **Add in Render** | Brevo v3 SMTP API key | Sends transactional invitation & onboarding emails |
| `INVITE_SENDER` | Recommended | **Add in Render** | Verified sender email address | `sender.email` header for Brevo delivery |
| `INVITE_ORIGIN` | Yes | **Add in Render** (default `https://clientmind-ai.vercel.app`) | HTTPS origin without trailing slash | Prefix used in `/join#<token>` links |
| `CEO_REQUIRE_MFA` | Required | Enforced outside tests | `true` | Enroll verified TOTP before CEO binding |
| `CEO_SESSION_MAX_AGE_SECONDS` | Recommended | **Add in Render** (default `28800`) | Positive integer (seconds) | Maximum CEO JWT age (`8h` default) |

---

## 2. Frontend Environment Variables (Vercel — `frontend/src/lib/env.ts` & hooks)

| Variable | Required? | Scope | Expected Production Value |
| :--- | :---: | :--- | :--- |
| `NEXT_PUBLIC_SUPABASE_URL` | **Yes** | Client + SSR (`@supabase/ssr`) | Matching Supabase project URL (`https://<ref>.supabase.co`) |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | **Yes** | Client + SSR | Public Supabase anon key (NEVER service-role key) |
| `NEXT_PUBLIC_API_BASE_URL` | **Yes** | Client | `https://clientmind-ai-api.onrender.com/api/v1` |
| `NEXT_PUBLIC_ENABLE_DEMO_MODE` | **Must NOT be enabled** | Dev-only | Keep unset or `false` (`NODE_ENV === "production"` blocks demo mode) |

---

## 3. Supabase Auth Redirect Allowlist (Dashboard Setting)

Verify the following redirect URLs are permitted under **Supabase -> Authentication -> URL Configuration**:
- `https://clientmind-ai.vercel.app/reset-password`
- `https://clientmind-ai.vercel.app/join`
- `https://clientmind-ai.vercel.app/activate`
- `https://clientmind-ai.vercel.app/accept-invite`

## Notification and project memory workers

Apply migrations through 0018 first. Set DELIVERY_ENABLED=true to start polling during API lifespan. For a dedicated process, leave API polling off and run `python -m app.services.delivery` from backend. That command starts polling directly. A sleeping web host delays delivery.

Configure BREVO_API_KEY, verified INVITE_SENDER and HTTPS INVITE_ORIGIN for email. In staging set QA_EMAIL_ALLOWLIST to exact comma-separated synthetic addresses for notification delivery. Configure Hindsight for project memory sync. Keep all provider keys server-side. Check both queues for stuck or exhausted jobs after restart. Stop dedicated processes and disable API polling before rollback.
