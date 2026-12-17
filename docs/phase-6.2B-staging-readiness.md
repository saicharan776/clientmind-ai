# ClientMind AI — Phase 6.2B: Supabase Staging & Backup Readiness Report

**Status:** Preparation & read-only live staging inspection complete. No SQL migrations were executed, the Supabase database and Storage were not modified, `.env*` files were untouched, JWT settings were unchanged, Groq and Hindsight were not called, and no deployments were performed.

---

## 1. Project Identity Verification

Verified from `backend/.env`, `frontend/.env.local`, `backend/staging_config.py`, and `database/backup-staging.ps1` without printing API keys, passwords, or connection strings:

| Check | Result |
|---|---|
| Backend `APP_ENV` | `staging` |
| Backend `SUPABASE_URL` format | Valid HTTPS (`https://pekzbvylferbhtnpaysu.supabase.co`) |
| Frontend `NEXT_PUBLIC_SUPABASE_URL` format | Valid HTTPS (`https://pekzbvylferbhtnpaysu.supabase.co`) |
| Frontend/Backend project reference match | **Match** (`pekzbvylferbhtnpaysu`) |
| Matches `database/backup-staging.ps1` staging guard | **Match** (`pekzbvylferbhtnpaysu`) |
| Frontend `NEXT_PUBLIC_API_BASE_URL` | `http://localhost:8000/api/v1` (local staging dev) |
| Production project accidentally configured | **No** (`APP_ENV=staging` + staging project ref verified) |
| `backend/staging_config.py` validation | **5/5 checks OK** (`Supabase public fields match`, `Supabase server settings present`, `Hindsight settings present`, `Groq settings present`, `API prefix matches`) |

---

## 2. Database, Auth & Storage State (Live Read-Only Inspection)

Executed read-only HTTP checks against `https://pekzbvylferbhtnpaysu.supabase.co` from the normal Windows execution environment (`BypassSandbox: true`):

| Resource Checked | Observed Result | Interpretation |
|---|---|---|
| Application tables (`users`, `businesses`, `business_members`, `clients`, `client_assignments`, `business_invitations`, `interactions`, `documents`, `commitments`, `ai_sessions`, `memory_audit`, `notifications`) | All 12 returned `PGRST205: Not Found` | **No application tables exist** |
| PostgREST OpenAPI root (`GET /rest/v1/`) | `200 OK`; exposed paths: `['/']` | `public` schema has no exposed tables or RPCs (e.g., `approve_client_document` absent) |
| Supabase Auth users (`auth.admin.list_users`) | `Auth users count: 0` | **0 users exist** |
| Public Auth flags (`GET /auth/v1/settings`) | `disable_signup: False`, `mailer_autoconfirm: False`, `phone_autoconfirm: False` | Email confirmation is enabled (`mailer_autoconfirm: False`); self-signup is open |
| Storage buckets (`storage.list_buckets`) | `[]` | **0 buckets exist** (`client-documents` not yet created) |
| Business records | `businesses` table absent (`PGRST205`) | **0 business records exist** |
| Previous migration history | Inferred **unapplied** for `0001`–`0004` (`supabase_migrations` is not exposed over PostgREST; none of the `0001`–`0004` objects exist) | Clean uninitialized baseline |

---

## 3. Backup Status & Evaluation

### 3.1 Baseline Established
- Because live inspection confirmed **0 Auth users, 0 storage buckets, and no `public` application tables or data**, there is currently **zero user/tenant data to lose**. This establishes a verified empty pre-migration baseline.

