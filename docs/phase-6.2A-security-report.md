# ClientMind AI — Phase 6.2A: Backend Authentication & Security Hardening Report

**Scope & Execution Mode:** Backend authentication/security hardening and offline verification only. No SQL migrations were executed, Supabase database/Storage was not modified, `.env*` files were untouched, existing frontend files were preserved, and no live external services (Supabase, Groq, Hindsight) were called. Live integration with Supabase remains unverified until staging migrations and live tests run.

---

## 1. Changes Made

### 1.1 Fixed Supabase Session Revocation (`backend/app/database/supabase_client.py`)
- Updated `SupabaseAuthGateway.__init__` to initialize both:
  - `self._anon` via `_new_anon_client(settings.SUPABASE_URL, settings.SUPABASE_ANON_KEY)` for public user auth flows (`sign_up`, `sign_in_with_password`, `send_password_recovery`).
  - `self._admin` via `_cached_admin_client(settings.SUPABASE_URL, settings.SUPABASE_SERVICE_ROLE_KEY)` for administrative auth calls (`auth.admin.sign_out`).
- Updated `SupabaseAuthGateway.sign_out(access_token: str)`:
  - Rejects blank/whitespace tokens with HTTP `401` (`"Invalid or expired session"`).
  - Calls `self._admin.auth.admin.sign_out(access_token, scope="local")` instead of `self._anon.auth.admin.sign_out(...)`.
  - Maps `AuthInvalidJwtError`, `AuthSessionMissingError`, and `AuthApiError` session/token errors (`401`, `404`, `403` when `code != "not_admin"`, or codes `session_not_found`, `bad_jwt`, `invalid_jwt`, `no_authorization`, `user_not_found`) to HTTP `401` (`"Invalid or expired session"`).
  - Maps upstream outages, `5xx` errors, and `code == "not_admin"` to HTTP `502` (`"Supabase session revocation failed"`).

### 1.2 Hardened JWT Verification & JWKS Caching (`backend/app/core/security.py`)
- Added `@lru_cache(maxsize=8) def _get_jwk_client(jwks_url: str) -> PyJWKClient` configured with `cache_keys=True`, `max_cached_keys=16`, `cache_jwk_set=True`, `lifespan=300`, and `timeout=10`. Previously, `PyJWKClient(jwks_url)` was instantiated per request, bypassing JWKS caching and causing a synchronous network fetch on every asymmetric JWT validation.
- Narrowed HMAC algorithm matching from `alg.startswith("HS")` to exact allowlist `HS_ALGORITHMS = frozenset({"HS256", "HS384", "HS512"})` and kept `ASYMMETRIC_ALGORITHMS = frozenset({"RS256", "ES256"})`. Unsigned (`"alg": "none"`) and unsupported algorithms (e.g. `"PS256"`, `"HS999"`) are immediately rejected with HTTP `401`.
- Added explicit exception handling for PyJWT JWKS errors (`PyJWKClientConnectionError` and `PyJWKClientError` inherit from `PyJWTError`, not `InvalidTokenError`, in PyJWT 2.15.1):
  - `PyJWKClientConnectionError` → HTTP `503` (`"Unable to verify authentication signing keys"`).
  - `PyJWKClientError` (e.g., unknown `kid`) → HTTP `401` (`"Invalid authentication token signing key"`).
- Signature verification, `audience="authenticated"`, and `options={"require": ["exp", "sub", "aud"]}` remain strictly enforced.

### 1.3 Added Offline Security & Isolation Tests (`backend/tests/test_security_hardening.py`)
- Added comprehensive offline unit and integration tests covering:
  - `SupabaseAuthGateway.sign_out` & `POST /api/v1/auth/logout` (successful logout, distinct `_anon` vs `_admin` usage, upstream failure `502`, invalid/expired/revoked session `401`).
  - `verify_supabase_jwt` (`ES256`, `RS256`, `HS256`, `PyJWKClient` JWKS caching across requests, expired tokens, invalid signatures, `"alg": "none"` unsigned tokens, unsupported algorithms, unknown `kid`, JWKS connection outage, missing signing configuration).
  - End-to-end tenant and role isolation matrix across businesses, clients, interactions, documents, approvals, commitments, `/ask`, Hindsight memory operations (`retain`, `recall`, `reflect`, `/clients/{id}/memories`, `/audit`), invitations, and team assignments.

---

## 2. Security Issues Found

1. **High — `sign_out` Called Admin API on Anon Client (`backend/app/database/supabase_client.py`)**
   - `SupabaseAuthGateway.sign_out` previously invoked `self._anon.auth.admin.sign_out(...)` using `SUPABASE_ANON_KEY`, and mapped all failures (including `401`/`404` invalid/expired sessions) to HTTP `502`. **Fixed in Phase 6.2A.**
