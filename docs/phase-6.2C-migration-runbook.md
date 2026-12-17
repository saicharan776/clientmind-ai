# ClientMind AI — Phase 6.2C: Controlled Supabase Database Initialization Runbook

**Execution Mode:** Preparation & manual approval runbook only. **Zero SQL statements were executed** against Supabase, no users or Storage buckets were created, `.env*` files were untouched, and no deployment occurred.

**Target Staging Project:** `pekzbvylferbhtnpaysu` (`https://pekzbvylferbhtnpaysu.supabase.co`, `APP_ENV=staging`)
**Verified Baseline (Phase 6.2B):** Empty `public` schema (0 tables/RPCs), `0` Auth users, `0` Storage buckets, `ES256` JWKS active.

---

## 1. Final SQL Review (`0001`–`0005` & `verify-staging.sql`)

### 1.1 Migration-by-Migration Audit

| File | SQL Syntax & Objects | Dependencies | Idempotency & Failure Behavior | Keys, Triggers, Functions & Permissions |
|---|---|---|---|---|
| `0001_initial_schema.sql` | Enables `"pgcrypto"`, defines `public.set_updated_at()`, creates 12 tables, 14 indexes, and 11 `trg_*_updated_at` triggers. Valid PostgreSQL DDL. | None (`public` schema). | Uses `IF NOT EXISTS`, `CREATE OR REPLACE FUNCTION`, and `DROP TRIGGER IF EXISTS` inside a `DO $$` block. Fails safely only if a conflicting pre-existing table name exists with an incompatible schema. | Composite FKs `(client_id, business_id)` and `(business_id, user_id)` enforce business-level referential integrity. `memory_audit` intentionally has no `updated_at` trigger (append-only). |
| `0002_rls_policies.sql` | Creates `public.handle_new_auth_user()` + `auth.users` trigger `on_auth_user_created`, 4 `SECURITY DEFINER` helpers (`is_business_member`, `has_business_role`, `can_access_client`, `can_access_client_item`), enables RLS on all 12 tables, and creates 23 RLS policies. | Requires `0001` and Supabase `auth.users` (guarded by `IF EXISTS` check on `information_schema.tables`). | Uses `CREATE OR REPLACE FUNCTION`, `DROP TRIGGER IF EXISTS`, and `DROP POLICY IF EXISTS` before recreate. Re-running resets policies cleanly. | All 5 functions explicitly pin `SET search_path = public` and schema-qualify tables. `handle_new_auth_user` safely upserts into `public.users`. |
| `0003_activity.sql` | Creates private Storage bucket `client-documents` (`public = false`, 5 MB, PDF/DOCX/TXT), revokes `INSERT, UPDATE, DELETE` on 5 activity/audit tables, and installs `public.approve_client_document(...)`. | Requires `0001`, `0002`, and Supabase Storage (`storage.buckets`). | Bucket insert uses `ON CONFLICT (id) DO NOTHING`, followed by a `DO $$` validation block that **raises an exception** (`Review existing client document bucket before continuing`) if an existing `client-documents` bucket differs in `public`, size limit, or MIME list. Function uses `CREATE OR REPLACE`. | Storage has no `storage.objects` policies for `anon`/`authenticated` (default-deny for direct browser storage access). `approve_client_document` is `SECURITY INVOKER`, pins `SET search_path = ''`, and is `GRANT EXECUTE`d **only** to `service_role`. |
| `0004_document_identity.sql` | Adds nullable `documents.file_sha256` (`~ '^[a-f0-9]{64}$'`), partial unique index `documents_per_client_sha256`, `idx_ai_sessions_history`, `idx_commitments_upcoming`. | Requires `0001` and `0003`. | Fully idempotent (`ADD COLUMN IF NOT EXISTS`, `CREATE [UNIQUE] INDEX IF NOT EXISTS`). Fails only if pre-existing non-null duplicate `(business_id, client_id, file_sha256)` rows exist (zero rows exist on staging). | Unique index applies `WHERE file_sha256 IS NOT NULL`. |
| `0005_harden_businesses_rls.sql` | Executes `DROP POLICY IF EXISTS businesses_insert_authenticated ON public.businesses;` and `REVOKE INSERT, UPDATE, DELETE ON public.businesses, public.business_members, public.business_invitations, public.client_assignments FROM anon, authenticated;`. | Requires `0001` and `0002`. | Fully idempotent (`DROP POLICY IF EXISTS` + idempotent `REVOKE`). | Closes direct PostgREST `INSERT` bypass on `public.businesses` and prevents `slug` / `hindsight_bank_id` collisions while leaving all `SELECT` RLS policies intact. |

