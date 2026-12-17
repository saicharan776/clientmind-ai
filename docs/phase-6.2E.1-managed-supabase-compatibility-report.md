# ClientMind AI — Phase 6.2E.1: Managed Supabase Compatibility Audit Report

**Date:** 16 December 2026 (`2026-12-16T17:52Z` / `23:22+05:30`)  
**Target Environment:** Managed Supabase Staging Project `pekzbvylferbhtnpaysu` (`https://pekzbvylferbhtnpaysu.supabase.co`)  
**Scope:** Strictly read-only post-migration compatibility audit (`0` Auth users created, `0` Storage objects uploaded, `0` DB writes, `0` deployments, `0` `.env*` changes, `0` secrets exposed).

---

## 1. Compatibility Matrix (12 Checks)

| # | Area | Status | Verified Read-Only Evidence | Remaining Limitations (Require Separate Write Approval) |
|---|---|---|---|---|
| **1** | **Auth trigger ownership & configuration** | **PARTIAL** | `on_auth_user_created` (`tgenabled='O'`) exists on `auth.users` (owner `supabase_auth_admin`), executing `postgres`-owned `SECURITY DEFINER` `handle_new_auth_user()` (`search_path=""`). | Runtime trigger firing on real GoTrue user signup requires creating a test user (not executed). |
| **2** | **ES256 JWT/JWKS validation** | **PARTIAL** | `GET /auth/v1/.well-known/jwks.json` returned `200 OK` with `[{'alg': 'ES256', 'kty': 'EC', 'crv': 'P-256', 'use': 'sig', 'has_kid': True}]`, matching [security.py](file:///d:/ClientMind%20AI/backend/app/core/security.py). | Verifying a real signed `ES256` user JWT through FastAPI `/api/v1/auth/me` requires signing up/logging in a user. |
| **3** | **PostgREST schema exposure & RPC discovery** | **PASS** | `service_role` `GET /rest/v1/` OpenAPI discovery (`200 OK`) exposed all `12` tables (`/ai_sessions`, `/business_invitations`, `/business_members`, `/businesses`, `/client_assignments`, `/clients`, `/commitments`, `/documents`, `/interactions`, `/memory_audit`, `/notifications`, `/users`) and all `4` write RPCs with exact parameter names matching [supabase_client.py](file:///d:/ClientMind%20AI/backend/app/database/supabase_client.py) & [activity.py](file:///d:/ClientMind%20AI/backend/app/api/v1/activity.py). | None for read-only discovery (`GET`). |
| **4** | **Foreign-key relationship resolution** | **PASS** | Read-only `GET /rest/v1/business_members` queries using `!business_members_business_id_fkey` and `!business_members_user_id_fkey` both returned `200 OK` (`[]`); `51` FKs confirmed in catalog. | None. |
| **5** | **All 12 application tables & RLS policies** | **PASS** | All `12` `public` tables have `relrowsecurity=t`, `22` scoped policies total (`clients`: 4, `businesses`/`business_members`/`client_assignments`/`commitments`/`documents`/`interactions`/`users`: 2 each, `ai_sessions`/`business_invitations`/`memory_audit`/`notifications`: 1 each), `0` rows. | Runtime `authenticated` RLS enforcement awaits synthetic user JWT tests. |
| **6** | **Service-role RPC permissions** | **PARTIAL** | Catalog + OpenAPI confirm `create_workspace_with_owner`, `accept_workspace_invitation`, `approve_client_document`, `create_client_with_assignment` grant `EXECUTE` solely to `service_role`; `11` tables granted minimally (`notifications` ungranted; `DELETE` only on `client_assignments`; column `UPDATE` only on `businesses.bank_status`, `business_members.status`, `business_invitations.(status,accepted_at)`). | Live write invocation of the 4 RPCs requires separate approval. |
| **7** | **Browser-role privilege restrictions** | **PASS** | `0` `table_privileges` on `public` for `anon`/`authenticated`/`PUBLIC`; `public_create_anon=f`, `public_create_auth=f`; `0` function `EXECUTE`; live `GET /rest/v1/{businesses,clients,documents,memory_audit}` as `anon` all returned HTTP `401` SQLSTATE `42501`. | Post-login `authenticated` query denial awaits test user JWT. |
| **8** | **Storage bucket configuration** | **PASS** | Both `storage.buckets` SQL and `service_role` `list_buckets()` confirmed `client-documents` (`public=False`, `file_size_limit=5000000`, `allowed_mime_types=['application/pdf', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'text/plain']`). | None. |
| **9** | **Storage metadata & object policies** | **PARTIAL** | `storage.objects` (`owner=supabase_storage_admin`) has `relrowsecurity=t`, `0` browser policies, `0` rows; `service_role` `list()` = `0`, `anon` `list_buckets()` = `0`, `anon` `list()` = `[]`. | Live `service_role` upload/download/backup/restore test and `anon` object download refusal (`401/403`) require separate write approval. |
| **10** | **Function `search_path` & execution privileges** | **PASS** | All `12` `public` functions pin `search_path=""`; `5` `SECURITY DEFINER` + `3` trigger functions revoke `EXECUTE` from `public`, `anon`, `authenticated`, `service_role`; `4` RPCs grant `EXECUTE` exclusively to `service_role`. | None. |
| **11** | **Supabase managed-role compatibility** | **PASS** | `anon`/`authenticated` (`rolbypassrls=f`), `service_role` (`rolbypassrls=t`), `authenticator`, `postgres` (`rolbypassrls=t`, DDL owner), `supabase_auth_admin` (`auth.users`), `supabase_storage_admin` (`storage.buckets`/`objects`), and `pgcrypto` in `extensions` schema (`pgcrypto_schema=t`) all verified compatible. | None. |
| **12** | **Backend configuration compatibility** | **PASS** | Executed `backend/.venv/Scripts/python.exe backend/staging_config.py`: `Supabase public fields match OK`, `Supabase server settings present OK`, `Hindsight settings present OK`, `Groq settings present OK`, `API prefix matches OK`. | Runtime FastAPI `/api/v1` endpoint smoke tests require separate approval. |

---

## 2. Exact Verified RPC Parameter Signatures (`GET /rest/v1/` OpenAPI)

- `/rpc/create_workspace_with_owner`: `['p_email', 'p_full_name', 'p_id', 'p_industry', 'p_name', 'p_owner', 'p_slug']`
- `/rpc/accept_workspace_invitation`: `['p_actor', 'p_email', 'p_hash', 'p_name']`
- `/rpc/approve_client_document`: `['p_actor', 'p_business', 'p_client', 'p_content', 'p_doc', 'p_share']`
- `/rpc/create_client_with_assignment`: `['p_actor', 'p_auto_assign', 'p_business', 'p_company', 'p_email', 'p_id', 'p_industry', 'p_name', 'p_notes', 'p_phone']`

---

## 3. Summary & Next Gate

- **Read-only Managed Supabase checks:** `8` **PASS**, `4` **PARTIAL** (solely because live trigger execution, signed JWT validation, RPC calls, and Storage object uploads require write operations intentionally withheld under Phase 6.2E.1 rules), `0` **HOLD**.
- **Operations requiring separate user approval next:** Controlled **Phase 6.2E.2** write-enabled smoke tests (ephemeral test user signup/login to verify `on_auth_user_created` + `ES256` JWT + RPC writes + multi-tenant isolation, plus ephemeral synthetic Storage upload/backup/verify/restore test on `client-documents` with cleanup or post-migration baseline dump).