2. **High — Uncached JWKS Client & Unhandled `PyJWKClientError` (`backend/app/core/security.py`)**
   - Re-creating `PyJWKClient(jwks_url)` per request disabled JWK set caching (`lifespan=300`), and `PyJWKClientError` / `PyJWKClientConnectionError` were not caught by `except (InvalidTokenError, ValueError)`, causing unknown `kid` headers or JWKS outages to raise unhandled `500` errors instead of `401` / `503`. **Fixed in Phase 6.2A.**
3. **Medium — Direct Authenticated Insert Risk on `public.businesses` (`database/migrations/0002_rls_policies.sql:191-194`)**
   - `businesses_insert_authenticated` allows any authenticated Supabase user (including employees or portal clients) to `INSERT` directly into `public.businesses` via PostgREST `WITH CHECK (created_by = auth.uid())`.
   - Meanwhile, `business_members_manage_owner` (`0002_rls_policies.sql:211-215`) requires `public.has_business_role(business_id, ARRAY['owner'])`, so the caller cannot create an owner membership row directly via PostgREST, and `businesses` (`0001_initial_schema.sql:28-38`) enforces `UNIQUE` constraints on both `slug` and `hindsight_bank_id` with no check enforcing `hindsight_bank_id = 'biz_' || id`.
   - **Impact**: Direct PostgREST inserts bypass FastAPI onboarding (owner `business_members` creation, deterministic `biz_{business_id}` naming, Hindsight bank provisioning, and `memory_audit`), creating orphaned `businesses` rows and allowing a malicious authenticated user to reserve colliding `slug` or `hindsight_bank_id` values.
   - **Recommended Secure Solution (Future Migration Before Rollout)**: Align `public.businesses` with `0003_activity.sql` by revoking direct `INSERT, UPDATE, DELETE` on `public.businesses` (and `business_members`, `business_invitations`, `client_assignments`) from `anon` and `authenticated`, and dropping `businesses_insert_authenticated` (`DROP POLICY IF EXISTS businesses_insert_authenticated ON public.businesses;`) in a new migration (e.g., `0005_harden_businesses_rls.sql`), keeping business creation strictly behind FastAPI (`POST /api/v1/auth/register` and `POST /api/v1/businesses` via `service_role`). *(If direct PostgREST workspace creation is ever needed later, expose an atomic `SECURITY DEFINER` RPC with `SET search_path = ''` that derives `hindsight_bank_id` server-side and inserts both `businesses` and owner `business_members` in one transaction.)*
4. **Informational — Verified Tenant & Role Isolation Across API Endpoints**
   - Code review + offline testing confirmed that `get_workspace_context`, `require_roles`, `authorize_client_access`, `Scope` in `activity.py`, `SupabaseWorkspaceRepository`, and `MemoryService` strictly scope all queries/operations by `ctx.business_id`, client assignment (`client_assignments`), portal redaction (`redact_client_for_role`, `is_shared_with_client`, `portal_visible:true` tag + `tags_match="all_strict"`), and Hindsight bank ID (`biz_{business_id}`).
   - Suspended memberships (`.eq("status", "active")` in `list_user_memberships`) and soft-deleted clients (`.is_("deleted_at", "null")`) are excluded on every request.

---

## 3. Requirements for Missing APIs (Documented Only)

No new feature endpoints were implemented in Phase 6.2A. Before full backend/frontend cutover, the following five missing backend API groups are required:

1. **Dashboard Overview (`GET /api/v1/dashboard/overview`)**
   - Aggregate tenant-scoped KPIs across permitted clients for the active `WorkspaceContext`: total active clients, total interactions, pending/overdue commitments, upcoming follow-ups, recent client activity, and recent Hindsight `memory_audit` counts.
   - Enforce strict role scoping: owners aggregate across all business clients; employees aggregate only across `client_assignments`; portal `client` role denied (`403`) or restricted to their own shared summary.
2. **Client Deletion (`DELETE /api/v1/clients/{client_id}`)**
   - Restrict to `require_roles("owner")` (`0002_rls_policies.sql` grants delete to owners only).
   - Perform retention-compliant soft deletion (`deleted_at = now()`) or controlled purge inside `ctx.business_id`, revoke pending invitations/assignments, record a `memory_audit` `"delete"` entry, and optionally handle Hindsight retention/cleanup per retention policy.
3. **Commitment Approval (`POST /api/v1/clients/{client_id}/commitments/{commitment_id}/approve` or approval transition)**
   - Currently `PATCH /api/v1/clients/{client_id}/commitments/{item}` filters `.eq("requires_approval", False)` (`activity.py:172`), blocking updates to commitments with `requires_approval = True`.
   - Require an explicit approval endpoint (`owner` or authorized staff per policy) that verifies `business_id` + `client_id`, transitions `status` from `awaiting_approval` to `approved` (or `cancelled`), sets `approved_by = ctx.user_id` and `approved_at = now()` (`0001_initial_schema.sql:161-165`), and requires human sign-off before external communications.
4. **Invitation Listing & Revocation (`GET /api/v1/businesses/current/invitations`, `DELETE` or `POST .../revoke`)**
   - Allow `require_roles("owner")` to list business invitations (explicitly omitting `token_hash` and plaintext tokens), filter by status (`pending`, `accepted`, `revoked`, `expired`), and revoke pending invitations (`status = 'revoked'`).
