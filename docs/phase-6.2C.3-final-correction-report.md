# ClientMind AI — Phase 6.2C.3: Final Database Migration Corrections & Verification Report

**Prepared:** 16 December 2026 · ClientMind-AI-Staging (`pekzbvylferbhtnpaysu`)  
**Offline Backend & Static SQL Verification:** **82 passed, 0 failed, 0 skipped** (`8.88s`)  
**PostgreSQL Version Actually Tested:** **None (`NOT RUNTIME VERIFIED`)** — no local PostgreSQL 17, `psql`, `initdb`, `pg_ctl`, Docker, or usable WSL instance (`Wsl/E_ACCESSDENIED`) is installed in this Windows environment, and live Supabase SQL execution is withheld per Phase 6.2C.3 rules.

---

## 1. Original Phase 6.2C.2 Audit Findings & Corrections

| Original Audit Finding (`phase-6.2C.2-final-acceptance-report.md`) | Source Status | Correction Applied | Runtime Status |
|---|---|---|---|
| **Membership inviter integrity (`business_members.invited_by`)**: Only referenced `public.users(id)` without enforcing same-business provenance or single-column clear on inviter removal. | **PASS** | Added [0008_inviter_lifecycle_and_atomic_ops.sql](file:///d:/ClientMind%20AI/database/migrations/0008_inviter_lifecycle_and_atomic_ops.sql): drops `business_members_invited_by_fkey` and adds `membership_inviter FOREIGN KEY (business_id, invited_by) REFERENCES public.business_members(business_id, user_id) ON DELETE SET NULL (invited_by)`. Preserves `NULL` inviter for initial owners, clears only `invited_by` on inviter removal, keeps `business_id` non-null, and aligns with `accept_workspace_invitation`. | **NOT RUNTIME VERIFIED** |
| **Document verifier lifecycle (`documents.verified_by` conflict)**: `0001` set `ON DELETE SET NULL` (`documents_verified_by_fkey`) conflicting with `0006` `document_approval CHECK (verified_by IS NOT NULL when extraction_status = 'verified')`. | **PASS** | In `0008`, dropped `documents_verified_by_fkey` and replaced `document_verifier` explicitly with `FOREIGN KEY (business_id, verified_by) REFERENCES public.business_members(business_id, user_id) ON DELETE RESTRICT`. Documented deprovisioning via `business_members.status = 'suspended'` (preserving audit/verifier provenance). | **NOT RUNTIME VERIFIED** |
| **Final acceptance SQL (`database/check-6.2C-final.sql`)**: Omitted referenced FK columns (`confkey`), `one_owner_per_business` exact index table/columns/predicate, generated column expressions, trigger timing/events, function ownership, negative `service_role` non-RPC `EXECUTE`, allowed RPC `proargnames`/`prorettype`, column-level `service_role` rights across all 12 tables, Auth trigger owner rights, and emptiness checks on all 12 tables. | **PASS** | Updated [check-6.2C-final.sql](file:///d:/ClientMind%20AI/database/check-6.2C-final.sql) to verify all 21 FKs (child columns, parent table, referenced columns, `confdeltype`, `confdelsetcols`), 7 dropped legacy FKs, exact `one_owner_per_business` predicate/table/columns, `owner_role`/`portal_role` generated expressions, trigger `(tgtype & 95)` timing/events, `proowner`/`prosecdef`/`search_path=""`, positive & negative `EXECUTE`, exact 4 RPC `proargnames` + `to_regtype`, column-by-column `service_role` privileges across all 12 tables, `on_auth_user_created` owner permissions, and 0-row emptiness across Auth, Storage, and all 12 public tables. | **NOT RUNTIME VERIFIED** |
| **Partial writes — Employee client creation & auto-assignment**: `SupabaseWorkspaceRepository.create_client` used two separate PostgREST writes (`clients` then `client_assignments`). | **PASS** | Added atomic `public.create_client_with_assignment(...)` RPC in `0008` (verifies active staff membership `FOR SHARE`, inserts `clients`, conditionally inserts `client_assignments` in one transaction, `EXECUTE` granted solely to `service_role`) and updated `SupabaseWorkspaceRepository.create_client` in [supabase_client.py](file:///d:/ClientMind%20AI/backend/app/database/supabase_client.py#L390-L433). | **NOT RUNTIME VERIFIED** *(RPC behavior mocked in unit tests)* |
| **Partial writes — Document upload & cleanup**: Random `uuid4()` Storage path + cleanup only on `APIError` risked unlinked orphans on transport errors or duplicate retries. | **PASS** | Updated `upload()` in [activity.py](file:///d:/ClientMind%20AI/backend/app/api/v1/activity.py#L227-L273) to use deterministic `uuid5(NAMESPACE_URL, f"clientmind-doc:{business_id}:{client_id}:{digest}:{kind}")` (compatible with `0006` `document_path` UUID regex), check `file_sha256` before Storage upload, reconcile orphaned deterministic objects (`409` from Storage with absent DB row -> remove & retry upload once), and clean up uploaded objects on any DB/transport exception. | **NOT RUNTIME VERIFIED** *(Storage mocked offline)* |
| **Bank retry recovery & concurrency**: Uncertain `acreate_bank` outcomes after remote creation or concurrent `retry-bank` calls could retry blindly or misreport state. | **PASS** | Updated [hindsight_service.py](file:///d:/ClientMind%20AI/backend/app/services/hindsight_service.py#L170-L355): added `HindsightGateway.check_bank` (`HindsightCloudGateway.check_bank` using `aget_bank_config(bank_id=...)`), per-bank `asyncio.Lock` serialization (`_bank_lock`), pre-call durable `bank_status == "ready"` short-circuit, and read-only remote reconciliation on uncertain creation errors before writing `"failed"`. | **PASS** *(reconciler/lock tested offline)* / **NOT RUNTIME VERIFIED** *(live Hindsight Cloud)* |
| **PostgreSQL 17.12 runtime execution & rollback rehearsal**: Paired transaction units `0001+0001a`, `0002+0002a`, `0003`–`0008`, rollbacks, triggers, deferred FKs, and concurrency unexecuted on PostgreSQL 17. | **NOT RUNTIME VERIFIED** | Verified no PostgreSQL 17, Docker, or WSL runtime is present on this workstation; documented runtime limitations and gated staging release cleanly without claiming PG runtime execution. | **NOT RUNTIME VERIFIED** |

---

## 2. Files Created or Modified

| File | Purpose |
|---|---|
| [0008_inviter_lifecycle_and_atomic_ops.sql](file:///d:/ClientMind%20AI/database/migrations/0008_inviter_lifecycle_and_atomic_ops.sql) | **Created** corrective migration preserving `0001`–`0007`: adds `membership_inviter`, aligns `document_verifier` (`ON DELETE RESTRICT`), and adds atomic `create_client_with_assignment(...)` RPC. |
| [check-6.2C-final.sql](file:///d:/ClientMind%20AI/database/check-6.2C-final.sql) | **Updated** final read-only catalog verifier with exact FK child/ref columns, delete actions, trigger timing/events, function ownership, positive/negative `EXECUTE`, RPC `proargnames`/`prorettype`, column ACLs, Auth trigger owner rights, and 12-table emptiness checks. |
| [supabase_client.py](file:///d:/ClientMind%20AI/backend/app/database/supabase_client.py) | **Updated** `SupabaseWorkspaceRepository.create_client` to call atomic `create_client_with_assignment` RPC. |
| [activity.py](file:///d:/ClientMind%20AI/backend/app/api/v1/activity.py) | **Updated** document upload to deterministic UUID5 object path, orphan Storage reconciliation, and all-exception cleanup. |
| [hindsight_service.py](file:///d:/ClientMind%20AI/backend/app/services/hindsight_service.py) | **Updated** `HindsightGateway` / `HindsightCloudGateway` / `MemoryService` with per-bank `asyncio.Lock`, durable `ready` guard, and `check_bank` (`aget_bank_config`) remote reconciliation. |
| [fakes.py](file:///d:/ClientMind%20AI/backend/tests/fakes.py) | **Updated** `InMemoryWorkspaceRepository` invitation tracking (`invited_by`) and `FakeHindsightGateway.check_bank`. |
| [test_phase_621.py](file:///d:/ClientMind%20AI/backend/tests/test_phase_621.py) | **Updated** static migration inventory expectation (`11` → `12` functions) and verified `0008` constraints in `check-6.2C-final.sql`. |
| [test_phase_623.py](file:///d:/ClientMind%20AI/backend/tests/test_phase_623.py) | **Created** 7 Phase 6.2C.3 regression tests for `0008` SQL contracts, `check-6.2C-final.sql` completeness, owner/invite attribution, atomic `create_client_with_assignment`, deterministic upload cleanup/reconciliation, and bank reconciliation/concurrency. |

*(Preserved untouched: `0001`–`0007` migrations, `.env*`, frontend, live Supabase staging database.)*

---

## 3. Safe Account Deprovisioning & Verified-Document Retention Procedure

Because `profile_identity` (`users.id -> auth.users(id) ON DELETE RESTRICT`), `document_verifier` (`ON DELETE RESTRICT`), `document_uploader`, and `audit_actor` preserve immutable provenance across verified documents and memory audits:
1. **Standard User / Staff Offboarding (Soft Deprovisioning — Recommended)**:
   - Update `business_members.status` to `'suspended'` via `PATCH /api/v1/businesses/current/members/{user_id}` (`owner` only) and disable/ban login at Supabase Auth.
   - Effect: immediately blocks FastAPI workspace context (`list_user_memberships` requires `status = 'active'`) and blocks RLS (`is_business_member`, `has_business_role`, `can_access_client`), **while retaining `document_verifier`, `document_uploader`, `client_creator`, `audit_actor`, and client assignment history cleanly**. Re-enabling membership restores access deterministically without breaking verified documents.
2. **Verified-Document Retention**:
   - Verified `public.documents` rows have no `service_role` `DELETE` privilege (`0007`), cannot drop `verified_by` (`document_approval` + `document_verifier ON DELETE RESTRICT`), and lock linked `public.interactions` (`document_interaction ON DELETE RESTRICT`).
   - Account hard deletion of `auth.users` / `public.users` is intentionally blocked while audit or verified document records exist; purge is permitted only during formal workspace/client end-of-retention teardown in reverse dependency order (`ai_sessions` → `commitments` → `documents` + Storage objects → `interactions` → `memory_audit` → `clients` → `business_members` → `businesses` → `users` → `auth.users`).

---

## 4. Updated Migration Order & Verification Procedure

All steps run on empty staging project **`pekzbvylferbhtnpaysu`** inside explicit transactions (`BEGIN; ... COMMIT;`), halting immediately on any error or non-zero verifier row:

| Step | Script(s) | Transaction / Mode | Classification | Notes |
|---:|---|---|---|---|
| 0 | [check-6.2C-baseline.sql](file:///d:/ClientMind%20AI/database/check-6.2C-baseline.sql) | Read-only pre-flight | **PASS (Static)** | Confirm PG 17+ and 0 tables, 0 users, 0 buckets/objects. |
| 1 | `0001_initial_schema.sql` + `0001a_lock_application_tables.sql` | **Single transaction** | **PASS (Static) / NOT RUNTIME VERIFIED** | Tables/triggers created and locked before `COMMIT`. |
| 2 | `0002_rls_policies.sql` + `0002a_lock_helpers.sql` | **Single transaction** | **PASS (Static) / NOT RUNTIME VERIFIED** | Auth sync, helpers, 23 policies installed and locked before `COMMIT`. |
| 3 | `0003_activity.sql` | Single transaction | **PASS (Static) / NOT RUNTIME VERIFIED** | Private `client-documents` bucket + activity write revocations. |
| 4 | `0004_document_identity.sql` | Single transaction | **PASS (Static) / NOT RUNTIME VERIFIED** | `file_sha256` + uniqueness & history indexes. |
| 5 | `verify-staging.sql` | Read-only checkpoint | **PASS (Static) / NOT RUNTIME VERIFIED** | Expect **0 rows**. Error = failure. |
| 6 | `0005_harden_businesses_rls.sql` | Single transaction | **PASS (Static) / NOT RUNTIME VERIFIED** | Removes `businesses_insert_authenticated`, revokes tenant writes. |
| 7 | `check-6.2C-after-0005.sql` | Read-only checkpoint | **PASS (Static) / NOT RUNTIME VERIFIED** | Expect **0 rows**. Error = failure. |
| 8 | `0006_tenant_integrity.sql` | Single transaction | **PASS (Static) / NOT RUNTIME VERIFIED** | Enforces empty PG 17+ baseline + relational/audit FKs + constraints. |
| 9 | `0007_service_operations.sql` | Single transaction | **PASS (Static) / NOT RUNTIME VERIFIED** | Least-privilege `service_role` ACLs + atomic workspace/invite/approval RPCs & triggers. |
| 10 | `0008_inviter_lifecycle_and_atomic_ops.sql` | Single transaction | **PASS (Static) / NOT RUNTIME VERIFIED** | Inviter scoped FK, verifier `ON DELETE RESTRICT`, atomic `create_client_with_assignment` RPC. |
| 11 | [check-6.2C-final.sql](file:///d:/ClientMind%20AI/database/check-6.2C-final.sql) | **Final read-only verifier** | **PASS (Static) / NOT RUNTIME VERIFIED** | Must complete error-free returning **0 rows** before any application traffic. |

---

## 5. Tests Executed & Results

**Command:** `cd backend; .\.venv\Scripts\python.exe -m pytest -v`  
**Result:** **82 passed, 0 failed, 0 skipped** in `8.88s` (1 third-party Starlette deprecation warning).

| Suite | Count | Classification | Verified Behavior |
|---|---:|---|---|
| `tests/test_activity.py` | 14 | **PASS** | Document extraction limits, portal isolation, approval, failed delivery retry |
| `tests/test_auth_and_rbac.py` | 5 | **PASS** | JWT rejection, owner/employee/client isolation, cross-business denial |
| `tests/test_continuity.py` | 1 | **PASS** | Offline document duplicate `409`, approval, `/ask` continuity |
| `tests/test_health.py` | 2 | **PASS** | Health and readiness safe reporting |
| `tests/test_memory.py` | 5 | **PASS** | Bank provisioning audit, retain/recall/reflect, RBAC & cross-business denial |
| `tests/test_migrations.py` | 4 | **PASS** | `0001`–`0004` SQL contract assertions |
| `tests/test_phase_621.py` | 26 | **PASS** | `ES256`/`RS256` issuer validation (`14` cases), atomic workspace/invite RPCs, bank failure/retry, SQL lexical/read-only & inventory parity across `0001`–`0008` + `verify-staging.sql` + `check-6.2C-after-0005.sql` + `check-6.2C-final.sql` |
| `tests/test_phase_623.py` | 7 | **PASS** | `0008` inviter/verifier SQL contracts, strengthened `check-6.2C-final.sql` markers, owner null-inviter vs invite attribution, atomic `create_client_with_assignment` RPC, deterministic upload orphan reconcile & cleanup, concurrent/uncertain bank reconciliation |
| `tests/test_security_hardening.py` | 16 | **PASS** | Supabase `sign_out` admin client usage, `ES256`/`RS256`/`HS256`, JWKS caching, full endpoint isolation matrix |
| `tests/test_staging_config.py` | 2 | **PASS** | Log secret redaction + `hindsight_service.py` AST SDK keyword binding (`acreate_bank`, `aget_bank_config`, etc.) |
| **PostgreSQL 17.12 Live Execution** | N/A | **NOT RUNTIME VERIFIED** | Blocked locally (no `psql`, `initdb`, `pg_ctl`, Docker, or WSL access on workstation) |

---

## 6. Runtime Limitations & Remaining Risks

1. **PostgreSQL 17 Runtime Rehearsal (`NOT RUNTIME VERIFIED`)**: Because neither PostgreSQL 17 nor Docker/WSL is available on this Windows host, actual PostgreSQL execution of `0001+0001a` through `0008`, paired transaction rollback testing, `confdelsetcols` enforcement on `membership_inviter`/`notification_client`/`commitment_interaction`, deferred `workspace_owner` commit behavior, trigger execution, and concurrency (`FOR UPDATE`/`FOR SHARE`) could not run locally.
2. **Multi-Worker Concurrency Beyond Single-Process `asyncio.Lock`**: `_bank_lock` serializes concurrent `retry-bank` requests within one FastAPI worker process; across multiple horizontal workers, concurrent requests still rely on `Hindsight`'s idempotent `acreate_bank(bank_id=...)` PUT semantics and `trg_bank_state` (`where bank_status <> 'ready'`).
3. **Orphan Storage Bucket Cleanup Before Upload**: Deterministic UUID5 object paths allow retry reconciliation when a specific file is re-uploaded, whereas failed deletes of abandoned uploads that are never retried require periodic administrative reconciliation against `public.documents.storage_path`.
4. **Live Supabase Staging Integration (`NOT RUNTIME VERIFIED`)**: PostgREST schema cache reload (`p_share`, `create_client_with_assignment`), Storage API path enforcement, and ES256 live token issuance require live staging smoke tests **after** controlled database initialization.