### 1.2 Confirmation: `0005_harden_businesses_rls.sql` vs. FastAPI `service_role` Architecture
- `SupabaseWorkspaceRepository` (`backend/app/database/supabase_client.py`) connects to Supabase PostgREST using `SUPABASE_SERVICE_ROLE_KEY` (`_cached_admin_client`), which operates under PostgreSQL's `service_role` role (unaffected by `REVOKE ... FROM anon, authenticated` and possessing `BYPASSRLS`).
- All mutations to the 4 restricted tables execute exclusively inside FastAPI endpoints (`POST /api/v1/auth/register`, `POST /api/v1/businesses`, `PATCH /api/v1/businesses/current/members/{user_id}`, `POST /api/v1/businesses/current/invitations`, `POST /api/v1/businesses/invitations/accept`, `POST /api/v1/businesses/current/assignments`, `DELETE /api/v1/businesses/current/assignments/{client_id}/{user_id}`).
- Front-end clients never write directly to `public.businesses`, `business_members`, `business_invitations`, or `client_assignments` via PostgREST. Therefore, **revoking direct `anon`/`authenticated` writes in `0005` will not break any intended application workflow**.

---

## 2. Migration Execution Procedure (Supabase Dashboard SQL Editor)

> **Do NOT use `database/schema.sql`.** It uses `psql`-only `\i` directives unsupported by the Supabase Web SQL Editor and omits `0003`, `0004`, and `0005`.
> Always run inside the **staging** project (`pekzbvylferbhtnpaysu`) SQL Editor as single whole-file executions in the exact sequence below.

### Pre-Execution Confirmation
1. Open the Supabase Dashboard for project **`pekzbvylferbhtnpaysu`** (verify the project ref in the browser URL matches `pekzbvylferbhtnpaysu`).
2. Confirm no unintended tables/users/buckets exist yet (`Table Editor` empty, `Storage` empty).

### Step 1 — Run `database/migrations/0001_initial_schema.sql`
- **Action**: Copy the entire contents of `database/migrations/0001_initial_schema.sql` into a new SQL Editor tab and click **Run**.
- **Expected Result**: `Success. No rows returned`.
- **Verify Before Continuing**: Table Editor shows 12 tables (`users`, `businesses`, `business_members`, `clients`, `client_assignments`, `business_invitations`, `interactions`, `documents`, `commitments`, `ai_sessions`, `memory_audit`, `notifications`).

### Step 2 — Run `database/migrations/0002_rls_policies.sql`
- **Action**: Clear/open a fresh SQL Editor tab, paste `database/migrations/0002_rls_policies.sql`, and click **Run**.
- **Expected Result**: `Success. No rows returned`.
- **Verify Before Continuing**: Table Editor shows **RLS Enabled** (shield icon active) on all 12 `public` tables; Auth hook/trigger `on_auth_user_created` exists on `auth.users`.

### Step 3 — Run `database/migrations/0003_activity.sql`
- **Action**: Clear/open a fresh SQL Editor tab, paste `database/migrations/0003_activity.sql`, and click **Run**.
- **Expected Result**: `Success. No rows returned` (meaning the `client-documents` bucket check passed without raising an exception).
- **Verify Before Continuing**: Dashboard → **Storage** shows bucket `client-documents` marked **Private** (`public = false`, 5 MB limit).

### Step 4 — Run `database/migrations/0004_document_identity.sql`
- **Action**: Clear/open a fresh SQL Editor tab, paste `database/migrations/0004_document_identity.sql`, and click **Run**.
- **Expected Result**: `Success. No rows returned`.

### Step 5 — Run `database/verify-staging.sql` (Read-Only Verification of `0001`–`0004`)
- **Action**: Clear/open a fresh SQL Editor tab, paste `database/verify-staging.sql`, and click **Run**.
- **Expected Result**: **0 rows returned** (`Success. No rows returned`).
  - Any returned row (`kind`, `name`) identifies an exact missing table, index, function, RLS policy, trigger, `documents.file_sha256` column, or `client-documents` bucket property. **Stop and resolve before Step 6 if any row is returned.**

### Step 6 — Run `database/migrations/0005_harden_businesses_rls.sql`
- **Action**: Clear/open a fresh SQL Editor tab, paste `database/migrations/0005_harden_businesses_rls.sql`, and click **Run**.
- **Expected Result**: `Success. No rows returned`.
- **Post-`0005` Verification Query (Run Read-Only in SQL Editor)**:
  ```sql
  SELECT
    (SELECT count(*) FROM pg_policies WHERE schemaname = 'public') AS policy_count,
    EXISTS (
      SELECT 1 FROM pg_policies
      WHERE schemaname = 'public' AND tablename = 'businesses' AND policyname = 'businesses_insert_authenticated'
    ) AS has_insecure_insert_policy,
    NOT EXISTS (
      SELECT 1 FROM information_schema.table_privileges
      WHERE table_schema = 'public'
        AND table_name IN ('businesses', 'business_members', 'business_invitations', 'client_assignments')
        AND grantee IN ('anon', 'authenticated')
        AND privilege_type IN ('INSERT', 'UPDATE', 'DELETE')
    ) AS direct_tenant_writes_revoked;
  ```
  - **Expected Result**: `policy_count = 22`, `has_insecure_insert_policy = false`, `direct_tenant_writes_revoked = true`.
  - *(Note: Re-running unmodified `database/verify-staging.sql` after `0005` will return exactly 1 row `policy | businesses_insert_authenticated` because `0005` intentionally removes that policy.)*

---

## 3. Recovery & Failure Guidance

