# ClientMind AI — Phase 6.2C.1: Database Security & Integrity Corrections Report

**Status:** All pre-migration SQL, privilege, tenant-integrity, workspace-atomicity, JWT-issuer, and static verification corrections are complete and offline-tested (`75/75` pytest cases passing). **No SQL was executed against Supabase**, no users or Storage buckets were created, `.env*` files and the frontend were untouched, and no live Supabase, Groq, or Hindsight endpoints were called. **SQL runtime validation on PostgreSQL 17+ remains pending until controlled execution.**

**Target Staging Environment:** Organization `ClientMind-AI-Staging`, Project `saicharan776's Project`, Reference `pekzbvylferbhtnpaysu` (verified empty baseline reserved strictly for staging; production will use a separate Supabase project).

---

## 1. Summary of Corrections Implemented

### 1.1 Foreign-Key Corrections (`database/migrations/0006_tenant_integrity.sql`)
Preserving `0001_initial_schema.sql` untouched, corrective migration `0006_tenant_integrity.sql` replaces flawed legacy foreign keys on `memory_audit` and `notifications`:
- **`public.memory_audit`**:
  - Drops `memory_audit_client_id_business_id_fkey` and `memory_audit_business_id_fkey` (which previously used composite `ON DELETE SET NULL` alongside `business_id NOT NULL`).
  - Adds `audit_client FOREIGN KEY (client_id, business_id) REFERENCES public.clients(id, business_id) ON DELETE RESTRICT` and `audit_bank FOREIGN KEY (business_id, hindsight_bank_id) REFERENCES public.businesses(id, hindsight_bank_id) ON DELETE RESTRICT` plus `audit_actor FOREIGN KEY (business_id, actor_user_id) REFERENCES public.business_members(business_id, user_id)`.
  - Preserves immutable audit history and enforces that archived/inactive clients cannot break audit retention.
- **`public.notifications`**:
  - Drops `notifications_client_id_business_id_fkey`.
  - Adds `notification_client FOREIGN KEY (client_id, business_id) REFERENCES public.clients(id, business_id) ON DELETE SET NULL (client_id)` (PostgreSQL 15+ single-column `SET NULL`, keeping required `business_id` intact), plus `notification_recipient FOREIGN KEY (business_id, user_id) REFERENCES public.business_members(business_id, user_id)` and `idx_notification_client`.

