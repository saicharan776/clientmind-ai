# ClientMind AI — Phase 6.3.2C Backend Security Remediation Report

**Date:** 2026-12-17  
**Baseline Audited:** [phase-6.3.2B-backend-security-review.md](file:///d:/ClientMind%20AI/docs/phase-6.3.2B-backend-security-review.md)  
**Scope:** Remediate every `MEDIUM`, `LOW`, and `INFO` finding identified in Phase 6.3.2B without modifying database migrations, SQL privileges, frontend files, environment files, or live staging state.

---

## 1. Original Findings, Root Causes, and Code Changes

### 1.1 `MEDIUM-1`: Client Archive Bypass via `PATCH /api/v1/clients/{client_id}`
- **Root Cause:** `Profile` in [activity.py](file:///d:/ClientMind%20AI/backend/app/api/v1/activity.py) permitted `status: Literal["active", "inactive", "archived"]` for any staff role (`owner` or assigned `employee`). Setting `status='archived'` via `PATCH` left `deleted_at` as `NULL`, skipped revoking pending portal invitations and deleting `client_assignments`, and left the client accessible across lookup/memory routes while `dashboard` counts diverged (`status == 'archived'` counted as archived, `deleted_at is None` treated as active).
- **Code Changes:**
  - Restricted `Profile.status` to `Literal["active", "inactive"]` in [activity.py](file:///d:/ClientMind%20AI/backend/app/api/v1/activity.py), rejecting `status='archived'` via `PATCH` with HTTP `422`.
  - Guarded `edit()` (`PATCH /api/v1/clients/{client_id}`) to reject archived records (`409` if already archived) and append `.is_("deleted_at", "null").neq("status", "archived")` when supported by the query builder.
  - Enforced both `.is_("deleted_at", "null")` and `.neq("status", "archived")` (plus matching `client.status != "archived"` checks) across `list_clients_for_context`, `get_client_for_context`, `create_invitation`, `assign_employee_to_client`, and `get_dashboard_overview` in [supabase_client.py](file:///d:/ClientMind%20AI/backend/app/database/supabase_client.py) and [fakes.py](file:///d:/ClientMind%20AI/backend/tests/fakes.py).

### 1.2 `MEDIUM-2` & `LOW-1`: Non-Atomic Multi-Step Archival & Accepted Portal Membership Lifecycle
- **Root Cause:** `SupabaseWorkspaceRepository.archive_client` ran three sequential PostgREST calls (`clients.update`, `business_invitations.update`, `client_assignments.delete`). A failure after setting `deleted_at` returned `502`, yet retries hit `.is_("deleted_at", "null")` and returned `404` with invitations/assignments uncleaned. In addition, an already-accepted portal user's `business_members` row remained `status='active'` (`LOW-1`).
- **Code Changes in [supabase_client.py](file:///d:/ClientMind%20AI/backend/app/database/supabase_client.py) & [fakes.py](file:///d:/ClientMind%20AI/backend/tests/fakes.py):**
  - Added `_cleanup_archived_client_links` to (1) revoke pending portal `business_invitations`, (2) delete `client_assignments`, and (3) suspend the linked `role='client'` row in `business_members` (`status='suspended'`, using existing `0007` `GRANT UPDATE (status)` on `business_members`—blocking `GET /businesses/current` and `GET /clients` with `403` for the portal user without deleting audit/client history).
  - Implemented optimistic locking on `clients.update(...).is_("deleted_at", "null")` for concurrency safety, paired with **compensating rollback** (restoring `deleted_at=None, status=prev_status` and raising HTTP `502`) if any cleanup call fails with `APIError`—never silently accepting partial archival.
  - Added `_has_uncleaned_archive_links`: if a prior failure left `deleted_at` set AND residual links remain (e.g., outage prevented rollback), retrying `DELETE /api/v1/clients/{client_id}` completes cleanup and returns `ClientArchiveResponse`; otherwise repeated `DELETE` returns `None` (`404`).

### 1.3 `MEDIUM-3`: Dashboard Aggregation 50-Row Truncation & `get_business()` Error Handling
- **Root Cause:** `SupabaseWorkspaceRepository.get_dashboard_overview` calculated `pending_commitments_count`, `awaiting_approval_count`, and all `DashboardMemorySummary` counts in Python over `.limit(50)` rows, silently undercounting above 50 items. Additionally, `self.get_business(ctx.business_id)` sat outside `try ... except APIError`.
- **Code Changes in [supabase_client.py](file:///d:/ClientMind%20AI/backend/app/database/supabase_client.py) & [fakes.py](file:///d:/ClientMind%20AI/backend/tests/fakes.py):**
  - Wrapped `self.get_business(ctx.business_id)` in `try ... except APIError` (`502` on DB error, `404` if missing).
  - Paginated active client fetching in 1,000-row pages (`range`) and unified `active_client_ids` filtering (`deleted_at is None and status != 'archived'`).
  - Replaced `.limit(50)` Python counting with database-side `select("id", count="exact", head=True)` (`_exact_count`) for `recent_interactions_count`, `pending_commitments_count`, `awaiting_approval_count`, `memory.total_events`, `retained`, `recalled`, `reflected`, and `failed`, while keeping feed queries capped at `.limit(10)`.
  - Updated `InMemoryWorkspaceRepository.get_dashboard_overview` to evaluate optional seeded `interactions`/`commitments` lists without truncation.

### 1.4 `LOW-2`: Document Download Path Regex, Boolean/Int Check & Extension Normalization
- **Root Cause:** `download_document` in [activity.py](file:///d:/ClientMind%20AI/backend/app/api/v1/activity.py) used `re.match` with `$` (which matches trailing `\n`), `isinstance(expected_size, int)` (accepting `bool`), and allowed filename extension mismatch in `Content-Disposition`.
- **Code Changes:** Switched to `re.fullmatch`, added explicit `isinstance(expected_size, bool)` and `expected_size <= 0` guards, and ensured sanitized `safe_name` always ends with `.{file_type}`.

### 1.5 `LOW-3`: Unprojected Repository Responses Returning `token_hash`
- **Root Cause:** PostgREST `.insert()` and `.update()` on `business_invitations` defaulted to returning all columns (`*`), including `token_hash`, into FastAPI server memory before Pydantic stripped it.
- **Code Changes:** Defined `_INVITATION_SAFE_COLUMNS = "id,business_id,email,role,client_id,status,expires_at"` in [supabase_client.py](file:///d:/ClientMind%20AI/backend/app/database/supabase_client.py) and applied `.select(_INVITATION_SAFE_COLUMNS)` across `create_invitation`, `list_invitations`, `revoke_invitation`, and `_cleanup_archived_client_links`.

### 1.6 `INFO-1`: Commitment Rejection Status and Approval Metadata
- **Clarification & Verification:** Documented in `approve_commitment` ([activity.py](file:///d:/ClientMind%20AI/backend/app/api/v1/activity.py)) that under the `0001`–`0008` `commitments` schema, `"approve"` sets `status='approved'` and `"reject"` sets `status='cancelled'`, while recording `approved_by` and `approved_at` for both owner decisions.

---

## 2. Files Modified and Created

### Modified Files
- [activity.py](file:///d:/ClientMind%20AI/backend/app/api/v1/activity.py) — Restricted `Profile.status` to `Literal["active", "inactive"]`, added archived guard on `edit()`, clarified `approve_commitment` semantics, and hardened `download_document` (`re.fullmatch`, boolean/int guard, extension check).
- [supabase_client.py](file:///d:/ClientMind%20AI/backend/app/database/supabase_client.py) — Added `_INVITATION_SAFE_COLUMNS` projections, `status != 'archived'` consistency filters, `archive_client` compensating rollback + recovery + portal member suspension, and `get_dashboard_overview` `count="exact"` DB aggregates + `get_business` error handling.
- [fakes.py](file:///d:/ClientMind%20AI/backend/tests/fakes.py) — Aligned `InMemoryWorkspaceRepository` archival (`status != 'archived'`, portal membership suspension) and dashboard interaction/commitment filtering.

### Created Files
- [test_phase_632c_remediation.py](file:///d:/ClientMind%20AI/backend/tests/test_phase_632c_remediation.py) — Added 5 security remediation regression test suites with a stateful PostgREST double supporting exact counts, failure injection, projections, and filters.
- [phase-6.3.2C-security-remediation-report.md](file:///d:/ClientMind%20AI/docs/phase-6.3.2C-security-remediation-report.md) — This report (including migration proposal below; no migration created or executed).

---

## 3. Tests Added and Execution Results

### New Regression Tests in [test_phase_632c_remediation.py](file:///d:/ClientMind%20AI/backend/tests/test_phase_632c_remediation.py)
1. `test_client_archive_bypass_blocked_and_portal_suspended` — Verifies `PATCH` `status='archived'` returns `422` for employee and owner while valid `active`/`inactive` edits pass; verifies post-`DELETE` denial (`403`/`404`) across portal, client, activity, memory recall, invites, and assignments, portal `business_members` suspension (`GET /businesses/current` -> `403`), and owner `memory_audit` retention vs employee exclusion.
2. `test_supabase_archive_atomicity_compensation_retry_and_concurrency` — Injects `APIError` failures at each cleanup step (`business_invitations`, `client_assignments`, `business_members`), verifying rollback + `502`, safe retry recovery, stranded partial-archive recovery, repeated archive returning `None` (`404`), and concurrent archival locking.
3. `test_dashboard_overview_exact_counts_over_50_and_error_handling` — Tests `65` pending/awaiting commitments and `70` `memory_audit` rows + `12` interactions + archived/cross-business records, verifying exact non-truncated aggregates, `10`-row feeds, employee scoping, and `502` handling when `businesses` or `memory_audit` raises `APIError`.
4. `test_invitation_projection_filter_and_error_handling` — Verifies `_INVITATION_SAFE_COLUMNS` projection across `create_invitation`, `list_invitations`, and `revoke_invitation`, `?status=` filtering, and `502` on `APIError`.
5. `test_storage_edge_cases_and_commitment_rejection` — Verifies `.pdf` suffix enforcement on `spoofed.exe`, `\n` rejection on `storage_path`, `bool` rejection on `file_size_bytes`, storage exception/`not-bytes` `502`, pending `decision='reject'` -> `status='cancelled'` with `approved_by`/`approved_at`, and `APIError` -> `502`.

### Complete Verification Results
- **Offline Backend Suite** (`cd backend; .venv\Scripts\python.exe -B tests/run_offline.py`):
  - **Exit code:** `0`
  - **Result:** **`103 passed, 1 warning in 14.45s`** (`StarletteDeprecationWarning` from `fastapi/testclient.py`)
  - **Network Guard:** **`Blocked network attempts: 0`**
- **Bytecode Compilation** (`backend\.venv\Scripts\python.exe -B -m compileall -q backend\app backend\tests`):
  - **Exit code:** `0`
- **Untouched Scope Confirmed:** Timestamp verification confirmed `database/` files (`backup-staging.ps1`, `check-6.2C-final.sql`, migrations `0001`–`0008`), `frontend/`, and `.env*` files were untouched. Zero live Supabase, Groq, or Hindsight calls were executed.

---

## 4. Database Migration Proposal (Future Phase — Not Created or Executed)

While the Phase 6.3.2C application-layer safeguards (compensating rollback + `_has_uncleaned_archive_links` recovery) eliminate silent partial archival on top of migrations `0001`–`0008`, true single-transaction atomicity at the PostgreSQL level requires one small future RPC migration:

1. **Proposed Function (`public.archive_client_workspace`):**
   - `CREATE FUNCTION public.archive_client_workspace(p_business uuid, p_client uuid, p_actor uuid) RETURNS SETof public.clients LANGUAGE plpgsql SECURITY INVOKER SET search_path = ''`
   - Locks the active owner membership (`business_members` where `role = 'owner'` and `status = 'active'`) `FOR SHARE`, updates `public.clients` (`status = 'archived'`, `deleted_at = timezone('utc', now())`) where `deleted_at IS NULL`, revokes `pending` `public.business_invitations` for `(p_business, p_client)`, deletes matching `public.client_assignments`, suspends any linked `role = 'client'` membership in `public.business_members`, and returns the updated client row—all inside one atomic DB transaction.
   - `REVOKE ALL ... FROM public, anon, authenticated, service_role; GRANT EXECUTE ... TO service_role;`
2. **Optional Schema Integrity Check Constraint:**
   - `ALTER TABLE public.clients ADD CONSTRAINT client_archive_consistency CHECK ((deleted_at IS NULL) = (status <> 'archived'));` (after confirming zero legacy drift).

---

## 5. Remaining Risks & Final Decision

- **Remaining Operational Risks:**
  - Until the proposed `archive_client_workspace` RPC is applied in a future authorized migration, `archive_client` performs multi-request PostgREST cleanup with compensating rollback and retry recovery; a total DB/network drop simultaneously during cleanup AND rollback still relies on retrying `DELETE /api/v1/clients/{client_id}` to finish cleanup.
  - All 103 backend tests run offline against in-memory/stateful doubles; live Supabase PostgREST queries (`count="exact"` with `head=True`, `.update(...).select(...)` `Prefer: return=representation`, `business_members` status suspension), live Storage downloads, and live Groq/Hindsight connectivity await controlled staging verification.

**Final Decision:** **CONDITIONAL GO**

All Phase 6.3.2B code and security findings (`MEDIUM-1`, `MEDIUM-2`, `MEDIUM-3`, `LOW-1`, `LOW-2`, `LOW-3`, `INFO-1`) and regression test gaps are resolved and verified (`103 passed, 0 failed, 0 blocked network attempts`). The implementation is ready for controlled live staging integration testing and optional future atomic-RPC migration (`archive_client_workspace`), which remains the sole live verification condition before production deployment.
