# ClientMind AI — REST API Reference (Phases 1–3)

Base prefix: `/api/v1`

All authenticated routes require `Authorization: Bearer <supabase_jwt>` and resolve the active workspace via `X-Business-Id: <business_uuid>` (defaults to the user's first active membership).

## Health

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/api/v1/health` | Public | Service liveness check |
| `GET` | `/api/v1/health/ready` | Public | Integration readiness booleans (never exposes secrets) |

## Authentication

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `POST` | `/api/v1/auth/register` | Public | Register owner, create business workspace, and provision Hindsight bank `biz_{business_id}` |
| `POST` | `/api/v1/auth/login` | Public | Authenticate via Supabase Auth and list workspace memberships |
| `POST` | `/api/v1/auth/password-recovery` | Public | Trigger password recovery email |
| `POST` | `/api/v1/auth/logout` | Bearer | Acknowledge session logout |
| `GET` | `/api/v1/auth/me` | Bearer | Current user profile & memberships |

## Businesses, Team & Assignments

| Method | Path | Role | Description |
|--------|------|------|-------------|
| `POST` | `/api/v1/businesses` | Authenticated | Create new business workspace and provision `biz_{business_id}` bank |
| `GET` | `/api/v1/businesses/current` | Any member | Active workspace metadata |
| `GET` | `/api/v1/businesses/current/members` | `owner` | List business members |
| `POST` | `/api/v1/businesses/current/invitations` | `owner` | Create SHA-256 hashed invite for `employee` or `client` |
| `POST` | `/api/v1/businesses/invitations/accept` | Authenticated | Accept invitation matching caller's email |
| `POST` | `/api/v1/businesses/current/assignments` | `owner` | Assign an employee to a client |
| `DELETE` | `/api/v1/businesses/current/assignments/{client_id}/{user_id}` | `owner` | Remove employee assignment |

## Clients (Role-Scoped)

| Method | Path | Role | Description |
|--------|------|------|-------------|
| `GET` | `/api/v1/clients` | `owner` / `employee` / `client` | List clients (`owner`: all; `employee`: assigned only; `client`: own portal record with `notes` redacted) |
| `POST` | `/api/v1/clients` | `owner` / `employee` | Create client (auto-assigns creating employee) |
| `GET` | `/api/v1/clients/{client_id}` | Scoped | Get authorized client details |
| `GET` | `/api/v1/clients/{client_id}/memories` | Scoped | List Hindsight memories (`client` role strictly limited to `portal_visible:true`) |

## Hindsight Memory

| Method | Path | Role | Description |
|--------|------|------|-------------|
| `POST` | `/api/v1/memory/retain` | `owner` / assigned `employee` / `client` (shared portal only) | Retain tagged & timestamped client memory via `aretain` and log `memory_audit` |
| `POST` | `/api/v1/memory/recall` | `owner` / assigned `employee` / `client` (`portal_visible:true`) | Recall evidence-backed memories via `arecall` (`tags_match="all_strict"`) |
| `POST` | `/api/v1/memory/reflect` | `owner` / assigned `employee` / `client` (`portal_visible:true`) | Synthesize insights across interactions via `areflect` (`include_facts=True`) |
| `GET` | `/api/v1/memory/audit` | `owner` / assigned `employee` | Query `memory_audit` logs scoped to business & role |

## Client activity

Use Authorization Bearer and X-Business-Id. Paths below are relative to /api/v1/clients/{client_id}. Staff must have access to that client.

| Method | Path | Operation |
|---|---|---|
| PATCH | (client root) | Replace editable profile fields and status |
| GET | /activity?page=0 | Latest 50 per collection, portal restricted to shared notes and tasks |
| GET | /summary | Visible interaction and open task totals, next five tasks across pages |
| POST | /interactions | Record content, channel, optional occurred_at and sharing flag |
| POST | /retry/{id} | Retry a failed delivery |
| POST | /documents | Multipart file field named file, private extraction |
| POST | /documents/{id}/approve | Submit reviewed content, atomically verify and create interaction |
| POST | /commitments | Create title, optional due_date, commitment_type and sharing flag |
| PATCH | /commitments/{id}?status=completed | Update ordinary task |
| POST | /ask | Submit query and mode for a private stored draft |

Owners can PATCH /api/v1/businesses/current/members/{user_id}?state=suspended or use state=active to restore access. Owner accounts cannot be changed here.