### 1.2 Database Privileges (`0001a`, `0002a`, `0007`)
Preserving `0001`–`0005` untouched, companion lock scripts and corrective service grants neutralize default PostgreSQL creation privileges:
- **[0001a_lock_application_tables.sql](file:///d:/ClientMind%20AI/database/migrations/0001a_lock_application_tables.sql)** *(same transaction as `0001` before `COMMIT`)*:
  - Revokes all privileges on all 12 `public` application tables from `public, anon, authenticated, service_role`.
  - Grants `USAGE` on schema `public` to `service_role`; revokes `CREATE` on schema `public` from `public, anon, authenticated`.
  - Sets `search_path = ''` on `public.set_updated_at()` and revokes `EXECUTE` from `public, anon, authenticated, service_role`; enables RLS on all 12 tables immediately inside the same transaction.
- **[0002a_lock_helpers.sql](file:///d:/ClientMind%20AI/database/migrations/0002a_lock_helpers.sql)** *(same transaction as `0002` before `COMMIT`)*:
  - Pins `search_path = ''` on `handle_new_auth_user`, `is_business_member`, `has_business_role`, `can_access_client`, and `can_access_client_item`, and revokes `EXECUTE` from `public, anon, authenticated, service_role`.
- **[0007_service_operations.sql](file:///d:/ClientMind%20AI/database/migrations/0007_service_operations.sql)**:
  - Keeps `anon` and `authenticated` completely locked out of direct `public` table and function access (RLS policies remain active as defense-in-depth).
  - Grants minimal explicit `service_role` privileges required by FastAPI:
    - `SELECT, INSERT` on 11 tables (excluding `notifications` while no notifications API exists).
    - `UPDATE` on `users, clients, client_assignments, interactions, documents, commitments`.
    - Column-restricted `UPDATE (bank_status)` on `businesses`, `UPDATE (status)` on `business_members`, `UPDATE (status, accepted_at)` on `business_invitations`.
    - `DELETE` solely on `client_assignments`.
    - `EXECUTE` solely on `create_workspace_with_owner`, `accept_workspace_invitation`, and `approve_client_document`.

### 1.3 Cross-Table Tenant Consistency (`database/migrations/0006_tenant_integrity.sql` & `0007_service_operations.sql`)
- **`public.businesses` & `public.business_members`**: Enforces `bank_identity CHECK (hindsight_bank_id = 'biz_' || id::text)`, `business_bank_pair UNIQUE (id, hindsight_bank_id)`, `one_owner_per_business` partial unique index, `active_owner CHECK (role <> 'owner' OR status = 'active')`, `membership_role_key UNIQUE (business_id, user_id, role)`, and generated `owner_role` + `workspace_owner` `DEFERRABLE INITIALLY DEFERRED` FK preventing ownerless workspaces.
- **`public.clients` & `public.client_assignments`**: Adds generated `portal_role` + `portal_member` FK enforcing that `portal_user_id` holds an active/linked `client` membership in the same business, plus `trg_assignment_staff` trigger (`0007`) ensuring only `owner`/`employee` active staff can be assigned.
- **`public.business_invitations`**: Adds `invitation_target CHECK ((role = 'client') = (client_id IS NOT NULL))` and `invitation_sender` same-business member FK.
- **`public.interactions`, `public.documents`, `public.commitments`, `public.ai_sessions`**:
  - Adds `interaction_scope UNIQUE (id, business_id, client_id)` and replaces `documents_interaction_id_fkey` (`ON DELETE RESTRICT`) and `commitments_interaction_id_fkey` (`ON DELETE SET NULL (interaction_id)`) with 3-column composite FKs `(interaction_id, business_id, client_id)`.
  - Tightens `documents` with `document_approval`, `document_size <= 5000000`, `document_path` UUID regex per tenant/client, `file_sha256 NOT NULL`, and same-business creator/uploader/verifier/assignee/approver/session FKs.

### 1.4 Atomic Workspace Creation & Bank Provisioning Recovery
- **PostgreSQL RPC (`0007_service_operations.sql`)**:
  - `create_workspace_with_owner(...)` creates/updates `public.users`, inserts `public.businesses` (`bank_status = 'pending'`, `hindsight_bank_id = 'biz_' || id`), and inserts the active `owner` `public.business_members` row atomically inside a single database transaction.
  - `accept_workspace_invitation(...)` locks the pending invitation `FOR UPDATE`, validates email/expiry, inserts membership, optionally binds `portal_user_id`, and marks accepted in one transaction.
- **FastAPI Provisioning & Reconciliation ([supabase_client.py](file:///d:/ClientMind%20AI/backend/app/database/supabase_client.py#L216-L246), [auth.py](file:///d:/ClientMind%20AI/backend/app/api/v1/auth.py#L48-L63), [businesses.py](file:///d:/ClientMind%20AI/backend/app/api/v1/businesses.py#L44-L80), [hindsight_service.py](file:///d:/ClientMind%20AI/backend/app/services/hindsight_service.py#L293-L327))**:
  - `provision_bank_for_new_business()` validates Hindsight `ensure_bank` confirmation and writes `memory_audit` (`create_bank` `success`/`failed`), which fires `trg_bank_state` (`0007`) to durably transition `businesses.bank_status` to `ready` or `failed`.
  - Added owner-only `POST /api/v1/businesses/current/retry-bank` (`businesses.py:63-80`) to idempotently reconcile `pending`/`failed` memory banks without creating duplicate businesses.

### 1.5 Storage Security Verification
- Verified across [0003_activity.sql](file:///d:/ClientMind%20AI/database/migrations/0003_activity.sql), [0006_tenant_integrity.sql](file:///d:/ClientMind%20AI/database/migrations/0006_tenant_integrity.sql), [activity.py](file:///d:/ClientMind%20AI/backend/app/api/v1/activity.py#L229-L258), and [check-6.2C-final.sql](file:///d:/ClientMind%20AI/database/check-6.2C-final.sql#L99-L115):
  - `client-documents` bucket is private (`public = false`, `file_size_limit = 5000000`, PDF/DOCX/TXT only).
  - `storage.objects` has RLS enabled (`relrowsecurity = true`) and **0 object policies**, blocking all direct `anon`/`authenticated` reads/writes while `service_role` retains `SELECT, INSERT, DELETE`.
  - Upload paths are enforced by both FastAPI (`{business_id}/{client_id}/{uuid4()}.{kind}`) and SQL constraint `document_path`.
  - Document approval uses updated 6-arg `approve_client_document(..., p_share)` (`0007`), controlling `is_shared_with_client` before portal visibility, while `GET /clients/{client_id}/activity` skips `documents` for `client` role. No raw binary Storage download route is exposed yet; when future download/signed-URL routes are added, they must verify `authorize_client_access` + `is_shared_with_client = TRUE` via FastAPI (`service_role`) rather than relaxing `storage.objects` policies.

### 1.6 JWT Issuer Validation ([security.py](file:///d:/ClientMind%20AI/backend/app/core/security.py#L70-L106))
- Enforced `issuer = settings.SUPABASE_URL.rstrip("/") + "/auth/v1"` (`iss` in `options={"require": ["exp", "sub", "aud", "iss"]}`) for both `HS*` and `RS256`/`ES256` JWKS tokens; missing `SUPABASE_URL` returns `503`.
- Cached `PyJWKClient` uses `cache_jwk_set=True`, `lifespan=300`, `cache_keys=False` so JWKS refreshes cleanly on rotation without keeping stale keys indefinitely.

---

## 2. Migration Dependencies, Execution Order & Superseded Files

### 2.1 Preserved Original Migrations (Unmodified)
`0001_initial_schema.sql`, `0002_rls_policies.sql`, `0003_activity.sql`, `0004_document_identity.sql`, and `0005_harden_businesses_rls.sql` remain intact as originally authored.

### 2.2 Superseded Files (Do Not Execute as Installation Procedure)
- **[database/schema.sql](file:///d:/ClientMind%20AI/database/schema.sql)**: Legacy `psql`-only entrypoint loading only `0001` and `0002` without `0001a`, `0002a`, or `0003`–`0007`; **superseded**.
- **[docs/phase-6.2C-migration-runbook.md](file:///d:/ClientMind%20AI/docs/phase-6.2C-migration-runbook.md)**: Earlier pre-correction 6-step runbook predating `0001a`, `0002a`, `0006`, `0007`, and `check-6.2C-final.sql`; **superseded by this Phase 6.2C.1 procedure**.

### 2.3 Final Required Execution Order (PostgreSQL 17+, Empty Staging Baseline)

| Order | Script | Mode / Transaction Requirement | Purpose & Expected Result |
|---:|---|---|---|
| 0 | [database/check-6.2C-baseline.sql](file:///d:/ClientMind%20AI/database/check-6.2C-baseline.sql) | Read-only pre-flight | Verify PG 17+, `0` tables/functions/users/buckets/objects before starting. |
| 1 | `0001_initial_schema.sql` + `0001a_lock_application_tables.sql` | **Single transaction (`BEGIN; ... COMMIT;`)** | Creates 12 tables/indexes/triggers, then immediately revokes default privileges and enables RLS before `COMMIT`. |
| 2 | `0002_rls_policies.sql` + `0002a_lock_helpers.sql` | **Single transaction (`BEGIN; ... COMMIT;`)** | Installs Auth sync trigger, helpers, and 23 policies, then pins `search_path = ''` and revokes helper `EXECUTE`. |
| 3 | [0003_activity.sql](file:///d:/ClientMind%20AI/database/migrations/0003_activity.sql) | Single transaction | Creates private `client-documents` bucket, revokes activity writes, installs initial 5-arg approval RPC. |
| 4 | [0004_document_identity.sql](file:///d:/ClientMind%20AI/database/migrations/0004_document_identity.sql) | Single transaction | Adds `file_sha256` column, per-client SHA index, and history/commitment indexes. |
| 5 | [database/verify-staging.sql](file:///d:/ClientMind%20AI/database/verify-staging.sql) | **Read-only checkpoint** | Expect **0 rows** (confirms `0001`–`0004` + `0001a`–`0002a` state). |
| 6 | [0005_harden_businesses_rls.sql](file:///d:/ClientMind%20AI/database/migrations/0005_harden_businesses_rls.sql) | Single transaction | Drops `businesses_insert_authenticated` and revokes writes on 4 tenant tables. |
| 7 | [database/check-6.2C-after-0005.sql](file:///d:/ClientMind%20AI/database/check-6.2C-after-0005.sql) | **Read-only checkpoint** | Expect **0 rows** (confirms 22 policies and zero premature `service_role` grants before `0006`). |
| 8 | [0006_tenant_integrity.sql](file:///d:/ClientMind%20AI/database/migrations/0006_tenant_integrity.sql) | **Single transaction** (empty PG 17+ guard) | Fixes `memory_audit`/`notifications` FKs, adds `bank_status`, owner/portal/staff/document constraints, and composite interaction FKs. |
| 9 | [0007_service_operations.sql](file:///d:/ClientMind%20AI/database/migrations/0007_service_operations.sql) | **Single transaction** | Grants least-privilege `service_role` access, installs atomic workspace/invite RPCs, triggers, and replaces approval RPC with 6-arg `p_share` version. |
| 10 | [database/check-6.2C-final.sql](file:///d:/ClientMind%20AI/database/check-6.2C-final.sql) | **Read-only final verifier** | Expect **0 rows** across all 12 tables, 21 indexes, 11 functions, 22 policies, 14 triggers, 28 `0006` constraints, FK delete actions, and exact `service_role` table/column/RPC grants. |

---

## 3. Offline Verification & Test Results

All checks ran strictly offline without calling live Supabase, Groq, or Hindsight APIs:

| Check | Scope & Method | Result |
|---|---|---|
| `cd backend; .\.venv\Scripts\python.exe -m pytest -v` | Full offline backend suite (`test_activity.py`, `test_auth_and_rbac.py`, `test_continuity.py`, `test_health.py`, `test_memory.py`, `test_migrations.py`, `test_phase_621.py`, `test_security_hardening.py`, `test_staging_config.py`) | **75 passed, 0 failed, 0 skipped** in `9.99s` |
| `test_phase_621.py::test_project_issuer` | `ES256` and `RS256` valid issuer, wrong issuer (`401`), missing issuer (`401`), expired (`401`), invalid signature (`401`), JWKS error (`503`), wrong audience (`401`) | **14/14 PASSED** |
| `test_security_hardening.py` | `sign_out` admin client usage, `401`/`502` logout mapping, `ES256`/`RS256`/`HS256`, JWKS caching, unsigned/unsupported tokens, and 6-scenario tenant/role isolation matrix | **16/16 PASSED** |
| `test_phase_621.py` SQL static checks | Lexical delimiter/quote/paren balance, read-only verifier purity, exact table/index/function/policy/trigger/constraint inventory match across `verify-staging.sql`, `check-6.2C-after-0005.sql`, and `check-6.2C-final.sql` | **PASSED** (static text only; **does not constitute PostgreSQL runtime validation**) |
| `backend\staging_config.py` | Read-only local `.env` / `.env.local` alignment check | **5/5 checks OK** |

---

## 4. Next Controlled Step

Once approved by the operator, execute Steps 0–10 in the exact order listed in Section 2.3 on staging project `pekzbvylferbhtnpaysu`, halt immediately if any transaction fails or any verifier returns non-zero rows, and then proceed to live synthetic smoke verification (Phase 6.2D) before connecting the Next.js frontend.
