# ClientMind AI — Phase 6.1: Supabase Backend Integration Preflight Report

**Status:** Preflight inspection complete (read-only). No frontend, backend, database migration, or `.env` files were modified, no migrations were executed, and no live external services were contacted.

---

## 1. Existing Implementation

### 1.1 Backend Configuration, Security & Supabase Layer (`backend/app/`)
- **Configuration (`backend/app/core/config.py`)**:
  - `Settings` loads `.env` via `pydantic-settings` (`hide_input_in_errors=True`, `repr=False` on `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_JWT_SECRET`, `GROQ_API_KEY`, `HINDSIGHT_API_KEY`).
  - Exposes readiness properties: `supabase_configured` (requires non-placeholder `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`), `groq_configured`, and `hindsight_configured`.
  - Default `GROQ_MODEL` is `openai/gpt-oss-20b`. Default `CORS_ORIGINS` is `["http://localhost:3000"]`.
- **JWT Verification & Token Utilities (`backend/app/core/security.py`)**:
  - `verify_supabase_jwt(token, settings)` supports both symmetric `HS256`/`HS384`/`HS512` (using `SUPABASE_JWT_SECRET`) and asymmetric `RS256`/`ES256` (fetching signing keys from `{SUPABASE_URL}/auth/v1/.well-known/jwks.json` via `PyJWKClient`).
  - Validates `audience="authenticated"` and required claims (`exp`, `sub`, `aud`, `email`), returning a `TokenUser` (`user_id`, `email`, `full_name`).
  - Includes `hash_token()` (SHA-256) and `generate_invite_token()` for invitation token hashing.
- **Supabase Gateways & Repository (`backend/app/database/supabase_client.py`, `backend/app/database/repository.py`)**:
  - `SupabaseAuthGateway` uses `SUPABASE_ANON_KEY` for `sign_up`, `sign_in_with_password`, `send_password_recovery`, and `sign_out`.
  - `SupabaseWorkspaceRepository` uses a cached `SUPABASE_SERVICE_ROLE_KEY` client (`_cached_admin_client`) for backend persistence: `upsert_user`, `get_user`, `create_business_with_owner` (auto-assigns `hindsight_bank_id = biz_{business_id}`), `list_user_memberships` (`status="active"`), `get_business`, `list_business_members`, `create_invitation`, `accept_invitation`, `create_client`, `list_clients_for_context`, `get_client_for_context`, `assign_employee_to_client`, `remove_employee_assignment`, `record_memory_audit`, and `list_memory_audit`.
  - Enforces application-layer RBAC in `list_clients_for_context` and `get_client_for_context`: `owner` sees all non-deleted clients in the business; `employee` sees only clients listed in `client_assignments`; `client` sees only their matching `portal_user_id` row passed through `redact_client_for_role()`.
