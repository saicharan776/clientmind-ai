# ClientMind AI — Phase 6.2E.2: Controlled Staging Smoke Test Execution Plan

**Date:** 16 December 2026  
**Target Environment:** Supabase Staging Project `pekzbvylferbhtnpaysu` (`https://pekzbvylferbhtnpaysu.supabase.co`)  
**Scope:** Resolves the `4` **PARTIAL** checks from [phase-6.2E.1-managed-supabase-compatibility-report.md](file:///d:/ClientMind%20AI/docs/phase-6.2E.1-managed-supabase-compatibility-report.md) (`on_auth_user_created` runtime trigger, `ES256` user JWT auth, `service_role` RPC execution, and `client-documents` Storage object security & recovery) and **reverts staging cleanly to the verified empty baseline**.  
**Authorization Status:** **PREPARATION ONLY — Not yet authorized to execute.** Do not run until explicit user approval is granted.

---

## 1. Safety Guardrails & Required Permissions

### 1.1 Isolation & Non-Modification Rules
- **Synthetic test data only:** Zero real names, emails, documents, or PII.
- **Zero external email delivery:** Create ephemeral test users strictly via GoTrue Admin API (`admin.auth.admin.create_user(..., email_confirm=True)`) and generate invitations via API without triggering SMTP delivery.
- **Controlled test email addresses:** Use owner-controlled reserved synthetic addresses on an explicit test suffix (e.g., `<owner_test_local>+cm-smoke-owner1@<owner_domain>` or operator-confirmed synthetic mailbox provided at execution time; never send emails).
- **Unique workspace identifiers:** Fixed UUID/slug prefix `cm-smoke-test-<utc>` so every created row is isolated by explicit business/user UUIDs.
- **Prevent external Hindsight/Groq writes:** Execute FastAPI routes in-process via `TestClient` with `app.dependency_overrides[get_optional_hindsight_gateway] = lambda: None` (and no `/ask` Groq calls) so Supabase checks do **not** create orphaned banks or memories in Hindsight Cloud.
- **No project configuration changes:** Never alter Supabase Dashboard settings, migrations `0001`–`0008`, `.env*` files, `client-documents` bucket settings, or existing backups (`9e569253...`).
- **Audit evidence preservation:** Before cleanup deletes test rows, record a redacted pass/fail summary (UUIDs, HTTP status codes, SHA-256 digests, constraint outcomes, and row counts — zero JWTs, passwords, or secrets) for the execution report.

### 1.2 Required Permissions
- `SUPABASE_SERVICE_ROLE_KEY` & `SUPABASE_ANON_KEY` (loaded in memory from `backend/.env`, never logged or printed).
- PostgreSQL Session Pooler role `postgres` via `service=clientmind_staging sslmode=verify-full sslrootcert=%APPDATA%/postgresql/root.crt` (required for atomic reverse-FK cleanup `DELETE`s because `service_role` intentionally lacks `DELETE` privileges on `businesses`, `users`, `documents`, `interactions`, `clients`, `business_members`, and `memory_audit`).

---

## 2. Synthetic Data Definitions (Generated In-Memory At Execution)

| Entity | Synthetic Identifier | Role / Scope |
|---|---|---|
| `owner1` | `owner1` email + generated random password in memory | Business 1 `owner` |
| `emp1` | `emp1` email + generated random password in memory | Business 1 `employee` |
| `owner2` | `owner2` email + generated random password in memory | Business 2 `owner` (cross-tenant attacker check) |
| `Business 1` | `"CM Smoke Agency <utc>"`, slug `cm-smoke-b1-<utc>` | Primary test workspace |
| `Business 2` | `"CM Smoke Peer <utc>"`, slug `cm-smoke-b2-<utc>` | Cross-tenant isolation workspace |
| `client_A` / `client_C` | Synthetic client records (`"Smoke Client A"`, `"Smoke Client C"`) | Unassigned vs auto-assigned employee test |
| Synthetic PDF | Minimal valid `%PDF-1.4` single-page synthetic document (`<= 2 KB`, text `"ClientMind smoke verification budget 25000"`) | Stored at `{business_1_id}/{client_C_id}/{uuid5}.{pdf}` |

---

## 3. Exact 10-Step Smoke Test Sequence & Expected Results

| Step | Test Operation | Exact Interface / Endpoint | Expected Result |
|---:|---|---|---|
| **0** | Pre-test empty verification | `psql`: `check-6.2C-baseline` / row counts | `auth.users = 0`, `storage.objects = 0`, all `12` `public` tables = `0` |
| **1** | **Temp Auth user + trigger** | `admin.auth.admin.create_user({"email": ..., "password": ..., "email_confirm": True, "user_metadata": {"full_name": "Smoke Owner 1"}})` (repeat for `emp1`, `owner2`) | Returns 3 Auth UUIDs; `public.users` automatically contains all `3` rows via `on_auth_user_created` trigger (`handle_new_auth_user`) |
| **2** | **`ES256` JWT & `/auth/me`** | `anon.auth.sign_in_with_password` for `owner1`, `emp1`, `owner2` -> `GET /api/v1/auth/me` with Bearer token | Returns `200 OK` verifying `ES256` JWKS + `iss`; initially `memberships: []` |
| **3** | **Workspace + owner RPC** | `POST /api/v1/businesses` as `owner1` (and as `owner2`; Hindsight overridden `None`) -> invokes `create_workspace_with_owner`; `GET /api/v1/auth/me` | `201 Created`; `businesses.hindsight_bank_id = 'biz_' || id`; `business_members` `role='owner'`; `GET /auth/me` resolves `!business_members_business_id_fkey` embed |
| **4** | **RPC invite + tenant isolation** | `owner1` creates invitation (`POST /api/v1/businesses/current/invitations`); `emp1` accepts (`POST /api/v1/businesses/invitations/accept` -> `accept_workspace_invitation` returning `uuid` table); `owner1` creates `client_A`; `emp1` creates `client_C` (`auto_assign=true` -> `create_client_with_assignment`); `emp1` requests `GET /api/v1/clients/{client_A}`; `owner2` requests `GET /api/v1/clients/{client_A}`; `owner1` runs `GET /rest/v1/clients` directly | `accept` & `create_client_with_assignment` succeed (`200`/`201`); `emp1` sees `client_C` only (`403` on `client_A`); `owner2` gets `403`/`404` on `client_A`; direct PostgREST `authenticated` `GET` returns `401` (`42501`) |
| **5** | **Synthetic PDF upload** | `POST /api/v1/clients/{client_C}/documents` as `emp1` with synthetic `.pdf` | `200`/`201`; `extraction_status='extracted'`, `file_sha256` matches local PDF digest, `storage_path` matches `^{biz_1}/{client_C}/{uuid}.pdf$` |
| **6** | **Storage metadata, backup & SHA-256 verify** | SQL query on `storage.objects` & `public.documents`; run `storage_backup.py backup` + `verify` to temporary folder outside repo | `storage.objects` (`bucket_id='client-documents'`, `name=storage_path`) = `1` row; backup `manifest.json` `status='complete'`, `object_count=1`, `verify` exits `0` |
| **7** | **Unauthorized Storage rejection** | Direct `anon` & `authenticated` (`owner1`/`emp1`) calls to `download(storage_path)` / `GET /storage/v1/object/client-documents/{storage_path}` | Rejected (`400`/`401`/`403`); zero object bytes returned |
| **8** | **Document approval & restore test** | `POST /api/v1/clients/{client_C}/documents/{doc_id}/approve` (`approve_client_document` 6-arg RPC); delete object via `service_role` -> run `storage_backup.py restore` (dry-run, then `--execute --authorize-write`, then conflict check without `--overwrite`) | Approval sets `extraction_status='verified'`, `verified_by`, `verified_at`, inserts `interactions` row; `restore` dry-run `would_upload=1`, live `verified=1`, `mismatched_paths=[]`, conflict check preserves file without overwriting |
| **9** | **Audit evidence capture** | Query final pre-cleanup state (`public.*`, `storage.objects`, constraints) | Snapshot saved credential-free for report |
| **10** | **Reversible cleanup & baseline verify** | Execute Section 4 teardown order, then run Section 5 queries | Staging restored to `0` Auth users, `0` Storage objects, `1` bucket (`client-documents`), `0` rows in all `12` `public` tables, `check-6.2C-final.sql` = `0 rows` |

---

## 4. Cascading Deletion Risks & Exact Cleanup Order

### 4.1 Foreign-Key Restrict Traps (Do Not Use Out-of-Order Deletes)
- Calling `auth.admin.delete_user(uid)` while `public.users` exists **fails** (`profile_identity ON DELETE RESTRICT`).
- Deleting `public.interactions` before `public.documents` **fails** (`document_interaction ON DELETE RESTRICT`).
- Deleting `public.business_members` before verified `public.documents` **fails** (`document_verifier ON DELETE RESTRICT`) and triggers `workspace_owner` (`DEFERRABLE INITIALLY DEFERRED`).
- Deleting `public.clients` or `public.businesses` before `public.memory_audit` **fails** (`audit_client` & `audit_bank ON DELETE RESTRICT`).

### 4.2 Exact Mandatory Teardown Sequence

1. **Remove Storage binary & metadata first:**
   - Call `service_role.storage.from_("client-documents").remove([storage_path])` (clears S3 object and `storage.objects` row).
2. **Delete `public.*` test rows in ONE `BEGIN; ... COMMIT;` `psql` transaction (`postgres` role, scoped strictly to recorded synthetic UUIDs):**
   ```sql
   \set ON_ERROR_STOP on
   BEGIN;
   DELETE FROM public.documents           WHERE business_id IN (:'b1', :'b2');
   DELETE FROM public.commitments         WHERE business_id IN (:'b1', :'b2');
   DELETE FROM public.ai_sessions         WHERE business_id IN (:'b1', :'b2');
   DELETE FROM public.notifications       WHERE business_id IN (:'b1', :'b2');
   DELETE FROM public.business_invitations WHERE business_id IN (:'b1', :'b2');
   DELETE FROM public.client_assignments  WHERE business_id IN (:'b1', :'b2');
   DELETE FROM public.interactions        WHERE business_id IN (:'b1', :'b2');
   DELETE FROM public.memory_audit        WHERE business_id IN (:'b1', :'b2');
   DELETE FROM public.clients             WHERE business_id IN (:'b1', :'b2');
   -- Deleting businesses cascades business_members and satisfies deferred workspace_owner on COMMIT
   DELETE FROM public.businesses          WHERE id IN (:'b1', :'b2');
   DELETE FROM public.users               WHERE id IN (:'u1', :'u2', :'u3');
   COMMIT;
   ```
3. **Hard-delete Auth test users via GoTrue Admin API:**
   - Call `admin.auth.admin.delete_user(uid, should_soft_delete=False)` for each of `owner1`, `emp1`, `owner2`.
4. **Remove temporary local smoke Storage backup directory** (leaving original pre-migration DB backup `clientmind-staging-20261216T171802Z-649907ec.dump` untouched).

---

## 5. Stop Conditions, Risk Assessment & Post-Cleanup Verification

### 5.1 Stop Conditions
- Abort smoke tests immediately and **preserve state for diagnosis** (running rollback/cleanup only after capturing exact error) if:
  1. Target `SUPABASE_URL` does not match `pekzbvylferbhtnpaysu` or baseline is non-empty (`> 0` users/rows/objects).
  2. `on_auth_user_created` fails to populate `public.users`, or any `GET /rest/v1/*` / Storage unauthorized check returns non-denied data.
  3. Any external email is attempted, or Hindsight Cloud is reachable during FastAPI calls without `get_optional_hindsight_gateway` override.

### 5.2 Residual Risks
- **Failed cleanup mid-step:** Mitigated by keeping all created UUIDs in memory/log so Step 4.2 teardown can re-run cleanly without orphan FKs.
- **Post-migration schema dump drift:** Optional fresh `backup-staging.ps1` snapshot only after explicit user approval (separate phase).

### 5.3 Mandatory Post-Cleanup Verification Queries
Every resource must verify cleanly back to empty baseline:
1. `SELECT count(*) FROM auth.users;` -> **`0`**
2. `SELECT count(*) FROM auth.identities;` -> **`0`**
3. `SELECT count(*) FROM storage.objects;` -> **`0`**
4. `SELECT id, public FROM storage.buckets;` -> **`1` row (`client-documents`, `public = f`)**
5. All `12` `public` tables (`users`, `businesses`, `business_members`, `clients`, `client_assignments`, `business_invitations`, `interactions`, `documents`, `commitments`, `ai_sessions`, `memory_audit`, `notifications`) -> **`0` rows each**
6. Run [check-6.2C-final.sql](file:///d:/ClientMind%20AI/database/check-6.2C-final.sql) -> **`(0 rows)`**

---

**Status:** **Plan ready. Stopped without creating Auth users, running RPCs, inserting records, or uploading Storage objects. Waiting for explicit user approval to execute Phase 6.2E.2.**
