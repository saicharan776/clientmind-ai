# ClientMind AI — Phase 6.3.2B Independent Backend Security and Code Review

**Date:** 2026-12-17  
**Scope:** Independent read-only security and code audit of the six Phase 6.3.2A backend endpoints across [clients.py](file:///d:/ClientMind%20AI/backend/app/api/v1/clients.py), [dashboard.py](file:///d:/ClientMind%20AI/backend/app/api/v1/dashboard.py), [businesses.py](file:///d:/ClientMind%20AI/backend/app/api/v1/businesses.py), [activity.py](file:///d:/ClientMind%20AI/backend/app/api/v1/activity.py), [router.py](file:///d:/ClientMind%20AI/backend/app/api/v1/router.py), [deps.py](file:///d:/ClientMind%20AI/backend/app/api/deps.py), [security.py](file:///d:/ClientMind%20AI/backend/app/core/security.py), [hindsight_service.py](file:///d:/ClientMind%20AI/backend/app/services/hindsight_service.py), [business.py](file:///d:/ClientMind%20AI/backend/app/schemas/business.py), [repository.py](file:///d:/ClientMind%20AI/backend/app/database/repository.py), [supabase_client.py](file:///d:/ClientMind%20AI/backend/app/database/supabase_client.py), [fakes.py](file:///d:/ClientMind%20AI/backend/tests/fakes.py), [test_phase_632a_apis.py](file:///d:/ClientMind%20AI/backend/tests/test_phase_632a_apis.py), and database migrations `0001`–`0008`.

**Restrictions Respected:** Zero source code modifications, zero SQL writes or migrations, zero live Supabase/Groq/Hindsight calls, and zero deployments or environment edits.

---

## 1. Executive Summary

All six Phase 6.3.2A endpoints enforce server-derived tenant identity (`WorkspaceContext` from verified JWT + `business_members` lookup), role-based access control, and business-scoped filtering, and are compatible with the existing PostgreSQL schema and `service_role` table/column grants in migrations `0001`–`0008`. No `CRITICAL` or `HIGH` tenant-isolation, privilege-escalation, or secret-exposure vulnerabilities were found in the six new endpoints.

However, independent inspection identified **3 `MEDIUM`**, **3 `LOW`**, and **1 `INFO`** findings—including a `status='archived'` bypass via the pre-existing `PATCH /api/v1/clients/{client_id}` endpoint, non-atomic 3-step cleanup during client archival, silent 50-row truncation and an unwrapped `get_business()` call in `SupabaseWorkspaceRepository.get_dashboard_overview`, and notable offline test coverage gaps where `SupabaseWorkspaceRepository` implementations and `InMemoryWorkspaceRepository` dashboard feeds are only partially exercised.

**Final Verdict:** **CONDITIONAL GO**

---

## 2. Endpoint-by-Endpoint Findings

### 2.1 Client Archival — `DELETE /api/v1/clients/{client_id}`
- **Authorization & Lookup Paths:** Protected by `require_roles("owner")`; employees and portal clients receive HTTP `403`. `list_clients_for_context` and `get_client_for_context` (used by `authorize_client_access` across `GET /clients/{id}`, `Scope` in `activity.py`, and `MemoryService._authorize_client`) all filter `.is_("deleted_at", "null")`. Once `deleted_at` is set:
  - Archived clients are excluded from `GET /api/v1/clients`, `GET /api/v1/clients/{id}`, `activity.py` routes (`403`), and `/memory/retain|recall|reflect` (`403` + `memory_audit` denied row).
  - `client_assignments` rows are deleted, removing employee access to those clients in `GET /api/v1/memory/audit` and `GET /api/v1/dashboard/overview`.
  - Pending portal invitations (`client_id`, `status='pending'`) are set to `'revoked'`.
  - `interactions`, `documents`, `commitments`, and `memory_audit` records are preserved.
  - Repeated `DELETE` calls check `.is_("deleted_at", "null")` and return `404` safely.
- **Findings Identified:**
  - **[MEDIUM-1]** Pre-existing `PATCH /api/v1/clients/{client_id}` (`Profile` in [activity.py](file:///d:/ClientMind%20AI/backend/app/api/v1/activity.py#L61-L69)) accepts `status: Literal["active", "inactive", "archived"]` from any staff user (`owner` or assigned `employee`). Setting `status='archived'` via `PATCH` leaves `deleted_at = NULL`, does not revoke pending portal invitations or remove `client_assignments`, and leaves the client accessible via `get_client_for_context` and dashboard active feeds while `archived_count` counts `status == 'archived'`.
  - **[MEDIUM-2]** `SupabaseWorkspaceRepository.archive_client` ([supabase_client.py](file:///d:/ClientMind%20AI/backend/app/database/supabase_client.py#L722-L766)) executes three sequential PostgREST HTTP requests (`clients.update`, `business_invitations.update`, `client_assignments.delete`) outside a single DB transaction. If Step 1 sets `deleted_at` and Step 2 or Step 3 fails with `APIError` (`502`), retrying `DELETE /api/v1/clients/{client_id}` sees `deleted_at IS NOT NULL` and returns `404`, leaving pending portal invitations and `client_assignments` uncleaned.
  - **[LOW-1]** Already-accepted portal users retain `business_members.status = 'active'` (`role='client'`) and `clients.portal_user_id`. All client/activity/document/memory endpoints return `403`/`[]` via `deleted_at IS NULL`, but the portal user can still query `GET /api/v1/businesses/current` (business name/slug/`bank_status`) and `GET /api/v1/clients` (`[]`).

### 2.2 Dashboard Overview — `GET /api/v1/dashboard/overview`
- **Authorization & Scoping:** Enforces `require_roles("owner", "employee")` (`client` role receives `403`) and validates `business_id` from `WorkspaceContext`. For `employee`, queries `client_assignments` for `(business_id, user_id)`; if empty, returns zeroed counts and empty feeds immediately. Otherwise filters `clients`, `interactions`, `commitments`, and `memory_audit` with `.in_(..., assigned_ids)`, isolating unassigned clients and business-level (`client_id IS NULL`) `memory_audit` events (`create_bank`).
- **Archived-Client Handling:** Computes `active`, `inactive`, and `archived` client counts, excludes `deleted_at IS NOT NULL` clients from `active_client_ids` when querying `recent_interactions` and `upcoming_commitments`, and preserves historical `memory_audit` visibility for owners (while deleted `client_assignments` exclude archived clients from employees).
- **Findings Identified:**
  - **[MEDIUM-3]** In [supabase_client.py](file:///d:/ClientMind%20AI/backend/app/database/supabase_client.py#L777-L932):
    1. `commitment_query` and `audit_query` fetch `.limit(50)` and calculate `pending_commitments_count`, `awaiting_approval_count`, and all `DashboardMemorySummary` counts (`total_events`, `retained`, `recalled`, `reflected`, `failed`) in Python from at most 50 rows—silently undercounting once a workspace exceeds 50 pending commitments or 50 audit entries.
    2. `self.get_business(ctx.business_id)` on line `777` is outside the `try ... except APIError` block (`822`–`894`), so a PostgREST `APIError` there raises an unhandled `500` instead of `502`.
    3. `recent_interactions_count` uses `count="exact"` across all historical interactions for `active_client_ids` rather than a bounded recent window (though returned items are capped at 10).
    4. `active_client_ids` checks `deleted_at is None` without excluding `status == 'archived'` (interacts with MEDIUM-1).

### 2.3 Commitment Approval — `POST /api/v1/clients/{client_id}/commitments/{commitment_id}/approval`
- **Security & Concurrency:** Runs through `Scope` (`authorize_client_access` checks active business + client access + `deleted_at IS NULL`) and then explicitly checks `s.ctx.role == "owner"` (`403` for employees and portal clients). Performs an atomic conditional update on `commitments` filtered by `business_id`, `client_id`, `id`, `requires_approval=True`, and `status IN ('pending', 'awaiting_approval')`, writing `approved_by=s.user` and `approved_at=now_iso`.
- **Duplicate / Concurrent Behavior:** Only the winning request matches the pending state; subsequent or concurrent requests update 0 rows, inspect the current row (`business_id` + `client_id` scoped), and return `404` if absent/cross-tenant or `409` if `requires_approval=False` or already reviewed (`approved`/`cancelled`). `APIError` maps cleanly to `502`.
- **`POST /commitments` Creation:** `Task` validates `description` (`max_length=4000`) and `requires_approval: bool = False`, setting `status="awaiting_approval"` when `requires_approval=True` and `"pending"` otherwise. `PATCH /commitments/{item}` continues enforcing `.eq("requires_approval", False)` so staff cannot bypass owner approval.
- **Informational Finding:**
  - **[INFO-1]** On `decision="reject"`, existing `0001`–`0008` schema constraints map rejection to `status="cancelled"` while populating `approved_by` and `approved_at` (preserving actor and timestamp without adding columns). Additionally, once a commitment with `requires_approval=True` is approved (`status='approved'`), `PATCH /commitments/{item}` cannot transition it to `'completed'` because `PATCH` filters `requires_approval=False`.

### 2.4 Invitations — `GET /api/v1/businesses/current/invitations` & `POST .../invitations/{invitation_id}/revoke`
- **Security & Integrity:** Both endpoints require `require_roles("owner")` (`403` for employee/client/cross-business header).
  - `list_invitations` explicitly projects `"id,business_id,email,role,client_id,status,expires_at"` scoped by `business_id` and returns `InvitationResponse` (`invite_token=None`, `token_hash` never queried or present in the model).
  - `revoke_invitation` uses an atomic conditional update `.eq("id", ...).eq("business_id", ...).eq("status", "pending")` setting `{"status": "revoked"}`, returning `404` for cross-business/missing IDs and `409` for `accepted`, `revoked`, or `expired` invitations. Repeated revocation returns `409` safely.
- **Finding Identified:**
  - **[LOW-3]** `revoke_invitation` (and `create_invitation`) issue PostgREST `.update(...)` / `.insert(...)` without a column projection on the returned representation, causing PostgREST to include `token_hash` in the internal HTTP response between Supabase and FastAPI before `InvitationResponse.model_validate(...)` drops it (`extra='ignore'`). HTTP API clients never receive `token_hash` or `invite_token` from `list`/`revoke`.

### 2.5 Secure Document Download — `GET /api/v1/clients/{client_id}/documents/{document_id}/download`
- **Authorization & Portal Gating:** `Scope` enforces business membership, client access (assigned employee / owner / linked portal client), and `deleted_at IS NULL`. The document lookup filters `business_id`, `client_id`, and `id` (`404` if absent/cross-client). When `role == "client"`, explicitly requires `is_shared_with_client=True` AND `extraction_status='verified'`, else returns `403`.
- **Path, Integrity, and Header Hardening:**
  - Rejects `".."` or `"\\"` and validates `storage_path` against `^{business_id}/{client_id}/{uuid_v4_hex}.{file_type}$` before calling Storage.
  - Verifies `file_type in DOCUMENT_TYPES` (`pdf`, `docx`, `txt`).
  - Downloads via backend-only `service_role` Storage client, wraps storage failures as generic HTTP `502` (`"Document storage unavailable"`), validates `isinstance(raw, (bytes, bytearray))`, exact `file_size_bytes`, and exact SHA-256 hex digest before returning bytes.
  - Sanitizes `file_name` via `re.sub(r"[^A-Za-z0-9._-]+", "_", raw_name).strip("._")` with fallback `document.{file_type}`, preventing path/CRLF/quote injection in `Content-Disposition: attachment; filename="..."`.
  - Sets `media_type=DOCUMENT_TYPES[file_type]`, `X-Content-Type-Options: nosniff`, and `Cache-Control: no-store`.
- **Findings Identified:**
  - **[LOW-2]** Line `374` uses `re.match(expected_pattern, storage_path)` where `$` matches before a trailing newline `\n` (`re.fullmatch` is stricter, though `0006` DB `document_path` constraint prevents malformed values at write time). Also, buffering the full object in memory (capped at 5 MB by `0006` `document_size` and upload validation) is intentional to verify SHA-256 before serving bytes, creating an expected `<= 5 MB * concurrent_downloads` memory ceiling. In addition, line `389` checks `isinstance(expected_size, int)` (`bool` is a subclass of `int` in Python, though DB `BIGINT > 0` prevents booleans).

---

## 3. Security Vulnerabilities Summary & Severity Classification

| ID | Severity | Component / Location | Summary |
| --- | --- | --- | --- |
| `MEDIUM-1` | **MEDIUM** | `PATCH /api/v1/clients/{client_id}` ([activity.py](file:///d:/ClientMind%20AI/backend/app/api/v1/activity.py#L61-L69)) & `get_dashboard_overview` | Assigned employee/owner can set `status='archived'` via `PATCH` leaving `deleted_at=NULL`, keeping client accessible and assignments/invites active while skewing archived counts. |
| `MEDIUM-2` | **MEDIUM** | `SupabaseWorkspaceRepository.archive_client` ([supabase_client.py](file:///d:/ClientMind%20AI/backend/app/database/supabase_client.py#L722-L766)) | Non-atomic 3-request archival (`clients` -> `business_invitations` -> `client_assignments`); failure after Step 1 causes retries to return `404` and leaves invitations/assignments uncleaned. |
| `MEDIUM-3` | **MEDIUM** | `SupabaseWorkspaceRepository.get_dashboard_overview` ([supabase_client.py](file:///d:/ClientMind%20AI/backend/app/database/supabase_client.py#L777-L932)) | `commitments` & `memory_audit` counts computed from `.limit(50)` rows silently truncate totals above 50; `get_business()` is outside `try/except APIError` (risking `500` instead of `502`). |
| `LOW-1` | **LOW** | `archive_client` / `get_workspace_context` | Accepted portal user's `business_members` row (`role='client'`) stays `'active'` after client archive (all client data returns `403`/`[]`, but `GET /businesses/current` remains accessible). |
| `LOW-2` | **LOW** | `download_document` ([activity.py](file:///d:/ClientMind%20AI/backend/app/api/v1/activity.py#L374-L397)) | Regex `$` vs `re.fullmatch` on `storage_path`, `isinstance(..., int)` vs `bool`, and un-reconciled `file_name` extension vs `file_type` (`nosniff` + `attachment` mitigates). |
| `LOW-3` | **LOW** | `revoke_invitation` / `create_invitation` ([supabase_client.py](file:///d:/ClientMind%20AI/backend/app/database/supabase_client.py#L422-L433)) | Unprojected PostgREST `.update()`/`insert()` returns `token_hash` into server memory before `InvitationResponse.model_validate` strips it from HTTP responses. |
| `INFO-1` | **INFO** | `approve_commitment` / `progress` ([activity.py](file:///d:/ClientMind%20AI/backend/app/api/v1/activity.py#L191-L235)) | Rejections map to `status='cancelled'` with `approved_by`/`approved_at` populated; approved (`requires_approval=True`) commitments have no `PATCH` transition to `'completed'`. |

---

## 4. Missing Test Coverage

### Offline Verification Run Executed During Audit
- **Test Suite:** `cd backend; .venv\Scripts\python.exe -B tests/run_offline.py` -> **98 passed, 1 warning in 45.42s**, **`Blocked network attempts: 0`**.
- **OpenAPI Registration Check:** Confirmed **36 paths** registered in `app.openapi()`, including all 6 Phase 6.3.2A routes with expected HTTP methods and `200`/`422` response schemas.

### Genuine Coverage Gaps Identified (Not Modified Per Audit Rules)
1. **Direct `SupabaseWorkspaceRepository` unit coverage is incomplete:** [test_phase_632a_apis.py](file:///d:/ClientMind%20AI/backend/tests/test_phase_632a_apis.py#L458-L493) tests only `SupabaseWorkspaceRepository.list_invitations` and its `APIError` -> `502` mapping. No offline unit tests exercise `SupabaseWorkspaceRepository.archive_client`, `SupabaseWorkspaceRepository.revoke_invitation`, or `SupabaseWorkspaceRepository.get_dashboard_overview` (including `assigned_ids` empty branch, `active_client_ids` filtering, and `APIError` handling).
2. **`InMemoryWorkspaceRepository` diverges from `SupabaseWorkspaceRepository` ([fakes.py](file:///d:/ClientMind%20AI/backend/tests/fakes.py#L243-L613)):**
   - `InMemoryWorkspaceRepository.get_dashboard_overview` hardcodes `recent_interactions_count=0`, `recent_interactions=[]`, `pending_commitments_count=0`, `awaiting_approval_count=0`, and `upcoming_commitments=[]`, so endpoint tests did not validate active-vs-archived interaction/commitment filtering in the dashboard feed.
   - `InMemoryWorkspaceRepository.create_invitation` and `assign_employee_to_client` omit `deleted_at is None` checks present in `SupabaseWorkspaceRepository`.
3. **Untested endpoint branches in `test_phase_632a_apis.py`:**
   - `POST /commitments/{commitment_id}/approval` with `{"decision": "reject"}` on a pending (`requires_approval=True`) row returning `200` with `status='cancelled'`, plus `APIError` -> `502`.
   - `MagicMock` tests in `test_commitment_approval_and_task_creation` and `test_secure_document_download_rbac_and_integrity` do not assert exact `.eq("business_id", ...)` / `.eq("client_id", ...)` query filter parameters.
   - `GET /businesses/current/invitations?status=pending` query parameter filtering (`status_filter`).
   - `GET /clients/{client_id}/documents/{document_id}/download` failures when `storage.download()` raises an exception (`502`), returns non-bytes (`502`), or `file_type` is invalid (`502`), and header assertions for quotes/newlines in `file_name`.
   - Post-archival behavioral tests verifying that `POST /memory/recall`, `POST /memory/reflect`, `GET /clients/{id}/activity`, and `GET /clients/{id}/documents/{doc}/download` return `403` after `DELETE /clients/{id}`, and that employee `GET /memory/audit` excludes the archived client while owner `GET /memory/audit` preserves historical audit rows.
4. **Live Staging Integration:** All 98 tests use offline fakes/mocks; live Supabase PostgREST queries, column grants, `service_role` Storage downloads, and RLS interactions remain unverified until controlled live staging tests are authorized.

---

## 5. Database Compatibility (Migrations `0001`–`0008`)

Checked all implemented SQL operations against [0001_initial_schema.sql](file:///d:/ClientMind%20AI/database/migrations/0001_initial_schema.sql), [0004_document_identity.sql](file:///d:/ClientMind%20AI/database/migrations/0004_document_identity.sql), [0006_tenant_integrity.sql](file:///d:/ClientMind%20AI/database/migrations/0006_tenant_integrity.sql), [0007_service_operations.sql](file:///d:/ClientMind%20AI/database/migrations/0007_service_operations.sql), and [0008_inviter_lifecycle_and_atomic_ops.sql](file:///d:/ClientMind%20AI/database/migrations/0008_inviter_lifecycle_and_atomic_ops.sql):

| Table / Object | Operations Used by Phase 6.3.2A | `0007` Grant / `0006` Constraint Compatibility |
| --- | --- | --- |
| `public.clients` | `SELECT`, `UPDATE (deleted_at, status)` | Compatible (`SELECT`, `UPDATE` granted to `service_role`; `status='archived'` allowed by check constraint; `deleted_at` nullable). |
| `public.business_invitations` | `SELECT`, `UPDATE (status)` | Compatible (`SELECT`, `UPDATE (status, accepted_at)` granted to `service_role`; `trg_business_invitations_updated_at` sets `NEW.updated_at` inside `BEFORE UPDATE` trigger without requiring `UPDATE` grant on `updated_at`). |
| `public.client_assignments` | `SELECT`, `DELETE` | Compatible (`SELECT`, `DELETE` granted to `service_role`). |
| `public.commitments` | `SELECT`, `INSERT`, `UPDATE (status, approved_by, approved_at)` | Compatible (`SELECT`, `INSERT`, `UPDATE` granted to `service_role`; `approved_by` satisfies `commitment_approver` FK `(business_id, approved_by) -> business_members(business_id, user_id)`; `'awaiting_approval'`, `'approved'`, `'cancelled'` all in status check constraint). |
| `public.interactions` | `SELECT` (`count="exact"`) | Compatible (`SELECT` granted to `service_role`). |
| `public.memory_audit` | `SELECT` | Compatible (`SELECT` granted to `service_role`; `audit_client` `ON DELETE RESTRICT` respected since clients are soft-archived, never hard-deleted). |
| `public.documents` & `storage.objects` | `SELECT` + `storage.from_("client-documents").download(...)` | Compatible (`SELECT` granted to `service_role`; `file_sha256` `NOT NULL`, `document_path` and `document_approval` constraints enforced by `0006`). |

---

## 6. Required Corrections

### Required Before Production / Full Integration (Recommended in Next Hardening Step)
1. **Close `PATCH /clients/{id}` archive bypass (`MEDIUM-1`):** Remove `'archived'` from `Profile.status` in [activity.py](file:///d:/ClientMind%20AI/backend/app/api/v1/activity.py#L62) (restrict `PATCH` to `Literal["active", "inactive"]` and require `DELETE /clients/{id}` for archival), and filter `status != 'archived'` alongside `deleted_at is None` in `get_dashboard_overview`.
2. **Fix dashboard aggregation & error handling (`MEDIUM-3`):** Move `self.get_business(ctx.business_id)` inside the `try ... except APIError` block in `get_dashboard_overview`, and replace `.limit(50)` slice-counting with `count="exact"` (or bounded/RPC aggregation) so workspaces with `>50` pending commitments or `memory_audit` rows report accurate counts.
3. **Make client archival recovery-safe (`MEDIUM-2`):** Update `archive_client` (either via a future transactional RPC when schema edits are permitted, or idempotent cleanup of pending invitations and `client_assignments` when re-archiving an already-`deleted_at` client if partial failure occurred) so retries do not orphan assignments or pending portal invites.
4. **Add missing offline regression tests:** Add unit tests for `SupabaseWorkspaceRepository` (`archive_client`, `revoke_invitation`, `get_dashboard_overview`), pending rejection (`decision='reject'`), `status_filter`, storage download exceptions, post-archive memory/audit isolation, and exact PostgREST filter assertions.

### Optional Defense-in-Depth Hardening (`LOW`)
- Use `re.fullmatch` in `download_document` and `not isinstance(expected_size, bool)` check ([activity.py](file:///d:/ClientMind%20AI/backend/app/api/v1/activity.py#L374-L390)).
- Decide whether archiving a client should also suspend an exclusively client-role `business_members` membership (`status='suspended'`).

---

## 7. Audit Verdict

**CONDITIONAL GO**

The Phase 6.3.2A implementation satisfies multi-tenant isolation, RBAC boundaries, document checksum/path/sharing enforcement, invitation secret protection, atomic commitment/invitation state transitions, and compatibility with migrations `0001`–`0008` without critical or high-severity flaws. It is safe to proceed to the targeted hardening fixes (`MEDIUM-1` through `MEDIUM-3` + test coverage additions) and subsequent controlled integration testing once those conditions are tracked and resolved.