- **FastAPI Dependencies & Routes (`backend/app/api/deps.py`, `backend/app/api/v1/`)**:
  - `get_current_user`, `get_workspace_context` (resolves `X-Business-Id` against active memberships), `require_roles(...)`, and `authorize_client_access` enforce auth, tenant scoping, and role permissions.
  - Implemented route groups (`backend/app/api/v1/router.py`):
    - **Health (`health.py`)**: `GET /api/v1/health`, `GET /api/v1/health/ready` (configuration check only).
    - **Auth (`auth.py`)**: `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, `POST /api/v1/auth/password-recovery`, `POST /api/v1/auth/logout`, `GET /api/v1/auth/me`.
    - **Businesses & Team (`businesses.py`)**: `POST /api/v1/businesses`, `GET /api/v1/businesses/current`, `GET /api/v1/businesses/current/members`, `POST /api/v1/businesses/current/invitations`, `POST /api/v1/businesses/invitations/accept`, `POST /api/v1/businesses/current/assignments`, `DELETE /api/v1/businesses/current/assignments/{client_id}/{user_id}`, `PATCH /api/v1/businesses/current/members/{user_id}`.
    - **Clients (`clients.py`)**: `GET /api/v1/clients`, `POST /api/v1/clients`, `GET /api/v1/clients/{client_id}`, `GET /api/v1/clients/{client_id}/memories`.
    - **Client Activity (`activity.py`)**: `PATCH /api/v1/clients/{client_id}`, `GET /activity`, `GET /summary`, `POST /interactions`, `POST /retry/{item}`, `POST /commitments`, `PATCH /commitments/{item}`, `POST /documents`, `POST /documents/{item}/approve`, `POST /ask`.
    - **Memory (`memory.py`)**: `POST /api/v1/memory/retain`, `POST /api/v1/memory/recall`, `POST /api/v1/memory/reflect`, `GET /api/v1/memory/audit`.
- **Hindsight Integration (`backend/app/services/hindsight_service.py`)**:
  - `MemoryService` supports `retain` (including `persisted: bool = False` used by `activity.py` for idempotent `interaction-{id}` keys), `recall`, `reflect`, `list_client_memories`, text sanitization (`sanitize_untrusted_text`), client-scoped tags (`client:{id}`, `portal_visible:true`), and `memory_audit` recording.

### 1.2 Database Schema, Migrations & Staging Scripts (`database/`)
- `database/migrations/0001_initial_schema.sql`: Enables `pgcrypto`, creates `set_updated_at()`, 12 tables (`users`, `businesses`, `business_members`, `clients`, `client_assignments`, `business_invitations`, `interactions`, `documents`, `commitments`, `ai_sessions`, `memory_audit`, `notifications`), composite foreign keys `(client_id, business_id)` enforcing cross-table business alignment, indexes, and 12 `updated_at` triggers.
- `database/migrations/0002_rls_policies.sql`: Creates `handle_new_auth_user()` + `on_auth_user_created` trigger on `auth.users`, `SECURITY DEFINER` helpers (`is_business_member`, `has_business_role`, `can_access_client`, `can_access_client_item`), enables RLS on all 12 `public` tables, and defines 23 scoped RLS policies.
- `database/migrations/0003_activity.sql`: Creates/validates private Supabase Storage bucket `client-documents` (`public = false`, 5 MB limit, PDF/DOCX/TXT MIME types), revokes direct `INSERT`/`UPDATE`/`DELETE` on `documents`, `interactions`, `commitments`, `ai_sessions`, and `memory_audit` from `anon` and `authenticated`, and installs `approve_client_document(...)` (`SECURITY INVOKER`, `SET search_path = ''`, granted exclusively to `service_role`).
- `database/migrations/0004_document_identity.sql`: Adds nullable `file_sha256` with 64-char hex `CHECK` constraint on `public.documents`, partial unique index `documents_per_client_sha256`, `idx_ai_sessions_history`, and `idx_commitments_upcoming`.
- `database/verify-staging.sql` and `database/backup-staging.ps1`: Read-only schema/RLS/bucket verification script and external PostgreSQL custom-format backup script.

### 1.3 Frontend Auth & API Scaffolding (`frontend/src/`)
- **Supabase SSR Helpers**: `frontend/src/lib/supabase/client.ts` (`createSupabaseBrowserClient`, `isSupabasePublicConfigured`) and `frontend/src/lib/supabase/server.ts` (`createSupabaseServerClient`) exist via `@supabase/ssr`.
- **Legacy API Helpers**: `frontend/src/lib/auth-client.ts` (`saveAuthSession`, `clearAuthSession`, `apiRequest` injecting `Authorization: Bearer` and `X-Business-Id` from `localStorage`), `frontend/src/lib/api.ts` (`/health` and `/health/ready` checks), and `frontend/src/components/Workspace.tsx` (prototype component wired to `/auth/me` and `/clients`, currently unused by the App Router pages).
- **Current App State**: All active App Router pages (`/login`, `/register`, `/forgot-password`, `/`, `/clients`, `/clients/[id]`, `/interactions`, `/documents`, `/assistant`, `/memory`, `/commitments`, `/team`, `/portal`, `/settings`) currently run in local UI Preview Mode via `useClientMindStore.tsx` (`localStorage` key `clientmind_ui_state_v1`) and local `hindsightEngine.ts`.

---

## 2. Missing Implementation

### 2.1 Frontend Integration Gaps
- **Live Auth Wiring**: `/login`, `/register`, and `/forgot-password` operate purely against `useClientMindStore` mock state and do not invoke Supabase Auth or FastAPI (`/auth/login`, `/auth/register`, `/auth/password-recovery`, `/auth/logout`, `/auth/me`).
- **Route Protection & Session Middleware**: `frontend/src/middleware.ts` does not exist; unauthenticated users are not redirected away from protected workspace routes, and `@supabase/ssr` cookies are not refreshed on SSR navigation.
- **Session Lifecycle Synchronization**: `auth-client.ts` reads static tokens from `localStorage` instead of reading/refreshing active tokens from the Supabase browser client (`getSession()`).
- **Workspace Modules Still on Mock Store**: Dashboard Overview, Clients, Client Profile, Interactions, Documents, AI Assistant, Memory Intelligence, Commitments, Team, Portal, and Settings still read/write `mockData` through `useClientMindStore` rather than FastAPI endpoints (including Phase 5 UX features such as client-side SHA-256 duplicate document feedback and commitment/team/portal workflows).
- **Invitation Acceptance & Password Reset Completion Routes**: There is no frontend `/invite` acceptance page calling `POST /api/v1/businesses/invitations/accept`, nor a `/auth/reset-password` (or `/auth/callback`) route to finalize Supabase password recovery links.

### 2.2 Backend & API Gaps
- **Global Business Overview Endpoint**: `GET /api/v1/dashboard/overview` is not implemented; only per-client `GET /api/v1/clients/{client_id}/summary` exists (`activity.py`).
- **Client Deletion Endpoint**: `DELETE /api/v1/clients/{client_id}` is not implemented (currently `PATCH /api/v1/clients/{client_id}` updates status/fields).
- **Commitment Approval Endpoint**: `PATCH /api/v1/clients/{client_id}/commitments/{item}` filters `.eq("requires_approval", False)` (`activity.py`), meaning commitments flagged with `requires_approval = True` cannot yet be approved or advanced through `activity.py`.
- **Invitation Management & Member Removal**: Endpoints to list pending `business_invitations`, revoke/resend invitations, or remove/delete a business membership do not exist (only `POST /current/invitations`, `POST /invitations/accept`, and `PATCH /current/members/{user_id}` for `active`/`suspended` status exist).
- **Notifications API**: `public.notifications` has schema and RLS coverage, but no FastAPI router/endpoints read or mark notifications as read.
- **Bug in `SupabaseAuthGateway.sign_out` (`backend/app/database/supabase_client.py:126-130`)**: Calls `self._anon.auth.admin.sign_out(access_token, scope="local")` using the `anon`/publishable client (`self._anon`). Supabase Auth Admin APIs require `service_role` authorization; against live Supabase, `POST /api/v1/auth/logout` is expected to fail with HTTP `502` unless switched to an admin (`service_role`) client or handled properly.
- **Repository Abstraction Bypass**: `activity.py` and `businesses.py:set_member_state` query `repo._db` directly rather than typed `WorkspaceRepository` methods, making backend unit tests dependent on mocking internal Supabase client attributes for those paths.

---

## 3. Supabase Readiness

### 3.1 Environment Variable Presence (Values Not Inspected/Printed)
- **`backend/.env`**:
  - `APP_NAME`, `APP_ENV`, `APP_VERSION`, `API_V1_PREFIX`, `LOG_LEVEL`, `CORS_ORIGINS`: **Present**.
  - `SUPABASE_URL`: **Present** (length 40).
  - `SUPABASE_ANON_KEY`: **Present** (length 46 — matches Supabase `sb_publishable_` key length format supported by `docs/configuration.md`).
  - `SUPABASE_SERVICE_ROLE_KEY`: **Present** (length 41 — matches Supabase `sb_secret_` key length format supported by `docs/configuration.md`).
  - `SUPABASE_JWT_SECRET`: **Empty**.
  - `HINDSIGHT_BASE_URL`, `HINDSIGHT_API_KEY`, `GROQ_MODEL`, `GROQ_API_KEY`: **Present**.
- **`frontend/.env.local`**:
  - `NEXT_PUBLIC_SUPABASE_URL`: **Present** (length 40).
  - `NEXT_PUBLIC_SUPABASE_ANON_KEY`: **Present** (length 46).
  - `NEXT_PUBLIC_API_BASE_URL`: **Present** (length 28).

### 3.2 Configuration Alignment & Live Status
- **JWT Signing Alignment**: `docs/configuration.md` states `SUPABASE_JWT_SECRET` may remain empty when the Supabase project uses asymmetric JWT signing (`RS256`/`ES256` verified via JWKS in `backend/app/core/security.py`). **However**, if the Supabase project issues legacy `HS256` tokens while `SUPABASE_JWT_SECRET` is empty, `verify_supabase_jwt` will reject every request with HTTP `503 ("Supabase JWT verification is not configured")`.
- **Database, Auth & Storage Live State**: **Not yet verified** (live network connections, migrations, `verify-staging.sql`, Auth redirect URLs, email confirmation setting, and bucket creation were intentionally withheld in Phase 6.1).
- **Backup Script Target**: `database/backup-staging.ps1` validates `service=clientmind_staging` against staging identifier `pekzbvylferbhtnpaysu`. Confirm the configured `SUPABASE_URL` targets the same intended project before executing backups or migrations.

---

## 4. Migration Safety Findings

| Migration | Scope | Dependencies | Safety & Idempotency Assessment |
|---|---|---|---|
| `0001_initial_schema.sql` | `pgcrypto`, 12 tables, composite FKs, indexes, `updated_at` triggers | PostgreSQL `pgcrypto` extension | Safe; uses `CREATE TABLE IF NOT EXISTS`, `CREATE INDEX IF NOT EXISTS`, and `DROP TRIGGER IF EXISTS` before recreate. |
| `0002_rls_policies.sql` | `auth.users` sync trigger, 4 `SECURITY DEFINER` helpers, RLS enablement, 23 policies | Supabase `auth.users` + `0001` | Safe; uses `CREATE OR REPLACE FUNCTION`, `DROP TRIGGER IF EXISTS`, `DROP POLICY IF EXISTS` before recreate. `SECURITY DEFINER` helpers fix `SET search_path = ''`. |
| `0003_activity.sql` | `client-documents` bucket, write `REVOKE` on 5 tables, `approve_client_document` RPC | Supabase `storage.buckets` + `0001`–`0002` | **Fails closed** if an existing `client-documents` bucket mismatches `public=false`, `file_size_limit=5000000`, or the 3 MIME types. **Alters grants** by revoking `INSERT`/`UPDATE`/`DELETE` from `anon`/`authenticated` on `documents`, `interactions`, `commitments`, `ai_sessions`, `memory_audit`. |
| `0004_document_identity.sql` | Nullable `file_sha256`, hex check, partial unique index `documents_per_client_sha256`, 2 indexes | `0001` + `0003` | Safe on clean or non-duplicate data; `WHERE file_sha256 IS NOT NULL` prevents existing null rows from colliding. |

### Key Migration Warnings
1. **Do NOT run `database/schema.sql`**: It uses `psql`-only `\i` meta-commands (invalid in the Supabase Web SQL Editor) and omits `0003_activity.sql` and `0004_document_identity.sql`.
2. **Strict Sequential Execution**: Migrations must execute in exact order `0001` → `0002` → `0003` → `0004`.
3. **Zero Table-Drop / Truncate Statements**: None of `0001`–`0004` drop tables or truncate data.
4. **Storage Isolation**: `0003` creates `client-documents` with `public = false` and defines no `storage.objects` policies for `anon` or `authenticated` — direct browser downloads/uploads to Storage are denied by default; all object operations must flow through the FastAPI backend (`service_role`).

### Safe Execution Plan (For Phase 6.2)
1. Confirm target project alignment between `backend/.env` (`SUPABASE_URL`) and `database/backup-staging.ps1`.
2. If the target database contains existing data, run `database/backup-staging.ps1` to an external private directory first.
3. Verify no pre-existing conflicting `client-documents` bucket exists in Supabase Storage.
4. Execute `0001`, `0002`, `0003`, and `0004` sequentially in the Supabase SQL Editor (or `psql`).
5. Run `database/verify-staging.sql` (read-only) and verify it returns **0 rows** (confirming all 12 RLS tables, 17 indexes, 7 functions, 23 policies, 12 triggers, `documents.file_sha256`, and `client-documents` bucket).

---

## 5. Security Risks

| Severity | Finding | Details & Impact | Required Mitigation |
|---|---|---|---|
| **High** | Empty `SUPABASE_JWT_SECRET` vs `HS256` fallback (`backend/.env`, `security.py:56-61`) | If the Supabase project issues legacy `HS256` JWTs, all authenticated FastAPI endpoints will return `503`. | Verify Supabase project Auth uses asymmetric JWKS (`ES256`/`RS256`), or configure `SUPABASE_JWT_SECRET` in `backend/.env` only. |
| **High** | `sign_out` uses `_anon` client for `.auth.admin` (`supabase_client.py:128`) | `self._anon.auth.admin.sign_out(...)` calls an Admin Auth API with the `anon`/publishable key; likely fails with `502` and leaves session revocation incomplete. | Update `SupabaseAuthGateway.sign_out` to use the `service_role` client (or documented user sign-out pattern) and test against live Supabase. |
| **Medium** | Direct `businesses` INSERT RLS policy (`0002_rls_policies.sql:192-194`) | `businesses_insert_authenticated` permits authenticated users to insert into `businesses` with `created_by = auth.uid()`, whereas `business_members` only permits existing owners (`has_business_role`). Direct PostgREST inserts could create orphan `businesses` rows without an owner membership. | Keep business creation strictly on FastAPI (`POST /api/v1/auth/register` or `POST /api/v1/businesses`), or remove/restrict direct client `INSERT` on `businesses` in a future migration. |
| **Medium** | `localStorage` JWT persistence (`frontend/src/lib/auth-client.ts`) | Storing `clientmind_access_token` in `localStorage` exposes bearer tokens to XSS and breaks SSR cookie auth checks and automatic JWT refresh. | Replace static `localStorage` token storage with `@supabase/ssr` session cookies / `supabase.auth.getSession()` token retrieval. |
| **Medium** | Client-role scope on `activity.py` routes (`backend/app/api/v1/activity.py`) | Client portal constraints (`is_shared_with_client`, `redact_client_for_role`, non-internal commitments/documents) must be audited route-by-route in `activity.py` before enabling live `client` role accounts. | Audit and write integration tests for `client` role on every `/clients/{id}/*` route in `activity.py` before Phase 6 portal cutover. |
| **Low / Verified** | Service-role & provider key isolation | `SUPABASE_SERVICE_ROLE_KEY`, `HINDSIGHT_API_KEY`, and `GROQ_API_KEY` exist only in `backend/.env`; `frontend/src/lib/env.ts` only reads `NEXT_PUBLIC_*`. | Preserve strict separation during frontend integration; never pass service keys to client code or logs. |
| **Low / Verified** | Employee & Hindsight isolation | `deps.py`, `supabase_client.py`, and `hindsight_service.py` verify active membership, client assignment, and `biz_{business_id}` bank scoping before DB or Hindsight calls, logging attempts in `memory_audit`. | Retain FastAPI-side authorization checks and add live multi-tenant staging smoke tests with owner, assigned employee, unassigned employee, and client accounts. |

---

## 6. Authentication Integration Plan (Preserving Current Frontend UI)

1. **Session & Client Architecture (`@supabase/ssr` + FastAPI)**:
   - Keep the existing App Router layout, visual design system, and `AppShell` navigation intact.
   - Use `createSupabaseBrowserClient()` (`frontend/src/lib/supabase/client.ts`) for browser auth state (`onAuthStateChange`, token refresh, `getSession()`) and `createSupabaseServerClient()` (`frontend/src/lib/supabase/server.ts`) in Next.js middleware/server helpers.
   - Update `frontend/src/lib/auth-client.ts` (or a new API client wrapper) so `apiRequest()` dynamically resolves `session.access_token` from `supabase.auth.getSession()` instead of static `localStorage` tokens, keeping `X-Business-Id` for active workspace selection.
2. **Protected Routes (`frontend/src/middleware.ts`)**:
   - Add Next.js middleware using `@supabase/ssr` to refresh session cookies and redirect unauthenticated users accessing workspace routes (`/`, `/clients*`, `/interactions`, `/documents`, `/assistant`, `/memory`, `/commitments`, `/team`, `/portal`, `/settings`) to `/login`, while keeping `/login`, `/register`, `/forgot-password`, and `/auth/*` public.
3. **Auth Screens Integration**:
   - **Login (`/login`)**: Preserve the form and visual layout; replace mock `team` lookup with `supabase.auth.signInWithPassword({ email, password })` (or `POST /api/v1/auth/login` followed by `supabase.auth.setSession`), then call `GET /api/v1/auth/me` to hydrate `user`, `active_workspace`, and `memberships`. Remove demo-password/local-only copy once live mode is active (or gate behind an explicit dev flag).
   - **Registration & Workspace Onboarding (`/register`)**: Submit to `POST /api/v1/auth/register` so FastAPI creates the Supabase Auth user, provisions `businesses` + `owner` membership, and initializes the Hindsight `biz_{business_id}` memory bank. If `requires_email_confirmation` is `true`, show a verification notice; otherwise call `supabase.auth.setSession({ access_token, refresh_token })` and navigate to `/`.
   - **Password Recovery (`/forgot-password` + new `/auth/reset-password`)**: Call `POST /api/v1/auth/password-recovery` with `redirect_to` pointing to `/auth/reset-password`, and implement password update via `supabase.auth.updateUser({ password })`.
   - **Logout (`TopBar` / `Settings`)**: Replace/augment the demo persona switcher with authenticated user badge, workspace switcher (using `memberships` from `/auth/me` and `X-Business-Id`), and Sign Out calling `POST /api/v1/auth/logout` + `supabase.auth.signOut()`.
4. **Role-Based Access & Onboarding States**:
   - **Authenticated user with 0 memberships**: Present workspace creation (`POST /api/v1/businesses`) or invitation acceptance (`POST /api/v1/businesses/invitations/accept`).
   - **Owner**: Full access to all workspace views and Team management (`members`, `invitations`, `assignments`, `status`).
   - **Employee**: Populated solely from `GET /api/v1/clients` (backend-enforced `client_assignments`); hide owner-only controls (`Team` edits, member suspension).
   - **Client Portal**: Route `role === "client"` strictly to `/portal`, fetching only their linked client record (`redact_client_for_role`) and `is_shared_with_client` activity.

---

## 7. Exact Prerequisites Before Execution

1. **Confirm Target Supabase Project**: Verify `SUPABASE_URL` in `backend/.env` and `frontend/.env.local` points to the staging project and aligns with `database/backup-staging.ps1` (`pekzbvylferbhtnpaysu` if using the preconfigured check).
2. **Verify Supabase JWT Signing Configuration**: In Supabase Dashboard → Project Settings → JWT Keys, confirm asymmetric signing (`ES256`/`RS256` JWKS) is active, **or** set `SUPABASE_JWT_SECRET` in `backend/.env` if legacy `HS256` is used.
3. **Configure Supabase Auth Settings**: Add `http://localhost:3000/**` (and target staging/production callback URLs) under Authentication → URL Configuration → Redirect URLs; verify email confirmation settings for test accounts.
4. **Check Storage Bucket Cleanliness**: Confirm `storage.buckets` does not contain a conflicting `client-documents` bucket prior to `0003_activity.sql`.
5. **Back Up Target Database (if non-empty)**: Run `database/backup-staging.ps1` from a workstation with PostgreSQL client tools and `clientmind_staging` service configured.
6. **Execute Migrations `0001`–`0004` & Run `verify-staging.sql`**: Confirm all checks in `database/verify-staging.sql` return 0 discrepancy rows.
7. **Fix Backend `sign_out` Client Mismatch**: Resolve `self._anon.auth.admin.sign_out` in `backend/app/database/supabase_client.py` and re-run backend tests.
8. **Verify Backend Readiness & Synthetic Auth**: Run FastAPI locally, verify `GET /api/v1/health/ready` reports `status: "ready"`, and execute an end-to-end register/login/`/auth/me` + cross-role isolation check with synthetic test users.

---

## 8. Recommended Next Implementation Step

Proceed to **Phase 6.2 — Supabase Migration Execution, Backend Auth Fix & Staging Verification** before modifying any frontend pages:

1. Verify the staging Supabase project's JWT signing algorithm (JWKS vs `HS256`) and Auth redirect URLs.
2. Apply `0001_initial_schema.sql` → `0002_rls_policies.sql` → `0003_activity.sql` → `0004_document_identity.sql` in order in Supabase SQL Editor and confirm `database/verify-staging.sql` returns 0 rows.
3. Fix `SupabaseAuthGateway.sign_out` in `backend/app/database/supabase_client.py` (and verify `client`-role scoping in `activity.py`), run backend `pytest`, and validate register/login/logout/`/auth/me`, storage upload, and multi-tenant isolation using synthetic test accounts against the live staging Supabase instance.
4. Only after Phase 6.2 passes, begin **Phase 6.3** to wire Next.js `@supabase/ssr` middleware, auth pages, and live FastAPI data hooks into the frontend.