5. **Notifications (`GET /api/v1/notifications`, `PATCH /api/v1/notifications/{id}/read`, `POST /api/v1/notifications/read-all`)**
   - Expose user- and business-scoped reads/read-state updates matching `public.notifications` (`business_id`, `user_id`, `type IN ('info', 'commitment', 'approval', 'memory', 'invite')`, `is_read`, `read_at`) and emit alerts on commitment deadlines, approval requests, invitations, and memory delivery failures.

---

## 4. Tests Executed & Results

**Command executed (safe offline suite, zero live calls):**
```powershell
cd backend; .\.venv\Scripts\python.exe -m pytest -v
```

**Result:** **49 passed, 0 failed, 0 skipped** in `5.87s` (1 third-party Starlette/httpx deprecation warning).

| Test Suite | Cases | Result | Coverage Summary |
|---|---:|---|---|
| `tests/test_activity.py` | 14 | **14 PASSED** | Document extraction/validation (TXT/DOCX/PDF limits), portal filtering, activity & document approval flows, failed Hindsight delivery retry, untrusted field rejection. |
| `tests/test_auth_and_rbac.py` | 5 | **5 PASSED** | Missing/invalid/expired JWTs, owner registration/login/me, employee assigned vs unassigned RBAC, client redaction, cross-business isolation. |
| `tests/test_continuity.py` | 1 | **1 PASSED** | Full offline client activity continuity (duplicate upload 409, approval, interactions, LocalModel `/ask`, pagination). |
| `tests/test_health.py` | 2 | **2 PASSED** | `/api/v1/health` and `/api/v1/health/ready` safe configuration reporting. |
| `tests/test_memory.py` | 5 | **5 PASSED** | Bank provisioning audit, retain/recall/reflect preference evolution, employee/client tag permissions, cross-business memory denial, Hindsight `502` failure audit. |
| `tests/test_migrations.py` | 4 | **4 PASSED** | SQL contract assertions for `0001`–`0004` tables, RLS, private bucket settings, and `approve_client_document`. |
| `tests/test_security_hardening.py` | 16 | **16 PASSED** | `SupabaseAuthGateway.sign_out` admin client usage, `401`/`502` mapping, `/auth/logout` endpoint, `ES256`/`RS256`/`HS256`, JWKS caching (`1` fetch across multiple calls), unsigned/unsupported algs, missing config, and 6-role/tenant isolation matrix across all endpoints. |
| `tests/test_staging_config.py` | 2 | **2 PASSED** | Secret redaction in logs and installed `hindsight-client` SDK method contract check. |

---

## 5. Remaining Risks

1. **Live Supabase Behavior Unverified**: All Phase 6.2A tests ran offline with mocked/in-memory Supabase clients. Live Supabase `auth.admin.sign_out(jwt, scope="local")` behavior with the configured `sb_publishable_` / `sb_secret_` keys, JWKS endpoint latency/format, and PostgreSQL RLS enforcement (`0001`–`0004`) have not yet been tested.
2. **Legacy Direct-DB Coupling (`repo._db`)**: `businesses.py:set_member_state` (`PATCH /api/v1/businesses/current/members/{user_id}`) and `activity.py` access `repo._db` directly rather than `WorkspaceRepository` interface methods.
3. **Empty `SUPABASE_JWT_SECRET` in `backend/.env`**: Remains dependent on the staging Supabase project issuing asymmetric (`ES256`/`RS256`) JWTs via JWKS rather than legacy `HS256`.
4. **Synchronous Upload & Missing API Endpoints**: Missing API endpoints listed in Section 3 (especially commitment approval and client deletion) remain unimplemented.

---

## 6. Recommendations Before Database Migrations

1. **Add Migration `0005_harden_businesses_rls.sql` (or harden before rollout)**: Drop `businesses_insert_authenticated` and revoke `INSERT, UPDATE, DELETE` on `public.businesses`, `public.business_members`, `public.business_invitations`, and `public.client_assignments` from `anon` and `authenticated` so no client SDK call can bypass FastAPI business provisioning or insert colliding `hindsight_bank_id`/`slug` rows.
2. **Verify Staging Supabase Auth Signing Mode**: Confirm in Supabase Dashboard that JWT signing uses `ES256`/`RS256` JWKS (matching empty `SUPABASE_JWT_SECRET`) or populate `SUPABASE_JWT_SECRET` for `HS256`.
3. **Execute Migrations in Order & Verify**: Run `0001` → `0002` → `0003` → `0004` (plus any `0005` hardening migration) sequentially—never `database/schema.sql`—and verify `database/verify-staging.sql` returns 0 rows.
4. **Run Live Smoke Verification (Phase 6.2B / Staging Verification)**: Once migrations are applied, run a controlled staging verification for `register`, `login`, `logout`, `me`, JWKS verification, `client-documents` storage upload, and multi-tenant role tests before connecting the Next.js frontend.
