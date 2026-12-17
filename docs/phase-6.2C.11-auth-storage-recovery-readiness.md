# ClientMind AI — Phase 6.2C.11: Auth & Storage Recovery Readiness Audit

**Date:** 16 December 2026 (`2026-12-16T23:02+05:30`)  
**Target Staging Reference:** `pekzbvylferbhtnpaysu` (Free tier; current live baseline: `0` Auth users, `0` Storage buckets, `0` Storage objects)  
**Final Decision:** **HOLD — Important recovery capabilities remain unverified.** *(All recovery procedures, permissions, external dependencies, and reconciliation contracts are thoroughly documented for empty pre-migration staging, **but** live Storage binary export/restore and live Auth user recovery remain unimplemented and untested.)*

---

## 1. Per-Requirement Classification Summary

| Area | Requirement | Classification | Basis |
|---|---|---|---|
| **Database** | Logical `pg_dump` + local `pg_restore` baseline recovery | **PASS** | Verified in Phases 6.2C.8–6.2C.10 (`386,906` bytes, `590` TOC entries, SHA-256 verified, `0` unexplained errors). |
| **Auth** | `auth` schema, user, identity & MFA table inclusion in `pg_dump` | **PASS** | Verified in `clientmind_restore_rehearsal`: all `27` `auth.*` tables (including `auth.users`, `auth.identities`, `auth.mfa_factors`) are captured in `pg_dump` (`0` user rows currently). |
| **Auth** | End-to-end Auth settings, password/MFA/OAuth & cross-project restore | **PARTIAL** | Managed dashboard PITR/physical restore is unavailable on Free tier; project Auth settings/OAuth secrets/keys live outside `pg_dump`; raw `pg_restore` into managed `auth` is restricted by `supabase_auth_admin` ownership; live user restore is untested. |
| **Storage** | `storage.buckets` & `storage.objects` metadata inclusion in `pg_dump` | **PASS** | Verified in `clientmind_restore_rehearsal`: all `10` `storage.*` tables and `11` triggers are captured (`0` buckets/objects currently). |
| **Storage** | ClientMind AI path/hash reconciliation contract (`storage_path`, `file_sha256`, `file_size_bytes`) | **PASS** | Verified in `0003`, `0004`, `0006`, and [activity.py](file:///d:/ClientMind%20AI/backend/app/api/v1/activity.py#L236-L260) (`uuid5` deterministic path + SHA-256 + byte size). |
| **Storage** | Binary file backup, export & restoration (`client-documents` S3 backend) | **HOLD** | S3 object binaries are **excluded** from `pg_dump` and Dashboard DB backups; no automated Storage binary export/restore script exists in the repository yet, and zero Storage binary export/restore tests have been executed. |

---

## 2. Part A — Supabase Auth Recovery Audit

1. **Inclusion in verified `pg_dump` backup (`VERIFIED`):**
   - Yes. The verified staging dump (`clientmind-staging-20261216T171802Z-649907ec.dump`) includes the entire `auth` schema (`27` tables, `4` functions, `1` sequence), including `auth.users` (`57` columns, `encrypted_password`, `raw_app_meta_data`, `raw_user_meta_data`), `auth.identities`, `auth.mfa_factors`, `auth.mfa_challenges`, `auth.mfa_recovery_code_sets`, `auth.webauthn_credentials`, `auth.sso_providers`, `auth.oauth_clients`, and `auth.sessions`. All `auth.*` user/session tables currently hold `0` rows (`auth.schema_migrations = 85`). *(Note: `supabase db dump` CLI excludes `auth` by default; our direct `pg_dump` via `postgres.pekzbvylferbhtnpaysu` includes it.)*
2. **Auth data recoverable from database dump (`VERIFIED` vs `ASSUMED/DOCUMENTED`):**
   - Inspectable/archivable from our `pg_dump`: user UUIDs (`auth.users.id`), emails, confirmation timestamps, `encrypted_password`, `raw_app_meta_data`, `raw_user_meta_data`, linked `auth.identities`, and `auth.mfa_factors`.
   - ClientMind AI dependency: `public.users.id` has `ON DELETE RESTRICT` FK (`profile_identity`) referencing `auth.users(id)`, and `0002_rls_policies.sql` attaches trigger `on_auth_user_created` on `auth.users` and uses `auth.uid()`. Preserving `auth.users.id` UUIDs is mandatory for foreign-key consistency.
3. **Authentication configurations external to `pg_dump` (`DOCUMENTED`):**
   - GoTrue / Supabase project settings live outside PostgreSQL tables: **Site URL**, **Redirect URL allowlist**, **JWT signing keys / JWKS** (`{SUPABASE_URL}/auth/v1/.well-known/jwks.json` used by [security.py](file:///d:/ClientMind%20AI/backend/app/core/security.py#L97)), **OAuth provider client IDs/secrets**, **SMTP / custom email templates**, **rate-limit / password policy settings**, and **anon / service_role API keys**. These must be separately documented/exported and manually reconfigured on any replacement project.
4. **Additional recovery limitations for passwords, MFA, identities & providers (`VERIFIED/DOCUMENTED`):**
   - Managed `auth.*` tables are owned by `supabase_auth_admin`. In managed Supabase, `pg_restore` as `postgres.pekzbvylferbhtnpaysu` cannot freely overwrite/alter `supabase_auth_admin`-owned schema definitions, and raw logical `pg_restore` into a different project risks `auth.schema_migrations` / `instance_id` / session/encryption mismatches.
   - `encrypted_password` portability across separate Supabase projects or via GoTrue Admin API is restricted (`create_user` sets a password or triggers recovery rather than accepting arbitrary bcrypt/argon2 hashes unless internal SQL import works with matching instance setup — **untested**).
   - Active `auth.sessions`, `refresh_tokens`, OAuth `flow_state`, and short-lived MFA/WebAuthn challenges are transient or project-bound and are not cleanly portable across distinct projects.
5. **Safe recovery procedure existence:**
   - **Pre-migration / empty staging:** No Auth users exist (`0`); re-creating Auth configuration manually is sufficient.
   - **Post-user-creation (`PARTIAL`):** On **Pro+ with PITR / Physical Backups**, Supabase Dashboard **"Restore to a New Project"** preserves `auth.users`, `auth.identities`, `encrypted_password`, MFA factors, and Vault root keys atomically. On the current **Free tier**, neither automated daily backups nor PITR exist; recovery relies on `pg_dump` inspection + GoTrue Admin API reconstruction (requiring password resets and external config re-entry).
6. **Plan / Supabase support requirements:**
   - Self-service **"Restore to a New Project"** (preserving managed `auth` + `Vault` + `public` cleanly) requires **Pro plan or higher** (and **PITR add-on** for sub-day recovery granularity). On Free tier, full managed `auth` schema restoration requires either upgrading to Pro+ before relying on persistent Auth data or re-provisioning users via Admin API + password reset.

---

## 3. Part B — Supabase Storage Recovery Audit

1. **Bucket metadata in database backup (`VERIFIED`):**
   - Yes. `storage.buckets` (`id`, `name`, `public`, `file_size_limit`, `allowed_mime_types`, `lifecycle_configuration`, etc.) is in `pg_dump` (`0` rows currently; migration `0003_activity.sql` creates private bucket `client-documents` with `public = false`, `5000000` byte limit, PDF/DOCX/TXT MIME allowlist).
2. **Storage object metadata in database backup (`VERIFIED`):**
   - Yes. `storage.objects` (`id`, `bucket_id`, `name`, `metadata`, `version`, `owner_id`, etc.) is in `pg_dump` (`0` rows currently).
3. **Actual binary files in PostgreSQL dump (`VERIFIED`):**
   - **No.** PostgreSQL `pg_dump` backs up only relational metadata (`storage.buckets`, `storage.objects`, and `public.documents`); physical file bytes stored in Supabase's S3 object backend are **never** included.
4. **Independent Storage export requirement (`VERIFIED`):**
   - **Mandatory** whenever `storage.objects` is non-empty. Without an independent Storage API binary export, restoring a database backup produces broken references where `public.documents` and `storage.objects` exist in SQL while the actual PDF/DOCX/TXT bytes are missing from S3.
5. **Object path & metadata reconciliation after recovery (`VERIFIED CONTRACT`):**
   - **100% deterministic.** [activity.py](file:///d:/ClientMind%20AI/backend/app/api/v1/activity.py#L236-L260) and migrations `0004` + `0006` enforce:
     - `storage_path = "{business_id}/{client_id}/{uuid5(NAMESPACE_URL, f'clientmind-doc:{business_id}:{client_id}:{sha256}:{kind}')}.{kind}"`
     - `public.documents.file_sha256` (`^[a-f0-9]{64}$`) and `public.documents.file_size_bytes`
     - Cross-checks: `storage.objects.bucket_id = 'client-documents'` and `storage.objects.name = public.documents.storage_path`.
   - Reconciling restored binaries against SQL requires verifying count equality, exact `storage_path` existence, byte size (`file_size_bytes`), and computed `SHA-256 == file_sha256`.
6. **Safe restoration procedure existence (`HOLD` / untested):**
   - Procedure is fully designed (documented below), **but** no automated export/re-upload/reconcile script exists in the repo yet and live execution against `client-documents` has never been tested.

---

## 4. Part C — Recovery Procedures, Permissions, Dependencies & Verification

### 4.1 Database Recovery Procedure (Application Scope)
- **Status:** `VERIFIED LOCALLY` for backup (`backup-staging.ps1`) and full local PG 17 restore (`clientmind_restore_rehearsal`); managed Supabase `--schema=public` restore is `ASSUMED / NOT EXECUTED`.
- **Procedure:**
  1. Target a clean recovery project (or staging/new project via Pro+ Dashboard Restore-to-New-Project). Do **not** restore raw full dumps over managed `auth`/`storage`/`vault` as non-superuser `postgres`.
  2. For logical CLI recovery into a Supabase project initialized with Supabase's base `auth`/`storage`: run `pg_restore` scoped to `--schema=public --no-owner` (or apply verified migrations `0001`–`0008` then restore `--data-only --schema=public` in FK-safe order after `auth.users` IDs exist).
  3. Re-apply any custom `auth`/`storage` triggers/buckets (`on_auth_user_created` from `0002`, `client-documents` bucket from `0003`) if restoring into a fresh un-migrated Supabase project.
- **Required permissions:** Dedicated `pg_service.conf` (`sslmode=verify-full`) + `pgpass.conf` (`postgres.<project_ref>`), restrictive local OS ACLs.
- **Verification steps:** Run [check-6.2C-final.sql](file:///d:/ClientMind%20AI/database/check-6.2C-final.sql) (`0` rows expected) plus table row-count reconciliation against backup manifest.

### 4.2 Auth Recovery Procedure
- **Status:** `PARTIAL` (schema in dump verified; live user recovery & external config export untested).
- **Procedure:**
  1. Maintain an offline redacted runbook of external Auth settings (Site URL, Redirect URLs, OAuth providers, email templates, SMTP settings, JWT issuer/JWKS verification URL).
  2. Before disaster recovery on Pro+: use Supabase Dashboard **"Restore to a New Project"** (preserves `auth.users`, `auth.identities`, password hashes, MFA factors, and UUIDs).
  3. On Free tier fallback: export user directory snapshot via GoTrue Admin API (`auth.admin.list_users`) + `pg_dump` `auth.users`/`auth.identities` metadata; provision target users preserving exact `id` UUIDs (so `public.users.id -> auth.users(id)` FK holds), notify users to reset passwords/re-enroll MFA, and manually restore external OAuth/Redirect/SMTP configuration.
- **Required permissions:** `SUPABASE_SERVICE_ROLE_KEY` (GoTrue Admin API, backend-only) and Supabase Dashboard Project Owner/Admin role.
- **Limitations:** Free tier has no physical/PITR restore; GoTrue external secrets never appear in SQL dumps; active sessions/refresh tokens are invalidated across projects.

### 4.3 Storage Metadata Recovery Procedure
- **Status:** `PASS` for dump inclusion; `UNTESTED` against live non-empty Supabase Storage.
- **Procedure:**
  1. Ensure private bucket `client-documents` (`public = false`, `file_size_limit = 5000000`, PDF/DOCX/TXT MIME list) exists via migration `0003_activity.sql` or `storage.create_bucket`.
  2. Re-upload binaries via Storage API first (Step 4.4) — Supabase Storage API automatically populates `storage.objects` metadata for each uploaded object, while `public.documents` rows restored in Step 4.1 retain `business_id`, `client_id`, `storage_path`, `file_sha256`, `file_size_bytes`, `extracted_text`, and `extraction_status`.
- **Required permissions:** `SUPABASE_SERVICE_ROLE_KEY` (or migration role for `0003`).

### 4.4 Storage Binary Recovery Procedure
- **Status:** `HOLD` (procedure documented; export/restore script not yet implemented or executed).
- **Procedure:**
  1. **Backup export (to be scripted before persistent upload testing):** Paginate `storage.from_("client-documents").list(...)` / `public.documents` via `SUPABASE_SERVICE_ROLE_KEY`, download every binary to an ACL-locked private offline folder (`%LOCALAPPDATA%\ClientMindAI\backups\staging\storage-<timestamp>\`) preserving exact `storage_path`, verify each downloaded file's byte length and `SHA-256` against `public.documents`, and write a SHA-256 manifest.
  2. **Restore:** After bucket `client-documents` exists, upload each binary from the private export using `service_role` to exact `storage_path` with original `content-type` (`application/pdf`, `application/vnd.openxmlformats-officedocument.wordprocessingml.document`, or `text/plain`).
- **Required permissions:** `SUPABASE_SERVICE_ROLE_KEY` (private bucket `client-documents` has no `storage.objects` policies allowing `anon`/`authenticated` reads or writes).
- **Verification steps:**
  1. File count in export manifest == `SELECT count(*) FROM storage.objects WHERE bucket_id = 'client-documents'` == `SELECT count(*) FROM public.documents`.
  2. Every `public.documents.storage_path` exists in `storage.objects` with `bucket_id = 'client-documents'`.
  3. Downloaded/verified SHA-256 and `file_size_bytes` match `public.documents` 100% (`uuid5` path check passes).

---

## 5. Verified vs Assumed / Untested Matrix

| Capability | Verified? | Evidence |
|---|---|---|
| Live `pg_dump` includes `auth.*` & `storage.*` schemas/tables | **Verified** | Phases 6.2C.8–6.2C.10 |
| Staging baseline currently has `0` Auth users, `0` buckets, `0` objects | **Verified** | Phases 6.2C.9–6.2C.10 (`clientmind_restore_rehearsal`) |
| `public.documents` enforces deterministic `uuid5` path, `file_sha256`, `file_size_bytes` | **Verified** | Migrations `0003`, `0004`, `0006` & [activity.py](file:///d:/ClientMind%20AI/backend/app/api/v1/activity.py#L236-L260) |
| `pg_dump` excludes S3 Storage binary files & external GoTrue config | **Verified** | Archive TOC analysis + Supabase docs |
| Live Storage binary export / re-upload / reconciliation script | **Untested (HOLD)** | No script exists in repo; `0` objects in staging |
| Live Auth user export & cross-project user restore preserving UUID/passwords | **Untested (PARTIAL)** | `0` users in staging; Free tier lacks Dashboard Restore-to-New-Project |
| Managed Supabase logical `--schema=public --no-owner` restore | **Assumed / Untested** | Not run remotely per strict read-only rules |

---

## 6. Strict Isolation Confirmation & Final Decision

Confirmed: Zero remote Supabase writes, migrations, Auth user changes, Storage bucket/object changes, secret exposures, or configuration modifications occurred.

**Final Decision:** **HOLD — Important recovery capabilities remain unverified.**

- *Pre-migration empty staging note:* Because staging (`pekzbvylferbhtnpaysu`) currently holds `0` Auth users, `0` Storage buckets, and `0` Storage objects, no live user or Storage binary data exists at risk if the user explicitly waives live Storage binary / Pro+ PITR verification for initial empty schema rollout. Before storing persistent test or production documents/users, implement and test the `client-documents` binary export + SHA-256 reconciliation script (and enable Pro+ PITR for production).