### 3.1 Empty-State Baseline & Export Options
- **Baseline**: Live staging inspection confirmed `0` Auth users, `0` Storage buckets, and `0` application tables. There is no user data to lose during initial setup.
- **Export / Backup Options**:
  - **Before any data is created**: No pre-migration dump is required; rollback relies on the verified empty baseline.
  - **Once test/real data exists (prior to any future schema change)**:
    1. Install PostgreSQL client tools (`psql`, `pg_dump`, `pg_restore`) locally and configure `service=clientmind_staging` + external `~/.pgpass` (outside the repository), then run `database/backup-staging.ps1` (`pg_dump -Fc` + `pg_restore --list` + SHA-256 verification), plus copy `client-documents` objects separately.
    2. Check Supabase Dashboard → **Database → Backups** (available on Pro+ plans for daily backups / PITR).

### 3.2 How to Identify Which Migrations Completed (After Any Error)
Run this single read-only catalog query in Supabase SQL Editor if any step fails:
```sql
SELECT
  (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relkind = 'r') AS public_tables,
  (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relrowsecurity) AS rls_tables,
  (SELECT count(*) FROM pg_policies WHERE schemaname = 'public') AS rls_policies,
  (SELECT count(*) FROM pg_proc WHERE pronamespace = 'public'::regnamespace AND proname = 'approve_client_document') AS has_0003_rpc,
  (SELECT count(*) FROM storage.buckets WHERE id = 'client-documents') AS has_bucket,
  (SELECT count(*) FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'documents' AND column_name = 'file_sha256') AS has_0004_sha256,
  (SELECT count(*) FROM pg_policies WHERE schemaname = 'public' AND policyname = 'businesses_insert_authenticated') AS has_unhardened_biz_insert;
```
- `public_tables = 12, rls_tables = 0` → `0001` succeeded, `0002` failed or hasn't run.
- `rls_tables = 12, rls_policies = 23, has_0003_rpc = 0` → `0002` succeeded, `0003` hasn't run or failed.
- `has_0003_rpc = 1, has_bucket = 1, has_0004_sha256 = 0` → `0003` succeeded, `0004` hasn't run or failed.
- `has_0004_sha256 = 1, has_unhardened_biz_insert = 1` → `0004` succeeded, `0005` hasn't run.

### 3.3 Why Partially Re-Running Migrations Is Dangerous & What to Do If a Migration Fails
- **Never copy/paste half of a SQL file** or skip steps in `0001`–`0005`:
  - Partial `0001` execution can leave tables created without their `updated_at` triggers or composite FKs, causing later `CREATE TABLE IF NOT EXISTS` statements to silently skip adding missing constraints/columns.
  - Partial `0002` execution can enable `ROW LEVEL SECURITY` on a table *before* its `CREATE POLICY` statements run, silently locking out non-`service_role` queries, or leave `auth.users` inserts unsynced with `public.users`.
  - Partial `0003` execution could create `client-documents` without revoking client table writes or creating `approve_client_document`, or fail if an incompatible bucket already exists.
- **If a migration fails on this empty baseline**:
  1. Do **not** proceed to the next migration file.
  2. Read the exact PostgreSQL error in the SQL Editor output and inspect the state using the read-only diagnostic query above.
  3. Because the Supabase Web SQL Editor runs each submitted script statement-by-statement unless wrapped, **wrap future fixes cleanly or reset the empty `public` tables / functions / `client-documents` bucket** only after confirming 0 users/records exist, then re-run `0001` → `0005` cleanly from the start and confirm verification passes.

---

## 4. Security Implications & Manual Approval Checklist

### Security Summary Once `0001`–`0005` Are Applied
- All 12 `public` tables enforce Row Level Security with tenant (`business_id`), role (`owner`/`employee`/`client`), and `client_assignments` boundaries.
- Direct browser/PostgREST mutations (`INSERT`/`UPDATE`/`DELETE`) are revoked on `documents`, `interactions`, `commitments`, `ai_sessions`, `memory_audit`, `businesses`, `business_members`, `business_invitations`, and `client_assignments`; all writes go exclusively through FastAPI (`service_role`).
- `client-documents` Storage bucket is private (`public = false`, 5 MB max, PDF/DOCX/TXT only) with zero direct `anon`/`authenticated` `storage.objects` policies.

### Manual Pre-Execution Approval Checklist
- [ ] Confirmed browser is logged into Supabase project **`pekzbvylferbhtnpaysu`** (staging only, never production).
- [ ] Confirmed `verify-staging.sql` and migrations `0001`–`0005` are staged in exact order (`0001` → `0002` → `0003` → `0004` → `verify-staging.sql` → `0005`).
- [ ] Confirmed Auth Redirect URLs include `http://localhost:3000/**` in Supabase Dashboard → Authentication → URL Configuration.
- [ ] Operator ready to run each SQL file sequentially in Supabase SQL Editor and halt immediately if any step errors or returns unexpected rows.
- [ ] Operator will record verification output (Step 5 `0` rows + Step 6 `policy_count = 22`, `has_insecure_insert_policy = false`, `direct_tenant_writes_revoked = true`) before starting **Phase 6.2D / Live Staging Verification**.
