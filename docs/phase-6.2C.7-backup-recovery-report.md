# ClientMind AI — Phase 6.2C.7: Staging Backup & Recovery Preparation Report

**Date:** 16 December 2026  
**Target Staging Reference:** `pekzbvylferbhtnpaysu`  
**HOLD Status:** **Preparation & Local Rehearsal COMPLETE; Remote Staging `HOLD` Pending User Credentials & Sign-Off**  
*(Zero staging migrations executed, zero Supabase data/users/buckets modified, zero remote passwords saved or printed, zero paid upgrades initiated.)*

---

## 1. What Was Prepared

### 1.1 Local Backup Tooling & Hardened Script ([backup-staging.ps1](file:///d:/ClientMind%20AI/database/backup-staging.ps1))
- PostgreSQL 17.12 client tools (`psql.exe`, `pg_dump.exe`, `pg_restore.exe`) verified at `C:\Program Files\PostgreSQL\17\bin`.
- Updated [backup-staging.ps1](file:///d:/ClientMind%20AI/database/backup-staging.ps1) to:
  - Automatically locate PostgreSQL 17 client binaries and assert version `17.*`.
  - Default `PGSERVICEFILE` to `%APPDATA%\postgresql\pg_service.conf` and fail closed if `<SUPAVISOR_POOLER_HOST>` placeholder remains unconfigured.
  - Default `$BackupDirectory` to `%LOCALAPPDATA%\ClientMindAI\backups\staging` and reject any destination inside `D:\ClientMind AI`.
  - Confirm staging identity (`db.pekzbvylferbhtnpaysu.supabase.co` or `postgres.pekzbvylferbhtnpaysu`) via `psql -X -w` before dumping.
  - Run `pg_dump -w -Fc` (non-interactive custom format, zero CLI credentials) using `service=clientmind_staging sslmode=verify-full`.
  - Validate archive integrity via `pg_restore --list`, emit a `.sha256` checksum file, and write a credential-free `.log` file (`timestamp_utc`, `service_name`, `ssl_mode`, `pg_dump_version`, `backup_file`, `archive_bytes`, `toc_entries`, `sha256`, `status`).

### 1.2 Private Local Configuration & Restricted Windows ACLs
- **Backup directories created outside Git repo:**
  - `C:\Users\saich\AppData\Local\ClientMindAI\backups\staging`
  - `C:\Users\saich\AppData\Local\ClientMindAI\backups\rehearsal`
  - Restricted via `icacls` to `LAPTOP-R6QENNJE\saich:(I)(OI)(CI)(F)` (inherited strictly from locked `ClientMindAI` parent; `SYSTEM`, `Administrators`, `Users`, `Everyone` removed).
- **`%APPDATA%\postgresql\pg_service.conf` created (zero passwords stored):**
  - Path: `C:\Users\saich\AppData\Roaming\postgresql\pg_service.conf`
  - ACL: `LAPTOP-R6QENNJE\saich:(F)` only.
  - Contents:
    ```ini
    [clientmind_staging]
    host=<SUPAVISOR_POOLER_HOST>
    port=5432
    dbname=postgres
    user=postgres.pekzbvylferbhtnpaysu
    sslmode=verify-full
    sslrootcert=system
    ```
- **`%APPDATA%\postgresql\pgpass.conf` ACL hardened:**
  - ACL tightened to `LAPTOP-R6QENNJE\saich:(F)` only (existing local rehearsal line untouched and never inspected/printed; remote staging password **not** added without user approval).

### 1.3 Safe Remote Backup Command (Do Not Run Until Pooler Host & `pgpass.conf` Are Set)
```powershell
pwsh -NoProfile -File "database\backup-staging.ps1"
```
*(Uses PostgreSQL 17 `pg_dump.exe -w -Fc`, `sslmode=verify-full`, `sslrootcert=system`, dedicated `service=clientmind_staging`, and zero passwords on the CLI or in logs.)*

---

## 2. Supabase Auth & Storage Separate Recovery Procedures & Limitations

Because `pg_dump` over `postgres.pekzbvylferbhtnpaysu` exports PostgreSQL schemas (`public`, `auth`, `storage` metadata) but **does not copy S3 Storage file binaries** and managed Supabase restricts superuser restore into `auth`/`storage`:

1. **Supabase Auth Recovery Procedure & Limitations**:
   - *Export*: Auth user/identity rows live in `auth.users` / `auth.identities` (accessible to `pg_dump` for inspection/record archival) and via GoTrue Admin API (`auth.admin.list_users`).
   - *Limitations*: Managed `auth.users` is owned by `supabase_auth_admin`. Password hashes (`encrypted_password`), MFA factors, and OAuth sessions cannot always be cleanly re-imported across distinct Supabase projects via raw `pg_restore`; in a disaster recovery scenario to a new project, use GoTrue Admin API `create_user` / password-reset or official Supabase CLI/Pro backup restore. Note also our schema enforces `profile_identity` (`public.users.id -> auth.users(id)`), so `public.users` rows require matching `auth.users` IDs first.
2. **Storage Binary & Metadata Recovery Procedure (`client-documents`)**:
   - *Export*: Use an authorized backend/CLI script with `SUPABASE_SERVICE_ROLE_KEY` to list all buckets (`storage.list_buckets()`, recording `public`, `file_size_limit`, `allowed_mime_types`) and recursively download every object under `client-documents/{business_id}/{client_id}/{uuid}.{ext}` into an ACL-restricted offline directory (`%LOCALAPPDATA%\ClientMindAI\backups\staging\storage-objects-<stamp>\`).
   - *Verification*: Verify exported file count matches `SELECT count(*) FROM storage.objects WHERE bucket_id = 'client-documents'` and `SELECT count(*) FROM public.documents`, and verify each file's SHA-256 matches `public.documents.file_sha256` and byte length matches `public.documents.file_size_bytes`.
   - *Limitations*: Restoring `storage.objects` metadata alone via SQL does **not** restore file binaries in Supabase's S3 object backend; binaries must be re-uploaded via Storage API using `service_role` under exact `storage_path` before metadata links resolve.
3. **Managed Plan Limitation**:
   - Staging project `pekzbvylferbhtnpaysu` is on the Free tier (no automated daily backups or Point-in-Time Recovery). Full logical PITR requires upgrading to a Pro+ Supabase plan with PITR enabled.

*(Note: Staging currently contains `0` Auth users, `0` Storage buckets, and `0` Storage objects, so no remote Auth/Storage files exist to export right now.)*

---

## 3. What Has Been Tested

| Check / Rehearsal | Environment | Observed Result |
|---|---|---|
| **Staging direct DNS lookup** | Windows host DNS | `db.pekzbvylferbhtnpaysu.supabase.co` failed resolution (`No such host is known`), proving Supavisor Session Pooler (`user=postgres.pekzbvylferbhtnpaysu`) is required on this IPv4 host. |
| **PostgreSQL 17 `libpq` `sslrootcert=system` + ACLs** | Local Windows host | Confirmed `sslmode=verify-full` + `sslrootcert=system` loads Windows Root Store cleanly (`server does not support SSL` instead of missing `root.crt`), and tightened `pgpass.conf` ACL still authenticated local `psql -w` (`pgpass_ok = 1`). |
| **`backup-staging.ps1` fail-closed guard** | Windows host | Refused placeholder `<SUPAVISOR_POOLER_HOST>` with `GUARD_OK: Configure the real Session Pooler host in pg_service.conf before running backup.` without touching network. |
| **Local `pg_dump -Fc` + `pg_restore` schema round-trip** | Local PG 17.12 (`clientmind_runtime_test`) | Dumped clean post-0008 schema (`local-rehearsal-20261216T163253Z.dump`, `117428` bytes, `269` TOC entries, SHA-256 `5ce9ae9e...`), wiped `public`/`auth`/`storage` schemas (`CASCADE`), restored via `pg_restore -w --exit-on-error`, and verified [check-6.2C-final.sql](file:///d:/ClientMind%20AI/database/check-6.2C-final.sql) returned **`(0 rows)`**. |
| **Local synthetic data round-trip** | Local PG 17.12 (`clientmind_runtime_test`) | Created synthetic `auth.users` + `create_workspace_with_owner` (`1,1,1`), dumped `-Fc`, wiped schemas, restored via `pg_restore`, verified `RESTORED_SYNTHETIC_COUNTS: 1,1,1`, then cleanly restored back to empty post-0008 baseline (`check-6.2C-final.sql` → **`(0 rows)`**). |

---

## 4. What Remains Unverified

1. **Live remote `pg_dump` against staging (`pekzbvylferbhtnpaysu`)** — blocked until Session Pooler host (`pg_service.conf`), staging DB password (`pgpass.conf`), and user approval to connect remotely are supplied.
2. **Live restore compatibility on managed Supabase** — local rehearsal ran on superuser-owned `public`/`auth`/`storage` schemas, whereas managed Supabase `auth`/`storage` schemas are owned by `supabase_auth_admin` / `supabase_storage_admin` (`pg_restore` on managed Supabase typically targets `public` schema `--schema=public` to avoid managed schema ownership errors).
3. **Live Storage binary export/restore & Auth user export** — unexecuted (staging currently holds `0` users and `0` Storage objects).

---

## 5. Exact User Approvals & Actions Required to Clear the `HOLD`

1. **Approve & Configure Connection Details (User Action Outside Repo):**
   - Look up the **Session Pooler** host in Supabase Dashboard → **Connect** (`aws-0-<region>.pooler.supabase.com`) and replace `<SUPAVISOR_POOLER_HOST>` in `C:\Users\saich\AppData\Roaming\postgresql\pg_service.conf`.
   - Add the staging DB password line to `C:\Users\saich\AppData\Roaming\postgresql\pgpass.conf`:
     `<SUPAVISOR_POOLER_HOST>:5432:postgres:postgres.pekzbvylferbhtnpaysu:<STAGING_DB_PASSWORD>`
2. **Approve Pre-Migration Strategy (Choose One):**
   - **Option A (Pre-migration baseline dump):** Explicitly approve running `database\backup-staging.ps1` once to record a baseline staging dump and verify live Session Pooler + TLS `verify-full` + `pg_dump` before Steps 0–11; **OR**
   - **Option B (Empty Free-tier waiver + immediate post-migration backup readiness):** Explicitly approve proceeding on the verified empty baseline (`0` tables/users/buckets) without automated Dashboard backups/PITR (deferring paid Pro+ PITR upgrade until real customer/test data requires it), while using `backup-staging.ps1` + documented Storage export before creating persistent test data.

**Deployment HOLD Status:** Cannot be automatically lifted until you complete Step 1 above and grant explicit approval under Option A or Option B.
