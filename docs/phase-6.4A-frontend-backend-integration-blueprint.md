# ClientMind AI — Phase 6.4A Frontend–Backend Integration Readiness Blueprint

**Date:** 2026-12-17  
**Frontend Target:** `D:\ClientMind AI\frontend` (Next.js `15.3.0`, React `19.1.0`, TypeScript `5.8.0`, Tailwind CSS `4.1.0`, `@supabase/ssr` `^0.6.1`, `@supabase/supabase-js` `^2.49.4`)  
**Backend Target:** `D:\ClientMind AI\backend` (FastAPI, hardened through Phase 6.3.2E; `108` offline tests passing)  
**Mode:** Read-only audit & integration blueprint. Zero code, migration, environment, or mock-data modifications performed.

---

## 1. Frontend Architecture Findings

### 1.1 Active Routes & Views (14 App Router Pages)
All active pages wrap inside [layout.tsx](file:///d:/ClientMind%20AI/frontend/src/app/layout.tsx) (`ClientMindProvider` + [AppShell.tsx](file:///d:/ClientMind%20AI/frontend/src/components/layout/AppShell.tsx)):

| Route | View Component | Current Data Source | Notes |
| --- | --- | --- | --- |
| `/` | [OverviewView.tsx](file:///d:/ClientMind%20AI/frontend/src/components/dashboard/OverviewView.tsx) | `useClientMindStore` | Renders `PortalView` when `activeRole === "client"`; computes charts, health score, and KPIs client-side from mock arrays. |
| `/login` | [login/page.tsx](file:///d:/ClientMind%20AI/frontend/src/app/login/page.tsx) | `useClientMindStore` | Simulates login by matching active `team` persona emails and switching `activeUserId`; no real JWT/Supabase auth call. |
| `/register` | [register/page.tsx](file:///d:/ClientMind%20AI/frontend/src/app/register/page.tsx) | `useClientMindStore` | Edits local workspace name/industry only when owner persona is active; does not call `/auth/register`. |
| `/forgot-password` | [forgot-password/page.tsx](file:///d:/ClientMind%20AI/frontend/src/app/forgot-password/page.tsx) | Local component state | Displays simulated confirmation banner without calling `/auth/password-recovery`. |
| `/clients` | [ClientsView.tsx](file:///d:/ClientMind%20AI/frontend/src/components/clients/ClientsView.tsx) | `useClientMindStore` | Client search, status filter (`all`/`active`/`inactive`/`archived`), grid/table toggle, modal creation, and `restoreClient`. |
| `/clients/[id]` | [ClientProfileView.tsx](file:///d:/ClientMind%20AI/frontend/src/components/clients/ClientProfileView.tsx) | `useClientMindStore` | 6 tabs (timeline, preferences, requirements, commitments, documents, assistant), edit modal, owner-only archive/restore, employee assignment chips. |
| `/interactions` | [InteractionsView.tsx](file:///d:/ClientMind%20AI/frontend/src/components/interactions/InteractionsView.tsx) | `useClientMindStore` | Composer auto-updates mock `memories`, `auditLogs`, and derived `client` fields (`budgetDisplay`, `currentPreferences`); supports `client` role posting as `portal`. |
| `/documents` | [DocumentsView.tsx](file:///d:/ClientMind%20AI/frontend/src/components/documents/DocumentsView.tsx) | `useClientMindStore` + [documents.ts](file:///d:/ClientMind%20AI/frontend/src/lib/documents.ts) | Local TXT validation (12k char limit) + duplicate guard, sample PDF loader, manual text review + approval; no binary upload or file download yet. |
| `/assistant` | [AssistantView.tsx](file:///d:/ClientMind%20AI/frontend/src/components/assistant/AssistantView.tsx) | `useClientMindStore` + [hindsightEngine.ts](file:///d:/ClientMind%20AI/frontend/src/services/hindsightEngine.ts) | Local keyword/evidence engine (`runLocalHindsightQuery`, `generatePersonalizedDraft`), draft approval toggle, clipboard copy, stateless LLM comparison. |
| `/memory` | [MemoryView.tsx](file:///d:/ClientMind%20AI/frontend/src/components/memory/MemoryView.tsx) | `useClientMindStore` + `hindsightEngine.ts` | Preference evolution timeline (`previousText` vs `text`), Reflect explorer, retained facts filter, `correctMemory`, `deleteMemory`, audit table. |
| `/commitments` | [CommitmentsView.tsx](file:///d:/ClientMind%20AI/frontend/src/components/commitments/CommitmentsView.tsx) | `useClientMindStore` | Summary cards, filter pills, status `<select>`, human approval modal (`approveCommitmentOutbound`), outbound draft preview. |
| `/team` | [TeamView.tsx](file:///d:/ClientMind%20AI/frontend/src/components/team/TeamView.tsx) | `useClientMindStore` | Invite member (`employee`/`client`), employee-client assignment matrix, member directory + suspend/restore toggle. |
| `/portal` | [PortalView.tsx](file:///d:/ClientMind%20AI/frontend/src/components/portal/PortalView.tsx) | `useClientMindStore` | Shared milestones, shared interactions/documents, portal feedback/requirement form (`channel: "portal"`), staff persona preview button. |
| `/settings` | [settings/page.tsx](file:///d:/ClientMind%20AI/frontend/src/app/settings/page.tsx) | `useClientMindStore` | Workspace profile (`name`, `industry`, `retentionDays`), Hindsight bank badge, and demo reset (`resetDemoData`). |

### 1.2 Existing Infrastructure & Unused / Legacy Modules
- **Central Mock Store:** [useClientMindStore.tsx](file:///d:/ClientMind%20AI/frontend/src/hooks/useClientMindStore.tsx) persists `PersistedState` (workspace, team, activeUserId, clients, interactions, documents, memories, auditLogs, commitments, assistantThreads) in `localStorage` (`clientmind_ui_state_v1`), initialized from [mockData.ts](file:///d:/ClientMind%20AI/frontend/src/data/mockData.ts).
- **Partial API Helpers Already Present:**
  - [env.ts](file:///d:/ClientMind%20AI/frontend/src/lib/env.ts) exposes `publicEnv` (`supabaseUrl`, `supabaseAnonKey`, `apiBaseUrl` defaulting to `http://localhost:8000/api/v1`).
  - [api.ts](file:///d:/ClientMind%20AI/frontend/src/lib/api.ts) implements `fetchBackendHealth()` against `/health` and `/health/ready`.
  - [auth-client.ts](file:///d:/ClientMind%20AI/frontend/src/lib/auth-client.ts) provides `apiRequest<T>()` reading `clientmind_access_token` and `clientmind_business_id` from `localStorage` and forwarding `Authorization: Bearer ...` and `X-Business-Id`.
  - [supabase/client.ts](file:///d:/ClientMind%20AI/frontend/src/lib/supabase/client.ts) & [supabase/server.ts](file:///d:/ClientMind%20AI/frontend/src/lib/supabase/server.ts) configure `@supabase/ssr` browser/server clients, currently unreferenced by pages.
- **Legacy Unmounted Prototype:** [Workspace.tsx](file:///d:/ClientMind%20AI/frontend/src/components/Workspace.tsx) is an unused Phase 3 prototype component not rendered by any route; it still assumes `PATCH /clients/{id}` accepts `status="archived"` (which now fails with `422` after Phase 6.3.2C).

---

## 2. Backend API Inventory (Verified Against Code)

OpenAPI reports **36 URL paths / 39 HTTP operations** under `/api/v1`:

- **Health ([health.py](file:///d:/ClientMind%20AI/backend/app/api/v1/health.py)):**
  - `GET /health` (public), `GET /health/ready` (public — integration readiness booleans only, zero secrets).
- **Authentication ([auth.py](file:///d:/ClientMind%20AI/backend/app/api/v1/auth.py)):**
  - `POST /auth/register` (`201`, public -> creates user, workspace, owner membership, attempts bank creation)
  - `POST /auth/login` (`200`, public -> returns session tokens + memberships)
  - `POST /auth/password-recovery` (`200`, public)
  - `POST /auth/logout` (`200`, authenticated Bearer)
  - `GET /auth/me` (`200`, authenticated Bearer + optional `X-Business-Id`)
- **Businesses & Team ([businesses.py](file:///d:/ClientMind%20AI/backend/app/api/v1/businesses.py)):**
  - `POST /businesses` (`201`, authenticated user), `POST /businesses/current/retry-bank` (`owner`)
  - `GET /businesses/current` (`owner`, `employee`, `client`)
  - `GET /businesses/current/members` (`owner`), `PATCH /businesses/current/members/{user_id}?state=active|suspended` (`owner`)
  - `GET /businesses/current/invitations?status=...` (`owner`), `POST /businesses/current/invitations` (`201`, `owner`), `POST /businesses/current/invitations/{invitation_id}/revoke` (`owner`), `POST /businesses/invitations/accept` (authenticated user)
  - `POST /businesses/current/assignments` (`201`, `owner`), `DELETE /businesses/current/assignments/{client_id}/{user_id}` (`204`, `owner`)
- **Clients & Dashboard ([clients.py](file:///d:/ClientMind%20AI/backend/app/api/v1/clients.py), [dashboard.py](file:///d:/ClientMind%20AI/backend/app/api/v1/dashboard.py)):**
  - `GET /clients` (`owner`, `employee`, `client`), `POST /clients` (`201`, `owner`, `employee`)
  - `GET /clients/{client_id}` (`owner`, assigned `employee`, linked `client`)
  - `DELETE /clients/{client_id}` (`owner` soft-archive -> `ClientArchiveResponse`)
  - `GET /clients/{client_id}/memories?limit=&offset=` (`owner`, assigned `employee`, linked `client` portal-visible tags)
  - `GET /dashboard/overview` (`owner`, `employee` — server-scoped stats, recent interactions, upcoming commitments, memory summary)
- **Activity, Documents, Commitments & AI ([activity.py](file:///d:/ClientMind%20AI/backend/app/api/v1/activity.py)):**
  - `PATCH /clients/{client_id}` (`owner`, assigned `employee`; `status` restricted to `active|inactive`)
  - `GET /clients/{client_id}/activity?page=0` (`owner`, assigned `employee`, linked `client` shared/verified only)
  - `GET /clients/{client_id}/summary` (`owner`, assigned `employee`, linked `client`)
  - `POST /clients/{client_id}/interactions` (`owner`, assigned `employee` — creates interaction + auto-retains to Hindsight)
  - `POST /clients/{client_id}/retry/{item}` (`owner`, assigned `employee` — retries failed Hindsight sync)
  - `POST /clients/{client_id}/commitments` (`owner`, assigned `employee`)
  - `PATCH /clients/{client_id}/commitments/{item}?status=pending|in_progress|completed|cancelled` (`owner`, assigned `employee`; `requires_approval=False` only)
  - `POST /clients/{client_id}/commitments/{commitment_id}/approval` (`owner`; `requires_approval=True` & pending; `{decision: "approve" | "reject"}`)
  - `POST /clients/{client_id}/documents` (`owner`, assigned `employee` — multipart upload `.pdf/.docx/.txt`, max 5 MB, SHA-256 dedup)
  - `GET /clients/{client_id}/documents/{document_id}/download` (`owner`, assigned `employee`, linked `client` if shared+verified)
  - `POST /clients/{client_id}/documents/{item}/approve` (`owner`, assigned `employee` — RPC `approve_client_document` + Hindsight retain)
  - `POST /clients/{client_id}/ask` (`owner`, assigned `employee` — Hindsight recall + commitments + Groq LLM + `ai_sessions` save)
- **Hindsight Memory ([memory.py](file:///d:/ClientMind%20AI/backend/app/api/v1/memory.py)):**
  - `POST /memory/retain` (`owner`, assigned `employee`, linked `client` for `source_type="portal", is_shared_with_client=True` only; rejects `source_type="document"` with `422`)
  - `POST /memory/recall` (`owner`, assigned `employee`, linked `client`)
  - `POST /memory/reflect` (`owner`, assigned `employee`, linked `client`)
  - `GET /memory/audit?client_id=&limit=` (`owner`, `employee`)

---

## 3. Complete Frontend-to-Backend Integration Mapping

| Frontend feature | Current mock implementation | Backend endpoint | HTTP method | Required role | Integration status |
| --- | --- | --- | --- | --- | --- |
| Sign in | `login/page.tsx` matches demo `team` email | `/api/v1/auth/login` (or Supabase Auth JS + `/auth/me`) | `POST` | Public | Ready (wire auth + session) |
| Workspace registration | `register/page.tsx` edits local workspace | `/api/v1/auth/register` | `POST` | Public | Ready (handle email-confirmation state) |
| Password recovery | `forgot-password/page.tsx` sets local flag | `/api/v1/auth/password-recovery` | `POST` | Public | Ready |
| Sign out | None on AppShell (only `Workspace.tsx`) | `/api/v1/auth/logout` | `POST` | Any authenticated | Ready (add Sign Out control in TopBar/Settings) |
| Session & workspace switch | `TopBar` persona switcher | `/api/v1/auth/me` + `X-Business-Id` | `GET` | Any authenticated | Ready (replace persona switcher with workspace switcher) |
| Dashboard KPIs & overview | `OverviewView.tsx` client-side mock reduce | `/api/v1/dashboard/overview` | `GET` | `owner`, `employee` | Partial mismatch (no 6-month chart series or `avgHealth`; use server counts/feeds) |
| Dashboard onboarding & local demo reset | `dismissOnboarding`, `resetDemoData` | N/A (UI-only / dev demo) | — | — | Remove `resetDemoData` in live mode |
| List visible clients | `visibleClients` in `useClientMindStore` | `/api/v1/clients` | `GET` | `owner`, `employee`, `client` | Ready (`ClientResponse` lacks mock fields like `budgetDisplay`, `healthScore`, `tags`, `assignedEmployeeIds`) |
| Create client | `ClientsView` calls `createClient()` | `/api/v1/clients` | `POST` | `owner`, `employee` | Ready (drop `budgetDisplay`; map `notes`) |
| View client profile | `ClientProfileView` searches `visibleClients` | `/api/v1/clients/{client_id}` + `/summary` + `/activity` + `/memories` | `GET` | `owner`, assigned `employee`, linked `client` | Ready (compose per-tab queries) |
| Edit client profile | `ClientProfileView` modal `updateClient()` | `/api/v1/clients/{client_id}` | `PATCH` | `owner`, assigned `employee` | Mismatch (`Profile` rejects `status='archived'` with `422` & forbids `budgetDisplay`; remove `'archived'` option from Edit modal) |
| Archive client | `ClientProfileView` `archiveClient()` | `/api/v1/clients/{client_id}` | `DELETE` | `owner` | Ready (`DELETE` soft-archives & suspends portal link) |
| Restore archived client | `ClientsView` / `ClientProfileView` `restoreClient()` | **Missing** | — | `owner` | **Missing endpoint** (hide button in live mode or add backend unarchive endpoint later) |
| Client timeline & cross-client interactions | `InteractionsView` & `ClientProfileView` `visibleInteractions` | `/api/v1/clients/{client_id}/activity` (and `/dashboard/overview` recent) | `GET` | `owner`, assigned `employee`, linked `client` | Partial gap (no global `/interactions` list endpoint; load per selected client or aggregate) |
| Log staff interaction (+ auto-retain) | `InteractionsView` / `ClientProfileView` `logInteraction()` | `/api/v1/clients/{client_id}/interactions` | `POST` | `owner`, assigned `employee` | Schema mismatch (backend `Entry` rejects `title`, `category`, and `whatsapp` channel with `422`; map UI channels/categories strictly to `Entry`) |
| Retry failed Hindsight sync | Missing in active UI (`Workspace.tsx` has stub) | `/api/v1/clients/{client_id}/retry/{item}` | `POST` | `owner`, assigned `employee` | Ready (add Retry button on `hindsight_status === "failed"`) |
| Upload document (PDF/DOCX/TXT) | `DocumentsView` `validateAndParseDocumentFile` + `uploadDocument` | `/api/v1/clients/{client_id}/documents` | `POST` | `owner`, assigned `employee` | Ready (`multipart/form-data`; handle `409` duplicate SHA-256 & `413`/`422`) |
| Approve & retain document | `DocumentsView` `approveDocument()` | `/api/v1/clients/{client_id}/documents/{item}/approve` | `POST` | `owner`, assigned `employee` | Ready (returns `interaction`, not `document`; refresh `/activity` after) |
| Download verified/shared document | **Missing in active UI** | `/api/v1/clients/{client_id}/documents/{document_id}/download` | `GET` | `owner`, assigned `employee`, linked `client` (shared+verified) | Ready (add authenticated Blob download button in `DocumentsView`, `ClientProfileView`, `PortalView`) |
| List documents globally | `DocumentsView` reads `visibleDocuments` | `/api/v1/clients/{client_id}/activity` | `GET` | `owner`, assigned `employee` | Partial gap (per-client only; select client or fan out per client) |
| Commitments list & filter | `CommitmentsView` reads `visibleCommitments` | `/api/v1/clients/{client_id}/activity` + `/dashboard/overview` | `GET` | `owner`, assigned `employee`, linked `client` | Partial gap (no global `/commitments` endpoint) |
| Create commitment | `CommitmentsView` `createCommitment()` | `/api/v1/clients/{client_id}/commitments` | `POST` | `owner`, assigned `employee` | Ready (omit mock `draftPreview`/`outboundChannel`; `extra="forbid"`) |
| Update commitment status | `CommitmentsView` `<select>` `updateCommitmentStatus()` | `/api/v1/clients/{client_id}/commitments/{item}?status=...` | `PATCH` | `owner`, assigned `employee` | Mismatch (`status` is query param; backend rejects `requires_approval=True` rows and disallows `awaiting_approval`/`approved` via `PATCH`) |
| Approve or reject commitment | `CommitmentsView` / `OverviewView` / `ClientProfileView` | `/api/v1/clients/{client_id}/commitments/{commitment_id}/approval` | `POST` | `owner` | Partial gap (add Reject button + restrict UI controls to `owner`; clarify `reject` -> `'cancelled'`) |
| AI Assistant Q&A & Drafts | `AssistantView` `askAssistant()`, `generateContent()` | `/api/v1/clients/{client_id}/ask` | `POST` | `owner`, assigned `employee` | Schema mismatch (map UI modes to backend `Question.mode`; historical messages stored in `activity.ai_sessions`) |
| Approve AI Assistant draft | `AssistantView` `approveAssistantDraft()` | **Missing** (or create `requires_approval=True` commitment) | — | `owner` | Mock-only unless persisted as commitment |
| Memory recall & reflect | `MemoryView` `runLocalHindsightQuery()` | `/api/v1/memory/recall`, `/api/v1/memory/reflect` | `POST` | `owner`, assigned `employee`, linked `client` | Ready |
| Client retained memory units list | `MemoryView` reads `visibleMemories` | `/api/v1/clients/{client_id}/memories` | `GET` | `owner`, assigned `employee`, linked `client` | Partial gap (per-client only; no `previousText`/`status` evolution fields in `MemoryEvidenceItem`) |
| Memory audit history | `MemoryView` reads `visibleAuditLogs` | `/api/v1/memory/audit` | `GET` | `owner`, `employee` | Ready (`latencyMs` and `actorName` not stored in `MemoryAuditRecord`; display `actor_user_id`, `operation`, `status`, `request_summary`) |
| Correct / delete memory unit | `MemoryView` `correctMemory()`, `deleteMemory()` | **Missing** | — | `owner` | **Missing endpoints** (audit constraint allows ops, no backend routes exist) |
| Team member directory | `TeamView` reads `team` | `/api/v1/businesses/current/members` | `GET` | `owner` | RBAC mismatch (`Sidebar` lets `employee` visit `/team`, but `/members` is `owner`-only -> `403`) |
| Suspend / restore member | `TeamView` `toggleMemberStatus()` | `/api/v1/businesses/current/members/{user_id}?state=...` | `PATCH` | `owner` | Query-param contract (`state` query param, not JSON body) |
| Invite employee or portal client | `TeamView` `inviteMember()` | `/api/v1/businesses/current/invitations` | `POST` | `owner` | Ready (`title` and `name` not accepted; returns `invite_token` once to copy/share) |
| List & revoke invitations | **Missing in active UI** | `/api/v1/businesses/current/invitations`, `/invitations/{id}/revoke` | `GET`, `POST` | `owner` | Ready (add Pending Invitations panel + copy token/revoke in `TeamView`) |
| Accept workspace invitation | **Missing in active UI** (`Workspace.tsx` stub only) | `/api/v1/businesses/invitations/accept` | `POST` | Any authenticated | **Missing frontend route** (`/accept-invite` needed) |
| Employee-client assignment matrix | `TeamView` / `ClientProfileView` matrix & chips | `POST /businesses/current/assignments`, `DELETE /.../assignments/{cid}/{uid}` | `POST`, `DELETE` | `owner` | **Missing list endpoint** (no `GET /businesses/current/assignments` to hydrate existing matrix checkboxes) |
| Portal shared view | `PortalView.tsx` | `/clients` + `/clients/{id}/activity` + `/summary` + `/documents/{doc}/download` | `GET` | `client` | Ready (portal user has 1 linked client in `/clients`; enforce shared+verified download) |
| Portal submit feedback / requirement | `PortalView` calls `logInteraction` (`channel: "portal"`) | `/api/v1/memory/retain` (`source_type: "portal"`, `is_shared_with_client: true`) — `/interactions` denies `client` (`403`) | `POST` | `client` | **Endpoint mismatch** (cannot POST `/clients/{id}/interactions` as `client`; route to `/memory/retain` or add portal-interaction endpoint) |
| Workspace settings & bank retry | `settings/page.tsx` edits `name`, `industry`, `retentionDays` | `/api/v1/businesses/current` (`GET`), `/businesses/current/retry-bank` (`POST`), `/businesses` (`POST`) | `GET`, `POST` | Authenticated / `owner` | **Missing `PATCH /businesses/current`** (currently read-only + bank retry) |

---

## 4. Missing Endpoints & Contract Gaps

### Blocking / High-Value Backend Gaps for Complete UI Parity
1. **`GET /api/v1/businesses/current/assignments` (Owner-only):** Needed so `TeamView`'s Employee ↔ Client matrix and `ClientProfileView` can display existing assignments rather than starting blank on reload.
2. **Client Portal Feedback Persistence (`POST /clients/{client_id}/portal/submissions` or allowing portal inserts on `POST /clients/{id}/interactions`):** Currently `POST /clients/{id}/interactions` blocks `client` role (`s.staff()` -> `403`), whereas `PortalView` expects submitted feedback/requirements to appear in `interactions` timeline as well as Hindsight (`POST /memory/retain` saves to Hindsight + `memory_audit`, not `public.interactions`).
3. **`PATCH /api/v1/businesses/current` (Owner-only, future migration needed for `retention_days` / `name` / `industry`):** `0007` only grants `UPDATE (bank_status)` on `public.businesses` to `service_role`. Updating business settings requires a minor migration/grant if settings remain editable.
4. **Approved-commitment completion:** `PATCH /clients/{id}/commitments/{item}` enforces `.eq("requires_approval", False)`, preventing marking an owner-approved commitment as `completed`.

### Non-Blocking / Deferrable Gaps
- Cross-client list endpoints (`GET /interactions`, `GET /documents`, `GET /commitments`): Can be handled in Phase 6.4B by fetching `GET /clients` and loading `/clients/{id}/activity` for the selected client (or aggregating across active clients) alongside `/dashboard/overview`.
- Memory `correct` / `delete` endpoints & `restoreClient` (unarchive): Keep disabled/hidden or clearly scoped out for initial v1 integration unless explicitly requested.
- `GET /notifications` / `PATCH /notifications/{id}`: Explicitly out of scope until notification phase.

---

## 5. Authentication & Integration Architecture Design

### 5.1 Centralized Typed API Client & Domain Layer
Keep UI components clean by replacing mock store mutations incrementally with a typed service layer under `frontend/src/lib/api/`:
- `client.ts`: Centralized `apiFetch<T>(path, options)` wrapping `fetch` against `publicEnv.apiBaseUrl` with:
  - Automatic bearer token attachment from active Supabase session (`supabase.auth.getSession()`) and `X-Business-Id` header injection from selected workspace context.
  - Single-flight token refresh on `401` (`supabase.auth.refreshSession()`) with retry-once guard; on terminal `401`, clear workspace state and redirect to `/login`.
  - Binary download helper `apiDownloadBlob(path, fallbackName)` parsing `Content-Disposition` filename safely and triggering object-URL download with `URL.revokeObjectURL`.
  - Standardized `ApiError` parser extracting FastAPI `detail` (string or Pydantic `422` validation array) safely without exposing stack traces.
- `types/api.ts`: Strict TypeScript interfaces mirroring Pydantic schemas (`AuthSessionResponse`, `MeResponse`, `BusinessResponse`, `ClientResponse`, `DashboardOverviewResponse`, `ActivityResponse`, `InvitationResponse`, `CommitmentApprovalRequest`, `MemoryRetain/Recall/Reflect/Audit`).

### 5.2 Authentication & Session Lifecycle (Supabase + FastAPI)
1. **Browser & SSR Auth:** Use `@supabase/ssr` (`createSupabaseBrowserClient` + Next.js middleware / server helpers) OR FastAPI `/auth/login` + `/auth/register` hydrating `supabase.auth.setSession({ access_token, refresh_token })` so `@supabase/supabase-js` handles automatic JWT refresh and cookie/session persistence cleanly instead of storing raw static tokens indefinitely in `localStorage`.
2. **Post-Auth Bootstrap:** On app load or login, call `GET /api/v1/auth/me` (with selected `X-Business-Id` if stored) to resolve verified `user`, `active_workspace` (`role`, `hindsight_bank_id`, `bank_status`), and `memberships` list.
3. **Workspace Switcher & Route Guard:** Replace the mock persona switcher (`TopBar`) with a multi-workspace switcher (`me.memberships`) + user role badge + Sign Out button (`POST /auth/logout` + `supabase.auth.signOut()`). Unauthenticated users hitting protected routes redirect to `/login`.
4. **Loading, Error & Empty States:** Every view transitions from synchronous `DEFAULT_STATE` hydration to per-query `{ data, isLoading, error, refetch }` states with accessible `role="alert"` banners, inline retry triggers, and disabled double-submit locks.

### 5.3 Environment Configuration (Local & Production)
- **Frontend-only public variables (`NEXT_PUBLIC_*`):**
  - `NEXT_PUBLIC_SUPABASE_URL`
  - `NEXT_PUBLIC_SUPABASE_ANON_KEY`
  - `NEXT_PUBLIC_API_BASE_URL` (`http://localhost:8000/api/v1` locally; HTTPS API origin in production)
- **Strict Secret Boundary:** `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_JWT_SECRET`, `GROQ_API_KEY`, and `HINDSIGHT_API_KEY` remain **exclusively** in `backend/.env` / backend secret manager and never appear in Next.js server/client bundles or `NEXT_PUBLIC_*`.

---

## 6. Multi-Tenant Security Verification

1. **Zero Trust in Frontend Role Checks:** `AppShell`, `Sidebar`, and component `activeRole === "owner"` checks serve **UX navigation only**; every FastAPI route derives `user_id` from verified Supabase ES256/RS256 JWT (`verify_supabase_jwt`) and verifies `business_members` (`status='active'`), `client_assignments`, or `portal_user_id` server-side.
2. **`X-Business-Id` Validation:** Sending an unauthorized `X-Business-Id` header returns HTTP `403` from `get_workspace_context` / `get_me`; frontend only stores it as a workspace preference.
3. **Portal Isolation:** Client-role users cannot trigger `POST /clients`, `PATCH /clients/{id}`, `DELETE /clients/{id}`, `GET /dashboard/overview`, `GET /memory/audit`, `POST /clients/{id}/documents`, or `GET .../download` on unshared/unverified documents; FastAPI rejects all with `403`.
4. **Hindsight Bank & Tag Isolation:** Frontend never communicates with Hindsight Cloud or sends bank keys. All memory calls go through `MemoryService`, which authorizes client access first (`_authorize_client`) and derives `biz_{business_id}` and `portal_visible:true` tags server-side.

---

## 7. Recommended Implementation Order (Phase 6.4B)

1. **Stage 1 — Typed API Foundation & Auth Shell:** Create typed `apiFetch` client + Pydantic TypeScript interfaces, integrate Supabase session/refresh + `/auth/login`, `/auth/register`, `/auth/password-recovery`, `/auth/logout`, `/auth/me`, replace demo persona switcher with workspace switcher + Sign Out, and add `/accept-invite` route (`/businesses/invitations/accept`). Remove demo `resetDemoData` and mock persona switching from authenticated production views (or gate behind explicit dev flag only if needed).
2. **Stage 2 — Core Workspace, Dashboard & Clients:** Wire `OverviewView` (`/dashboard/overview`), `ClientsView` (`/clients`), and `ClientProfileView` (`/clients/{id}`, `PATCH`, `DELETE`), removing unsupported `'archived'` option from the Edit modal and hiding unsupported mock fields (`healthScore`, `restoreClient`) or reconciling UI to real schemas.
3. **Stage 3 — Activity, Documents & Commitments:** Wire `InteractionsView` + `ClientProfileView` timeline (`POST /clients/{id}/interactions` with schema-aligned channels + `retry/{item}`), `DocumentsView` (multipart upload, `409` duplicate handling, `approve`, and authenticated Blob `download`), and `CommitmentsView` (create, `?status=` `PATCH` for non-approval items, owner `approve`/`reject`).
4. **Stage 4 — Memory Intelligence, AI Assistant, Team & Portal:** Wire `MemoryView` (`/memory/recall`, `/memory/reflect`, `/clients/{id}/memories`, `/memory/audit`), `AssistantView` (`/clients/{id}/ask` + `ai_sessions`), `TeamView` (`/businesses/current/members`, `PATCH ?state=`, `/invitations` create/list/revoke, `/assignments`), and `PortalView` (shared activity/summary/download + portal feedback submission).
5. **Stage 5 — Cleanup & Verification:** Retire legacy [Workspace.tsx](file:///d:/ClientMind%20AI/frontend/src/components/Workspace.tsx) once parity is complete; run `tsc --noEmit`, `next build`, unit tests, and controlled E2E integration verification against staging backend.

---

## 8. Risks and Unresolved Questions

1. **Unresolved Contract Decisions Before Coding Phase 6.4B:**
   - **Q1:** Should we add two minimal owner/portal backend endpoints first (`GET /businesses/current/assignments` to hydrate `TeamView`'s matrix, and portal interaction persistence on `POST /clients/{id}/interactions` or `/portal/submissions`) alongside `PATCH /commitments/{id}` completion for approved tasks? *Recommendation: Yes — add `GET /businesses/current/assignments` and portal-submission support before wiring `TeamView` and `PortalView`.*
   - **Q2:** Should `SettingsPage` workspace edits (`PATCH /businesses/current`) be included in Phase 6.4B (requiring a small SQL grant update for `name`/`industry`/`retention_days` on `public.businesses`) or made read-only with bank-status retry (`POST /businesses/current/retry-bank`) for initial launch?
   - **Q3:** Confirm whether `AssistantView`'s `"Compare vs. Stateless LLM"` toggle and `MemoryView`'s `"Correct / Delete Memory"` controls should be hidden when wired to live backend endpoints in v1, or backed by new backend routes.
2. **Technical Risks:**
   - Per-client activity endpoints require client-scoped fan-out or selected-client context on `/interactions`, `/documents`, and `/commitments` pages until global workspace feed endpoints are added.
   - Browser `tsc` / Next.js build verification of `mockData.ts` removal must ensure zero TypeScript regressions across existing tests (`frontend/tests/*.test.ts`).

---

## 9. Explicit Readiness Verdict for Phase 6.4B

**VERDICT: CONDITIONAL GO FOR PHASE 6.4B**

The architecture, security model, and core backend endpoints are ready to begin **Stage 1 (Auth, Session, Typed API Client)** and **Stage 2 (Dashboard & Clients)** immediately. Resolving **Q1–Q3** (notably `GET /businesses/current/assignments`, portal feedback persistence vs `/memory/retain`, and UI scope for mock-only memory/chart/restore controls) will prevent rework when reaching Stages 3–4.
