# ClientMind AI — Antigravity Application Security Review

**Date:** 2026-12-19  
**Branch:** `codex/staging` (`e87a170`)

---

## 1. Authentication & Session Controls
- **JWT Verification (`backend/app/core/security.py`):** Verifies Supabase ES256/RS256/HS256 signatures via JWKS / configured secret; never accepts unsigned tokens; rejects tokens missing `iat` or issued prior to `account_state.token_valid_after`.
- **Global Suspension & Revocation (`backend/app/api/v1/auth.py`):** `/auth/me` evaluates `account_state != "active"` before returning any workspace or CEO flags (`recommended_destination: "/login"`, `memberships: []`); `/auth/login` similarly suppresses workspace memberships for suspended accounts.
- **MFA Enforcement:** Outside `APP_ENV="test"`, `Settings.model_post_init` enforces `CEO_REQUIRE_MFA = True`; `/platform*` verifies `aal2` within session max age, and `PlatformChallenge.tsx` blocks platform rendering until MFA challenge completes. Sensitive founder grant operations require recent MFA (`mfa_verified`).

---

## 2. Authorization & Multi-Tenant Isolation
- **Server-Authoritative RBAC (`backend/app/api/deps.py`):**
  - `require_platform_ceo`: singleton `platform_principal` + active `account_state` + `aal2`.
  - `require_capability`: explicit check against `admin_grants` with **zero implicit employee fallback** when `access_kind == "admin"`, and blocks `held=True` members.
  - `get_workspace_context`: requires valid active `company_state`, active `business_members`, non-held `member_access`, and rejects forged `X-Business-Id` headers (`403`).
- **Frontend Alignment Fixes (`e87a170`):** Removed misleading delegated-admin UI shortcuts & employee labels so browser controls accurately mirror backend grants without firing unintended `403`s; live client users visiting `/` or restricted staff routes render isolated `<PortalView />` cleanly.

---

## 3. PostgreSQL Row Level Security & Atomic RPCs (`0001`–`0018`)
- Forced RLS on public tables; `anon` & `authenticated` revoked from internal queue/audit/state tables (`outbox`, `events`, `memory_sync`, `project_memory`, `member_access`, `admin_grants`, `platform_principal`).
- Legacy `create_workspace_with_owner` revoked from `service_role` in `0012`; company creation flows strictly through `approve_company_application` + `accept_company_activation`.
- `0018_atomic_workflows.sql` pairs optimistic-versioned `transition_task` updates with `submissions`, `decisions`, `events`, and `task_events`, plus row locks on `replace_admin_grants`.
- Verified in PG17 (`validate_migrations_0001_0016.py`) + concurrent Python `ThreadPoolExecutor` tests (`160 passed`).

---

## 4. File Privacy, Invitation Security & Staging Guardrails
- **Storage & Attachments (`backend/app/api/v1/communication.py`, `clients.py`):** Private bucket `client-documents`; magic-byte/Zip/PDF-page-count/UTF-8 null-byte validation; 5 MB limit; SHA-256 verification; safe `Content-Disposition` downloads gated by business, project/client scope, and client audience (`is_shared_with_client` / `verified`).
- **Invitations (`businesses.py`, `delivery.py`, `invitation_mail.py`):** Tokens stored as SHA-256 `token_hash` (`never` returned in listing endpoints); staging recipient allowlist (`QA_EMAIL_ALLOWLIST`) prevents accidental external emails during staging tests; `INVITE_ORIGIN` requires HTTPS in non-local envs.
- **Staging Build & Environment Separation (`frontend/next.config.ts`):** Refuses to build `codex/staging` if `NEXT_PUBLIC_SUPABASE_URL` or `NEXT_PUBLIC_API_BASE_URL` point away from `oaftxnopvfwvdkiefbjw` / `clientmind-qa-api*.onrender.com`.
- **Service Credentials:** `SUPABASE_SERVICE_ROLE_KEY`, `GROQ_API_KEY`, `HINDSIGHT_API_KEY`, `BREVO_API_KEY` remain strictly backend-only (`repr=False`); `next.config.ts` explicitly rejects non-anon/service keys in `NEXT_PUBLIC_SUPABASE_ANON_KEY`.

---

## 5. Remaining Security Risks & Operational Notes
1. **No Virus/Malware Scanner:** Structural signature & decompression-size checks are enforced locally; malware scanning (ClamAV / cloud AV) is not integrated.
2. **Vercel Preview SSO Gate:** Kept hosted Vercel browser interaction blocked during unauthenticated QA without bypass (appropriate protection for preview envs, but requires operator auth to finish hosted UI checks).
3. **Sleeping Free-Tier Worker Semantics:** On Render free plan, `delivery.py` polls inside the FastAPI lifespan; external keep-alive or paid background worker is required for SLA-backed unattended retries.