### 3.2 Evaluation of Backup Options
*(Note: The Supabase project's exact billing plan tier is not exposed via the Auth/PostgREST/Storage APIs used in this check; confirm plan tier in the Supabase Dashboard before relying on automated backups.)*

| Backup Option | Availability & Assessment | Role in Staging & Production |
|---|---|---|
| **Supabase Dashboard Backups / PITR** | Pro+ plans include automated daily backups (and optional PITR); Free plans do not include automated daily backups or PITR. | Verify plan tier in Dashboard → Database → Backups; do not assume automated backups on Free tier. |
| **PostgreSQL `pg_dump` (`database/backup-staging.ps1`)** | **Tooling currently unavailable on this workstation**: `psql`, `pg_dump`, and `pg_restore` are not in Windows `PATH` (`psql: False, pg_dump: False, pg_restore: False`), and no `clientmind_staging` PostgreSQL service profile / `~/.pgpass` is verified here. Direct `db.<ref>.supabase.co:5432` also requires IPv6 connectivity unless using the Supavisor Session Pooler host. | Required before any **future** schema migration once staging holds data: run `pg_dump -Fc` + `pg_restore --list` + SHA-256 verification into a private directory **outside** the repository, plus separate Storage object backup. |
| **Manual SQL / CSV Export (Supabase Dashboard)** | Available via Supabase Dashboard Table Editor / SQL Editor for ad-hoc row exports. | Useful only for small synthetic data exports; does not capture full schema, triggers, RLS, `auth`, or Storage binaries like `pg_dump -Fc`. |

### 3.3 Recovery & Restoration Policy
- **Before `0001`–`0004` on empty baseline**: No pre-migration data backup is required because the project is verified empty. If a migration fails mid-way, fix the SQL and re-run or clean up in Supabase SQL Editor.
- **Once staging contains any test/user data (before `0005` or later changes)**: Require a verified custom-format `pg_dump` archive (`pg_restore --list` + SHA-256) and separate Storage copy stored outside `d:\ClientMind AI`, and test restore into a scratch DB before applying destructive or schema-altering migrations.

---

## 4. JWT Signing Mode

Verified directly against `GET https://pekzbvylferbhtnpaysu.supabase.co/auth/v1/.well-known/jwks.json`:
- **HTTP Status**: `200 OK`
- **Key Count**: `1`
- **Active Signing Key Metadata**: `{'kty': 'EC', 'alg': 'ES256', 'crv': 'P-256', 'use': 'sig', 'has_kid': True}`
- **Conclusion**:
  - The staging Supabase project actively uses asymmetric **`ES256`** (ECDSA P-256) JWT signing with JWKS (`RS256` and `HS256` are not active on JWKS).
  - `backend/app/core/security.py` natively supports `ES256` via cached `PyJWKClient` (`_get_jwk_client`) without needing `SUPABASE_JWT_SECRET`, so **FastAPI can verify tokens issued by this staging project with no JWT configuration changes required**.

---

## 5. Network Connectivity Diagnosis

Tested both inside the agent sandbox and in the normal Windows execution environment (`BypassSandbox: true`):

| Environment & Layer | Observed Result | Diagnosis |
|---|---|---|
| **Sandbox (`BypassSandbox: false`)** — DNS/HTTPS | `socket.gaierror: [Errno 11001] getaddrinfo failed` | Expected sandbox network restriction; **not** a host Windows connectivity issue. |
| **Normal Windows (`BypassSandbox: true`)** — DNS | `pekzbvylferbhtnpaysu.supabase.co` resolved to `172.64.149.246`, `104.18.38.10` | **DNS OK** |
| **Normal Windows (`BypassSandbox: true`)** — TLS | Handshake succeeded with **`TLSv1.3`** on port `443` | **TLS OK** |
| **Normal Windows (`BypassSandbox: true`)** — Network / HTTPS | `/auth/v1/.well-known/jwks.json` (`200`), `/auth/v1/settings` (`200`) | **No Windows network restriction** |
| **Normal Windows (`BypassSandbox: true`)** — Auth / REST / Storage | `auth.admin.list_users` (`200`), `storage.list_buckets` (`200`), `/rest/v1/` (`200` with `service_role`) | **API authentication OK** |
| **Direct PostgreSQL Wire (`psql` / port `5432`)** | **Not tested** (`psql`/`pg_dump`/`pg_restore` absent from `PATH`; DB password not stored in `.env`) | Local Postgres client tools unavailable; migrations can still be applied cleanly via Supabase Dashboard SQL Editor, or via `psql` after installing PostgreSQL client tools and checking IPv4/Supavisor pooler vs IPv6 direct host. |

---

## 6. Migration Review (`0001`–`0004`) & Proposed `0005_harden_businesses_rls.sql`

### 6.1 Sequence `0001`–`0004` Review
- `database/migrations/0001_initial_schema.sql`: Safe on empty baseline; enables `pgcrypto`, creates all 12 tables, composite FKs `(client_id, business_id)`, indexes, and `updated_at` triggers.
- `database/migrations/0002_rls_policies.sql`: Safe after `0001`; attaches `on_auth_user_created` trigger on `auth.users`, installs 4 `SECURITY DEFINER` helpers (`SET search_path = ''`), enables RLS on all 12 tables, and creates 23 policies.
- `database/migrations/0003_activity.sql`: Safe after `0002`; creates private `client-documents` bucket (`public = false`, 5 MB limit, PDF/DOCX/TXT MIME allowlist — confirmed no conflicting bucket exists currently), revokes `INSERT`/`UPDATE`/`DELETE` on `documents`, `interactions`, `commitments`, `ai_sessions`, `memory_audit` from `anon`/`authenticated`, and creates `approve_client_document(...)` (`service_role` only).
- `database/migrations/0004_document_identity.sql`: Safe after `0003`; adds `file_sha256` column, hex check, partial unique index `documents_per_client_sha256`, `idx_ai_sessions_history`, and `idx_commitments_upcoming`.
- **Important**: Do **not** run `database/schema.sql` in Supabase SQL Editor (`\i` meta-commands are `psql`-only and omit `0003`–`0004`).

### 6.2 Proposed RLS Correction (`database/migrations/0005_harden_businesses_rls.sql`)
- Security review confirmed `businesses_insert_authenticated` (`0002_rls_policies.sql:191-194`) permits direct authenticated PostgREST `INSERT` into `public.businesses` without creating an owner `business_members` row or provisioning the Hindsight `biz_{business_id}` bank, and risks `slug`/`hindsight_bank_id` collisions.
- **Prepared unapplied migration file**: [0005_harden_businesses_rls.sql](file:///d:/ClientMind%20AI/database/migrations/0005_harden_businesses_rls.sql):
  - Drops `businesses_insert_authenticated` (`DROP POLICY IF EXISTS businesses_insert_authenticated ON public.businesses;`).
  - Revokes direct `INSERT, UPDATE, DELETE` on `public.businesses`, `public.business_members`, `public.business_invitations`, and `public.client_assignments` from `anon` and `authenticated`, keeping all existing `SELECT` RLS policies intact and routing all mutations through FastAPI (`service_role`).
- **Verification note**: `database/verify-staging.sql` expects **23** policies after `0001`–`0004`. Run `database/verify-staging.sql` immediately after `0004` (expect 0 discrepancy rows); after applying `0005`, the `public` RLS policy count drops cleanly from 23 to **22**.

---

## 7. Remaining Blockers

1. **Migrations Not Yet Applied**: Staging schema (`0001`–`0005`) and `client-documents` Storage bucket are not created yet (by rule, postponed to migration execution phase).
2. **PostgreSQL CLI Tools Missing Locally**: `psql`, `pg_dump`, and `pg_restore` are not installed on this Windows machine; `database/backup-staging.ps1` cannot run locally until PostgreSQL client tools and a `~/.pgpass` + `clientmind_staging` service profile are configured.
3. **Email Confirmation Behavior (`mailer_autoconfirm: False`)**: Because email confirmation is enabled on the staging Auth project, automated staging tests registering new users via `/api/v1/auth/register` will receive `requires_email_confirmation=true` unless emails are confirmed (e.g., via inbox link or test-only admin confirmation helper) or Staging Auth SMTP/Redirect URLs (`http://localhost:3000/**`) are verified.
4. **Offline-Only FastAPI Check So Far**: Existing `49/49` backend tests used offline mocks; live ES256 JWKS verification, `service_role` DB queries, `approve_client_document` RPC, `auth.admin.sign_out`, and `client-documents` upload/download remain to be smoke-tested after migrations run.

---

## 8. Exact Next Steps

1. **Configure Supabase Dashboard Auth URLs**: In Supabase Dashboard → Authentication → URL Configuration, ensure `http://localhost:3000/**` is added to Redirect URLs (and confirm SMTP/email confirmation behavior for test users).
2. **Execute Migrations `0001`–`0004` in Supabase SQL Editor**:
   - Paste and run `0001_initial_schema.sql`, then `0002_rls_policies.sql`, then `0003_activity.sql`, then `0004_document_identity.sql` sequentially.
   - Run `database/verify-staging.sql` and confirm **0 rows** returned.
3. **Apply Proposed `0005_harden_businesses_rls.sql`**:
   - Paste and run `0005_harden_businesses_rls.sql`, and verify `pg_policies` shows 22 policies and `businesses_insert_authenticated` is gone.
4. **Optional Workstation Setup for Ongoing Backups**: Install PostgreSQL 16/17 client tools (`pg_dump`/`pg_restore`/`psql`) and configure `service=clientmind_staging` + `~/.pgpass` (using IPv4 Supavisor pooler if IPv6 is unavailable) before accumulating test/user data.
5. **Run Phase 6.2C Live Staging Smoke Test**: Start FastAPI against staging `.env`, verify `/api/v1/health/ready`, register/confirm/login/logout test users across `owner`, assigned/unassigned `employee`, `client`, and a second business to verify live ES256 JWKS, RLS, Storage, and tenant isolation before wiring the frontend.
