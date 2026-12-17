# ClientMind AI — Phase 6.3.1: Backend API Completion Audit & Implementation Plan

**Date:** 17 December 2026 (`2026-12-17T10:15+05:30`)  
**Scope:** Audit & implementation plan only (zero source code modified, zero SQL executed, zero migrations created, zero `.env*` changes, zero live API calls, zero deployments).  
**Recommendation for Phase 6.3.1 Implementation:** **`CONDITIONAL GO`** *(Endpoints 1–5 and 7 require **zero database changes** and are ready for immediate offline-tested implementation. Endpoint 6 (`Notifications`) requires a new forward migration `0009` to grant `service_role` access on `public.notifications` — wait for separate migration approval before live execution against staging.)*

---

## 1. Existing API Inventory (`/api/v1`)

| Router | Existing Endpoints | Auth / Role Enforcement |
|---|---|---|
| [health.py](file:///d:/ClientMind%20AI/backend/app/api/v1/health.py) | `GET /health`, `GET /health/ready` | Public liveness & non-secret config check |
| [auth.py](file:///d:/ClientMind%20AI/backend/app/api/v1/auth.py) | `POST /auth/register`, `POST /auth/login`, `POST /auth/password-recovery`, `POST /auth/logout`, `GET /auth/me` | `anon` login/signup; `get_current_user` (Bearer JWT `ES256`/`HS256` with `iss`/`aud`/`exp`/`sub`/`email`) |
| [businesses.py](file:///d:/ClientMind%20AI/backend/app/api/v1/businesses.py) | `POST /businesses`, `POST /businesses/current/retry-bank`, `GET /businesses/current`, `GET /businesses/current/members`, `POST /businesses/current/invitations`, `POST /businesses/invitations/accept`, `POST /businesses/current/assignments`, `DELETE /businesses/current/assignments/{client_id}/{user_id}`, `PATCH /businesses/current/members/{user_id}` | `get_workspace_context` / `require_roles("owner")` |
| [clients.py](file:///d:/ClientMind%20AI/backend/app/api/v1/clients.py) | `GET /clients`, `POST /clients`, `GET /clients/{client_id}`, `GET /clients/{client_id}/memories` | `get_workspace_context` / `require_roles("owner","employee")` / `authorize_client_access` |
| [activity.py](file:///d:/ClientMind%20AI/backend/app/api/v1/activity.py) | `PATCH /clients/{client_id}`, `GET /clients/{client_id}/activity`, `GET /clients/{client_id}/summary`, `POST /clients/{client_id}/interactions`, `POST /clients/{client_id}/retry/{item}`, `POST /clients/{client_id}/commitments`, `PATCH /clients/{client_id}/commitments/{item}`, `POST /clients/{client_id}/documents`, `POST /clients/{client_id}/documents/{item}/approve`, `POST /clients/{client_id}/ask` | `authorize_client_access`; `s.staff()` blocks `client` role on writes/AI ask |
| [memory.py](file:///d:/ClientMind%20AI/backend/app/api/v1/memory.py) | `POST /memory/retain`, `POST /memory/recall`, `POST /memory/reflect`, `GET /memory/audit` | `require_roles(...)` + `MemoryService._authorize_client` |

---

## 2. Database Compatibility Findings (`0001`–`0008` & `check-6.2C-final.sql`)

| Capability | Database Support Status | Compatibility Note |
|---|---|---|
| **1. `DELETE /clients/{id}`** | **Supported without DDL** (Soft delete/archive only) | `service_role` has `UPDATE` on `public.clients` (`deleted_at`, `status`), `DELETE` on `client_assignments`, and `UPDATE (status, accepted_at)` on `business_invitations`. `service_role` has **no** `DELETE` on `public.clients` and `memory_audit.audit_client` enforces `ON DELETE RESTRICT`. |
| **2. `GET /dashboard/overview`** | **Supported without DDL** | `service_role` holds `SELECT` on `clients`, `interactions`, `documents`, `commitments`, `memory_audit`, `business_members`, `client_assignments`, `business_invitations`. |
| **3. Commitment approval/rejection** | **Supported without DDL** | `service_role` holds `UPDATE` on all columns of `public.commitments`; `status` CHECK allows `'approved'`, `'cancelled'`; `commitment_approver` FK links `(business_id, approved_by)` to `business_members`. |
| **4. Invitation listing** | **Supported without DDL** | `service_role` holds `SELECT` on `public.business_invitations`. |
| **5. Invitation revocation** | **Supported without DDL** (Status transition only) | `service_role` has `UPDATE (status, accepted_at)` on `business_invitations` (no `DELETE`), matching `status='revoked'`. |
| **6. Notifications list & update** | **REQUIRES NEW MIGRATION (`0009`)** | `0001a` revoked all privileges on `public.notifications`, `0007` intentionally granted **zero** privileges to `service_role` on `notifications`, and [check-6.2C-final.sql](file:///d:/ClientMind%20AI/database/check-6.2C-final.sql#L288-L315) asserts zero `service_role` access on `notifications`. |
| **7. Document download** | **Supported without DDL** | `service_role` holds `SELECT` on `public.documents` and `storage.objects` (`client-documents` Storage API `download`/`create_signed_url`). |

---

## 3. Authorization Matrix Across Proposed Endpoints

| Endpoint | Owner | Employee | Client Portal | Unassigned / Cross-Biz / Anon |
|---|---|---|---|---|
| `DELETE /api/v1/clients/{client_id}` | Allow (`200`/`204`, soft-archive) | Deny (`403`) | Deny (`403`) | Deny (`401`/`403`/`404`) |
| `GET /api/v1/dashboard/overview` | Allow (all biz clients) | Allow (assigned clients only) | Deny (`403`) | Deny (`401`/`403`) |
| `POST /api/v1/clients/{client_id}/commitments/{commitment_id}/approval` | Allow (`approve`/`reject`) | Deny (`403`) | Deny (`403`) | Deny (`401`/`403`/`409`) |
| `GET /api/v1/businesses/current/invitations` | Allow | Deny (`403`) | Deny (`403`) | Deny (`401`/`403`) |
| `POST /api/v1/businesses/current/invitations/{invitation_id}/revoke` | Allow | Deny (`403`) | Deny (`403`) | Deny (`401`/`403`/`404`/`409`) |
| `GET /api/v1/notifications` & `PATCH /api/v1/notifications/{notification_id}` | Own (`user_id=ctx.user_id`) | Own (`user_id=ctx.user_id`) | Own (`user_id=ctx.user_id`) | Cross-user/biz -> `404`/`403`; Anon -> `401` |
| `GET /api/v1/clients/{client_id}/documents/{document_id}/download` | Allow (any active client) | Assigned clients only | Verified & `is_shared_with_client=TRUE` only | Deny (`401`/`403`/`404`) |

*(All business scoping is resolved strictly server-side via `get_workspace_context`, validating `X-Business-Id` against `business_members WHERE status='active'`.)*

---

## 4. Proposed Endpoint Contracts

### 4.1 `DELETE /api/v1/clients/{client_id}` ([clients.py](file:///d:/ClientMind%20AI/backend/app/api/v1/clients.py))
- **Status:** Missing. **Authorization:** `require_roles("owner")`.
- **Request:** Path param `client_id: UUID` (no body required; optional empty body).
- **Response (`200 OK`):** `ClientArchiveResponse(id: UUID, business_id: UUID, status: Literal["archived"], deleted_at: datetime)`.
- **Repository / Tenant Rules:** Lookup `clients` scoped by `id=client_id AND business_id=ctx.business_id AND deleted_at IS NULL`. Atomically/sequentially: (a) update `clients` setting `deleted_at=now()`, `status='archived'`, (b) revoke any `pending` portal invitations (`business_invitations` `WHERE client_id=client_id AND business_id=ctx.business_id AND status='pending'` -> `status='revoked'`), (c) delete employee `client_assignments` (`WHERE business_id=ctx.business_id AND client_id=client_id`). Preserves `memory_audit`, `interactions`, `documents`, `commitments` per `ON DELETE RESTRICT` & retention rules.
- **Errors:** `401` unauthenticated, `403` employee/client/cross-business, `404` not found or already deleted, `422` invalid UUID, `502` DB error.

### 4.2 `GET /api/v1/dashboard/overview` (new `backend/app/api/v1/dashboard.py`)
- **Status:** Missing. **Authorization:** `require_roles("owner", "employee")`.
- **Response (`200 OK`):** `DashboardOverviewResponse`:
  - `business_id: UUID`, `role: Literal["owner", "employee"]`, `hindsight_bank_id: str`, `bank_status: Literal["pending", "ready", "failed"]`
  - `stats`: `total_clients: int`, `total_interactions: int`, `pending_commitments: int`, `awaiting_approval_commitments: int`, `total_documents: int`, `memories_retained: int`, `memories_recalled: int`, `memories_reflected: int`, `active_members: int` (omits/zeros or scopes non-assigned team totals as documented; for employees `total_clients`/activity/commitments/memory counts are strictly filtered to assigned `client_ids`!)
  - `recent_interactions: list[DashboardInteractionItem]` (max `10`, no internal client notes)
  - `upcoming_commitments: list[DashboardCommitmentItem]` (max `10`, ordered by `due_date asc nulls last`)
  - `recent_memory_events: list[MemoryAuditRecord]` (max `10`)
- **Errors:** `401` unauthenticated, `403` client role or cross-business `X-Business-Id`, `502` DB error.

### 4.3 Commitment Approval / Rejection — `POST /api/v1/clients/{client_id}/commitments/{commitment_id}/approval` ([activity.py](file:///d:/ClientMind%20AI/backend/app/api/v1/activity.py))
- **Status:** Missing (`activity.py` currently blocks updates when `requires_approval=True`; also extend `Task` schema on `POST /commitments` with optional `description: str | None = Field(default=None, max_length=2000)` and `requires_approval: bool = False` setting initial `status = "awaiting_approval"` if `True`).
- **Authorization:** `authorize_client_access` + `require_roles("owner")` (prevents self-approval of external communications by non-owners and keeps `commitment_approver` FK valid).
- **Request schema:** `CommitmentApprovalRequest(decision: Literal["approve", "reject"])` (`extra="forbid"`).
- **Response (`200 OK`):** Updated `Commitment` dictionary/Pydantic `CommitmentResponse` (`id`, `business_id`, `client_id`, `title`, `commitment_type`, `status`, `requires_approval`, `approved_by`, `approved_at`, `due_date`, `is_shared_with_client`).
- **Tenant & Concurrency Rules:** Atomic update `WHERE id=commitment_id AND business_id=ctx.business_id AND client_id=client.id AND requires_approval=True AND status IN ('pending','awaiting_approval')`: set `status='approved'` (if `approve`) or `'cancelled'` (if `reject`), `approved_by=ctx.user_id`, `approved_at=now()`. Empty updated row list -> `409 Conflict` (already reviewed/not approval-gated) or `404` if missing.

### 4.4 Invitation Listing — `GET /api/v1/businesses/current/invitations` ([businesses.py](file:///d:/ClientMind%20AI/backend/app/api/v1/businesses.py))
- **Status:** Missing. **Authorization:** `require_roles("owner")`.
- **Query Params:** `status_filter: Literal["pending", "accepted", "revoked", "expired"] | None = Query(default=None, alias="status")`.
- **Response (`200 OK`):** `list[InvitationResponse]` (`invite_token` always `None`; **`token_hash` never returned**).
- **Tenant Rules:** Scoped strictly by `business_id=ctx.business_id`, ordered `created_at desc`, capped at `200` rows.

### 4.5 Invitation Revocation — `POST /api/v1/businesses/current/invitations/{invitation_id}/revoke` ([businesses.py](file:///d:/ClientMind%20AI/backend/app/api/v1/businesses.py))
- **Status:** Missing. **Authorization:** `require_roles("owner")`.
- **Response (`200 OK`):** `InvitationResponse` (`status="revoked"`, `invite_token=None`).
- **Database / Tenant Rules:** Atomic update `WHERE id=invitation_id AND business_id=ctx.business_id AND status='pending'` setting `status='revoked'` (uses existing `0007` `UPDATE (status, accepted_at)` grant). If zero rows updated: check existence in `ctx.business_id` -> `404` if missing/other business, `409` if already `accepted`/`revoked`/`expired`.

### 4.6 Notifications Listing & Status Updates (`GET /api/v1/notifications`, `PATCH /api/v1/notifications/{notification_id}`) (new `backend/app/api/v1/notifications.py`)
- **Status:** Missing + **Blocked on live Supabase until proposed migration `0009`**.
- **Authorization:** `get_workspace_context` (any active `owner`, `employee`, `client`).
- **Contracts:**
  - `GET /api/v1/notifications`: optional `unread_only: bool = False`, `limit: int = Query(default=50, ge=1, le=200)` -> returns `list[NotificationResponse(id, business_id, user_id, client_id, title, body, type, is_read, read_at, created_at)]`.
  - `PATCH /api/v1/notifications/{notification_id}`: body `NotificationUpdateRequest(is_read: bool)` -> updates `is_read`, sets `read_at = now()` if `True` else `None` strictly `WHERE id=notification_id AND business_id=ctx.business_id AND user_id=ctx.user_id`.
- **Errors:** `401`, `403` workspace denial, `404` if notification belongs to another user or business, `422` invalid body/UUID.

### 4.7 Secure Document Download Proxy — `GET /api/v1/clients/{client_id}/documents/{document_id}/download` ([activity.py](file:///d:/ClientMind%20AI/backend/app/api/v1/activity.py))
- **Status:** Missing. **Authorization:** `authorize_client_access`.
- **Request:** Path params `client_id: UUID`, `document_id: UUID`.
- **Response (`200 OK`):** Binary `Response` (`media_type=DOCUMENT_TYPES[doc.file_type]`) with headers `Content-Disposition: attachment; filename="<sanitized_ascii_filename>"` and `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`.
- **Security & Integrity Checks:**
  1. Fetch document `WHERE id=document_id AND business_id=ctx.business_id AND client_id=client.id`. Missing -> `404`.
  2. If `ctx.role == "client"`, **require `is_shared_with_client is True` AND `extraction_status == "verified"`**; otherwise return `403` (`404` if strict hiding preferred; `403` matches `deps.py` portal rules).
  3. Validate `storage_path` prefix matches `{ctx.business_id}/{client.id}/` before calling Storage API.
  4. Download via `service_role.storage.from_("client-documents").download(storage_path)`. Verify `len(raw) == file_size_bytes` and `sha256(raw).hexdigest() == file_sha256` (fail closed `502` on integrity mismatch).

---

## 5. Proposed Database Migration (Documented Only — Do NOT Create Automatically)

Implementing Endpoint 6 (`Notifications`) against live Supabase requires a separate migration `database/migrations/0009_notifications_service_grants.sql` + updating [check-6.2C-final.sql](file:///d:/ClientMind%20AI/database/check-6.2C-final.sql#L288-L315):
```sql
-- Proposed 0009_notifications_service_grants.sql (NOT APPLIED / NOT CREATED YET)
GRANT SELECT, INSERT ON public.notifications TO service_role;
GRANT UPDATE (is_read, read_at) ON public.notifications TO service_role;
```
- Preserves zero browser (`anon`/`authenticated`) access and keeps `notifications_own` RLS active.

---

## 6. Recommended Implementation Sequence & Test Strategy

### Sequence
1. **Phase 6.3.2A (Zero-DDL Endpoints + Offline Tests):** Implement Endpoints `1` (`DELETE /clients/{id}`), `2` (`GET /dashboard/overview`), `3` (commitment `approval` + `Task` `requires_approval`), `4` (`GET /businesses/current/invitations`), `5` (`POST .../revoke`), and `7` (`GET .../documents/{document_id}/download`) in repository, schemas, and routers (`clients.py`, `businesses.py`, `activity.py`, `dashboard.py`) + register `dashboard.router` in `router.py`, backed by comprehensive offline mock tests.
2. **Phase 6.3.2B (Notifications DDL Approval + Endpoint 6):** Request explicit approval to add & execute `0009_notifications_service_grants.sql` (updating `check-6.2C-final.sql` and re-testing on local PG 17 first), then implement `notifications.py`.
3. **Phase 6.3.2C (Controlled Live Staging API Integration Verification):** Test new endpoints against staging `pekzbvylferbhtnpaysu` cleanly and restore empty baseline.

### Offline Test Plan (Required Matrix Across All 7 Endpoints)
Every endpoint test file (extending `tests/fakes.py` & running under `tests/run_offline.py`) must verify:
1. Successful `owner` requests (`200`/`204`).
2. Successful `employee` requests on assigned clients (`dashboard/overview`, `download`).
3. Unassigned `employee` denial (`403` on client `download`, zero unassigned client counts/items in `dashboard/overview`, `403` on `owner`-only `DELETE /clients/{id}`, commitment `approval`, invitation list/revoke).
4. Cross-business denial (`403` with foreign `X-Business-Id`, `404`/`403` when targeting another business's `client_id`, `commitment_id`, `invitation_id`, `notification_id`, or `document_id`).
5. Client portal restrictions (`403` on `dashboard/overview`, `DELETE /clients/{id}`, `approval`, `invitations`, unverified/unshared `download`; allowed `download` when `verified` & `is_shared_with_client=True`; `notifications` scoped strictly to own `user_id`).
6. Invalid UUIDs (`422`), missing Authentication (`401`), invalid payloads / `extra="forbid"` (`422`).
7. Database/Storage errors (`502` on Storage/DB failure or downloaded SHA-256 mismatch), duplicate/idempotent actions (`409` double-approval of commitment, double-revocation of invitation, `404` re-deleting archived client), and concurrent-style already-updated state (`0` rows returned -> `409`).

---

## 7. Risks & Unresolved Questions

1. **Notifications trigger mechanism:** Are notifications created solely as side effects of FastAPI mutations (e.g., invitation created, commitment requiring approval, bank failed) or also via scheduled reminders? *(Scope initial `notifications.py` to list + mark read/unread, and confirm event producers in Phase 6.3.2B.)*
2. **Portal client suspension on `DELETE /clients/{id}`:** When soft-deleting a client that already has an active linked `portal_user_id` (`business_members.role='client'`), should `DELETE /clients/{id}` also suspend that client's `business_members` row (`status='suspended'`) so `/auth/me` no longer reports an orphaned workspace membership? *(Recommended: yes, suspend `business_members` where `business_id=ctx.business_id AND user_id=client.portal_user_id AND role='client'`.)*
3. **Top-level `/commitments` list alias:** Frontend [commitments/page.tsx](file:///d:/ClientMind%20AI/frontend/src/app/commitments/page.tsx) shows commitments across clients (`GET /api/v1/commitments` vs `/dashboard/overview`). Confirm whether a standalone `GET /api/v1/commitments` (role-scoped across clients) is desired alongside `/clients/{client_id}/commitments/{commitment_id}/approval`.
