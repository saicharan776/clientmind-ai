# ClientMind AI — Phase 6.2C.4: Isolated PostgreSQL 17.12 Runtime Rehearsal Report

**Final Decision:** **`PASS — local PostgreSQL runtime rehearsal passed.`**  
**Execution Date:** 16 December 2026  
**PostgreSQL Version Tested:** `PostgreSQL 17.12 on x86_64-windows, compiled by msvc-19.44.35230, 64-bit`  
**Confirmed Target:** `127.0.0.1:5432` · database `clientmind_runtime_test` · user `postgres` (local non-interactive `.pgpass` / `pgpass.conf` auth; **zero connections to Supabase, Groq, or Hindsight Cloud; `.env*` files and migrations `0001`–`0008` preserved untouched**).

---

## 1. Migration Execution Order & Transaction Boundaries

All 12 stages executed sequentially against a fresh `clientmind_runtime_test` database using `"C:\Program Files\PostgreSQL\17\bin\psql.exe"` with `-v ON_ERROR_STOP=1`:

| Step | Script(s) Executed | Transaction Boundary | Result |
|---:|---|---|---|
| 0 | `setup_pg17_sim.sql` + [check-6.2C-baseline.sql](file:///d:/ClientMind%20AI/database/check-6.2C-baseline.sql) | Setup + read-only query | **PASS** (`pg_version=170012`, `supported_target=t`, `required_roles=3`, `service_bypassrls=t`, `unexpected_bypass=0`, `creation_grants` populated, `0` public tables/policies/triggers/users/buckets/objects) |
| 1 | `0001_initial_schema.sql` + `0001a_lock_application_tables.sql` | Single `BEGIN; ... COMMIT;` | **PASS** (`pgcrypto`, `set_updated_at()`, 12 tables, 14 indexes, 11 triggers created and default privileges revoked + RLS enabled before `COMMIT`) |
| 2 | `0002_rls_policies.sql` + `0002a_lock_helpers.sql` | Single `BEGIN; ... COMMIT;` | **PASS** (`on_auth_user_created`, 5 helpers, 23 RLS policies installed and `search_path=''` + `EXECUTE` locked before `COMMIT`) |
| 3 | `0003_activity.sql` | Single `BEGIN; ... COMMIT;` | **PASS** (`client-documents` private bucket created + verified, write revocations applied, 5-arg `approve_client_document` installed) |
| 4 | `0004_document_identity.sql` | Single `BEGIN; ... COMMIT;` | **PASS** (`file_sha256` column + regex check, `documents_per_client_sha256`, `idx_ai_sessions_history`, `idx_commitments_upcoming`) |
| 5 | [verify-staging.sql](file:///d:/ClientMind%20AI/database/verify-staging.sql) | Read-only checkpoint | **PASS** (`0 rows`) |
| 6 | `0005_harden_businesses_rls.sql` | Single `BEGIN; ... COMMIT;` | **PASS** (dropped `businesses_insert_authenticated`, revoked tenant writes) |
| 7 | [check-6.2C-after-0005.sql](file:///d:/ClientMind%20AI/database/check-6.2C-after-0005.sql) | Read-only checkpoint | **PASS** (`0 rows`) |
| 8 | `0006_tenant_integrity.sql` | Single `BEGIN; ... COMMIT;` | **PASS** (`bank_status`, `bank_identity`, `one_owner_per_business`, deferrable `workspace_owner`, `portal_member`, `document_path`, `audit_client`/`audit_bank`, `notification_client`, `document_interaction`, `commitment_interaction`) |
| 9 | `0007_service_operations.sql` | Single `BEGIN; ... COMMIT;` | **PASS** (`service_role` table/column/RPC grants, `create_workspace_with_owner`, `accept_workspace_invitation`, `record_bank_state`, `check_assignment_staff`, 6-arg `approve_client_document`) |
| 10 | `0008_inviter_lifecycle_and_atomic_ops.sql` | Single `BEGIN; ... COMMIT;` | **PASS** (`membership_inviter`, `document_verifier ON DELETE RESTRICT`, `create_client_with_assignment` RPC) |
| 11 | [check-6.2C-final.sql](file:///d:/ClientMind%20AI/database/check-6.2C-final.sql) | Read-only final verifier | **PASS** (`0 rows` after fixing verifier return-type assertion; see Section 2) |

---

## 2. SQL Verification Error Found & Resolved

- **Initial Run of `database/check-6.2C-final.sql` (After Step 10):** Returned 1 finding:
  - `service RPC | public.accept_workspace_invitation(uuid,text,text,text)`
- **Diagnosis (`pg_proc` inspection on PostgreSQL 17.12):**
  - `accept_workspace_invitation` returns `TABLE(accepted_business uuid)` (a single-column table function). In PostgreSQL catalogs, single-column `RETURNS TABLE(...)` stores `prorettype = 2950` (`uuid`) and `proretset = true`, whereas multi-column `RETURNS TABLE` uses `record`.
  - [check-6.2C-final.sql](file:///d:/ClientMind%20AI/database/check-6.2C-final.sql#L276) expected `to_regtype('record')` instead of `to_regtype('uuid')`.
- **Resolution:** Updated line 276 of [check-6.2C-final.sql](file:///d:/ClientMind%20AI/database/check-6.2C-final.sql#L276) from `'record'` to `'uuid'` (leaving all migrations `0001`–`0008` unmodified). Re-running [check-6.2C-final.sql](file:///d:/ClientMind%20AI/database/check-6.2C-final.sql) on PostgreSQL 17.12 returned **`(0 rows)`**.

---

## 3. Rollback Test Results

Both paired migration units were tested inside explicit transactions rolled back prior to final commit:
1. **`0001_initial_schema.sql` + `0001a_lock_application_tables.sql` Rollback**:
   - Mid-transaction: `12` tables confirmed in `public`.
   - After `ROLLBACK;`: [check-6.2C-baseline.sql](file:///d:/ClientMind%20AI/database/check-6.2C-baseline.sql) confirmed `pgcrypto_present = 0`, `public_relations = 0`, `matching_functions = 0` — zero partial schema or extension state retained.
2. **`0002_rls_policies.sql` + `0002a_lock_helpers.sql` Rollback** (after Unit 1 commit):
   - Mid-transaction: `23` RLS policies created.
   - After `ROLLBACK;`: catalog checks confirmed `after_rb_policies = 0`, `after_rb_auth_triggers = 0`, `after_rb_helpers = 0` — zero partial RLS, trigger, or helper state retained.

---

## 4. Runtime Tests (`127.0.0.1:5432/clientmind_runtime_test`)

| Test Area | Positive & Negative Scenarios Verified on PostgreSQL 17.12 | Result |
|---|---|---|
| **Auth Sync & `profile_identity`** | `INSERT INTO auth.users` fires `on_auth_user_created` -> `handle_new_auth_user()` syncing 6 `public.users`; `DELETE FROM auth.users` fails with `foreign_key_violation` (`profile_identity ON DELETE RESTRICT`). | **PASS** |
| **Workspace Creation & Owner Constraints** | `service_role` calls `create_workspace_with_owner(...)` cleanly (`invited_by IS NULL`). Mismatched `hindsight_bank_id` fails `bank_identity`; second owner fails `one_owner_per_business`; suspending owner fails `active_owner`; inserting ownerless `businesses` row fails AT `COMMIT` on deferrable `workspace_owner` constraint (`EXIT_CODE:1`, transaction rolled back cleanly). | **PASS** |
| **Bank State Trigger (`trg_bank_state`)** | `memory_audit` `create_bank` `'failed'` -> `'failed'`, `'success'` -> `'ready'`, subsequent `'failed'` leaves `bank_status = 'ready'`. | **PASS** |
| **Invitations & Inviter Lifecycle** | Client invite without `client_id` fails `invitation_target`; `accept_workspace_invitation` accepts employee case-insensitively; cross-business `invited_by` fails `membership_inviter`; deleting inviter clears **only `invited_by` to `NULL`** while retaining `business_id`. | **PASS** |
| **Atomic Client Creation & Assignments** | `service_role` calls `create_client_with_assignment(..., p_auto_assign := true)` atomically creating client + assignment; calling with `p_actor` as `client` role raises SQLSTATE `42501`; assigning a `client`-role user fails `check_assignment_staff`; binding employee as `portal_user_id` fails `portal_member`, while `client` member succeeds. | **PASS** |
| **Document Lifecycle & Approval** | Wrong business prefix path fails `document_path`; unassigned employee `approve_client_document` returns 0 rows; assigned employee `approve_client_document(..., p_share := true)` marks `verified`, links `interaction_id`, and returns note; deleting verifier raises `foreign_key_violation` (`document_verifier ON DELETE RESTRICT`); deleting linked interaction fails `document_interaction`. | **PASS** |
| **Audit & Notification Delete Semantics** | Deleting client clears **only `notifications.client_id`** (`notification_client ON DELETE SET NULL (client_id)`) keeping `business_id`; deleting client referenced by `memory_audit` raises `foreign_key_violation` (`audit_client ON DELETE RESTRICT`). | **PASS** |
| **Permissions & Negative `EXECUTE`** | As `service_role`: `UPDATE businesses.name` fails (`insufficient_privilege`), `DELETE documents` fails, calling `is_business_member(...)` fails (`insufficient_privilege`), `SELECT notifications` fails, `storage.objects` `INSERT` succeeds. As `authenticated`: direct `SELECT` on `clients` and `storage.objects` fail (`insufficient_privilege`). | **PASS** |
| **RLS Defense-in-Depth & Predicates** | Even with temporary `GRANT SELECT ON public.clients, public.interactions TO authenticated` inside a rolled-back test tx, PostgreSQL rejected `SELECT` with `permission denied for function can_access_client` until helper `EXECUTE` was also temporarily granted. With temporary helper `EXECUTE`, Owner A saw only Business A clients, Unassigned Employee saw 0 clients, Assigned Employee saw assigned client's internal + shared interactions (2), and Portal Client saw only shared interaction (1). | **PASS** *(tested inside rolled-back tx)* |

---

## 5. Concurrency Test Results (2 Parallel `psql` Sessions)

Seeded one workspace, one invitation, one client, and one extracted document, then launched two simultaneous `psql` background sessions (`S1` holding a `0.6s` transaction lock after invoking RPCs; `S2` starting `0.15s` later):
- **Concurrent `accept_workspace_invitation`**: `S1_INV:1`, `S2_INV:0` (`FOR UPDATE` serialized safely, zero duplicate memberships, `FINAL_MEMBERS:2`).
- **Concurrent `approve_client_document`**: `S1_DOC:1`, `S2_DOC:0` (row lock + `extraction_status='extracted'` guard prevented double approval, `FINAL_NOTES:1`).
- **Cleanup**: Test rows deleted; final [check-6.2C-final.sql](file:///d:/ClientMind%20AI/database/check-6.2C-final.sql) run returned **`(0 rows)`** (confirming all 12 application tables, `auth.users`, and `storage.objects` are empty).

---

## 6. Simulated Supabase Dependencies & Tests Not Performed

- **Simulated Locally (`setup_pg17_sim.sql`)**:
  - Created `anon`, `authenticated`, `service_role` (`BYPASSRLS`) roles and simulated broad Supabase `public` default grants (`ALTER DEFAULT PRIVILEGES`) prior to `0001a`.
  - Created minimal `auth.users` table, `auth.uid()` (`request.jwt.claim.sub` GUC), and minimal `storage.buckets` + `storage.objects` (RLS enabled, `service_role` `SELECT/INSERT/DELETE`).
- **Not Performed Locally (Pending Staging Execution)**:
  - Live Supabase GoTrue HTTP Auth (`sign_up`, `sign_in_with_password`, `admin.sign_out`, ES256 JWKS rotation), PostgREST HTTP schema-cache & RPC calls (`Accept`/`Content-Profile`/embedded relationships), Supabase Storage HTTP S3 uploads/removals, and live Hindsight Cloud (`acreate_bank`/`aget_bank_config`) or Groq API calls.

---

## 7. Final Verification & Backend Regression Results

1. **Final PostgreSQL 17.12 Catalog Verification (`database/check-6.2C-final.sql`)**:
   - Command: `"C:\Program Files\PostgreSQL\17\bin\psql.exe" -h 127.0.0.1 -p 5432 -U postgres -d clientmind_runtime_test -w -v ON_ERROR_STOP=1 -f "database\check-6.2C-final.sql"`
   - Output: **`(0 rows)`** (all 12 tables, 21 indexes, 12 functions, 22 policies, 14 triggers with timing/events, 31 named constraints, 21 FKs with child/ref columns + delete actions + `confdelsetcols`, `service_role` column/table/RPC grants, negative non-RPC `EXECUTE`, Auth trigger owner privileges, and 0-row emptiness verified).
2. **Backend Regression Suite (`pytest`)**:
   - Command: `cd backend; .\.venv\Scripts\python.exe -m pytest -v`
   - Result: **82 passed, 0 failed, 0 skipped** in `13.85s` (1 third-party Starlette deprecation warning).

---

## 8. Blockers & Recommended Next Step

- **Runtime Blockers:** None for migrations `0001`–`0008` and [check-6.2C-final.sql](file:///d:/ClientMind%20AI/database/check-6.2C-final.sql) on PostgreSQL 17.12.
- **Note for Clean Staging Application:** Remember that [database/check-6.2C-baseline.sql](file:///d:/ClientMind%20AI/database/check-6.2C-baseline.sql) and Steps 0–11 must be run in the exact approved transaction pairs (`0001+0001a`, `0002+0002a`) on staging project `pekzbvylferbhtnpaysu`, followed immediately by live FastAPI + PostgREST + Auth + Storage + Hindsight smoke verification (Phase 6.2D) before connecting the Next.js frontend.
