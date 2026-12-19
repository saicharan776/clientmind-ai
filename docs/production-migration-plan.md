# ClientMind AI — Controlled Production Migration Plan (`0011`–`0018`)

**Date:** 2026-12-18  
**Precondition:** Supabase staging currently holds migrations `0001`–`0008` applied (per Phase 6.2D report) OR migrations `0009`–`0010` pending verification on target database. **Check applied state first before running any script.**

---

## 1. Pre-Migration Mandatory Gates

1. **Take Verified Backups First:**
   - Run `powershell -NoProfile -File "database\backup-staging.ps1"` (or equivalent target backup) and verify SHA-256 checksum + `pg_restore --list`.
   - Export Storage bucket contents (`backend/scripts/storage_backup.py`) if customer attachments/documents exist.
2. **Verify Migrations Baseline State (Read-Only):**
   - Inspect whether `0009_workspace_display_fields.sql` and `0010_supabase_memory.sql` are already applied in the target Supabase database before executing `0011`.
3. **Maintenance Window:**
   - Put frontend/backend into planned maintenance window or pause writes while applying schema & RPC updates.

---

## 2. Exact Forward-Only Migration Order (`0009`–`0018`)

After approval, apply each missing migration exactly once in order, within its own transaction. Stop on drift or failure. Rehearse against a restored snapshot first. The local empty-cluster test cannot validate a populated upgrade.

1. *(If not yet applied)* `database/migrations/0009_workspace_display_fields.sql`
2. *(If not yet applied)* `database/migrations/0010_supabase_memory.sql`
3. `database/migrations/0011_platform_ceo_and_audit.sql` — creates `platform_principal`, `account_state`, `events`, `bind_platform_ceo`, RLS & service-role grants.
4. `database/migrations/0012_company_approval_and_activation.sql` — creates `company_requests`, `company_state`, `activation_links`, revokes legacy `create_workspace_with_owner` from `service_role`, creates `approve_company_application`, `accept_company_activation`, `reissue_company_activation`; backfills pre-existing businesses safely as `legacy` / `active`.
5. `database/migrations/0013_delegation_and_connections.sql` — creates `member_access`, `admin_grants`, `connection_requests`, continuity trigger `trg_check_admin_continuity`, dual triggers `trg_ensure_member_access_row` & `trg_sync_member_access_on_company_state`, adds atomic `approve_connection` and updates `accept_workspace_invitation`.
6. `database/migrations/0014_projects_milestones_tasks.sql` — creates `projects`, `project_staff`, `milestones`, `tasks`, `submissions`, `decisions`, `project_documents`, `feedback`, `task_events`, task publication after review, task cycle prevention `trg_check_task_no_cycle`, RLS & grants.
7. `database/migrations/0015_communication_outbox_notifications.sql` — creates `channels`, `messages`, `read_positions`, `change_requests`, `attachments`, `outbox`, `notification_sources`, `notification_preferences`, audience lock FKs, RLS & grants.
8. `database/migrations/0016_project_memory_sync.sql` — creates `memory_sync`, `project_memory`, RLS & grants.

9. `database/migrations/0017_delivery.sql` adds delivery leases, retry handling and queue functions.
10. `database/migrations/0018_atomic_workflows.sql` makes task transitions and access updates transactional.

*(Never re-run migrations `0001`–`0008` on a database that already ran them.)*

---

## 3. Immediate Post-Migration Verification SQL (Read-Only Checks)

Run these checks right after `0018` commits:
```sql
-- 1. Confirm all 28 new tables exist with RLS enabled & forced
select relname as tablename, relrowsecurity as rowsecurity, relforcerowsecurity as forced
from pg_catalog.pg_class
where relnamespace = 'public'::regnamespace and relkind = 'r'
  and relname in (
    'platform_principal','account_state','events',
    'company_requests','company_state','activation_links',
    'member_access','admin_grants','connection_requests',
    'projects','project_staff','milestones','tasks','submissions','decisions','project_documents','feedback','task_events',
    'channels','messages','read_positions','change_requests','attachments','outbox','notification_sources','notification_preferences',
    'memory_sync','project_memory'
  )
order by tablename;

-- 2. Confirm legacy create_workspace_with_owner is revoked from service_role
select has_function_privilege('service_role', 'public.create_workspace_with_owner(uuid,uuid,text,text,text,text,text)', 'EXECUTE') as legacy_rpc_allowed;

-- 3. Confirm pre-existing businesses were backfilled into company_state & member_access without losing admins
select count(*) as businesses_count from public.businesses;
select count(*) as company_state_count from public.company_state;
select business_id, count(*) filter (where access_kind = 'admin' and not held) as active_admins
from public.member_access
group by business_id;
```
Expected: All 28 checked tables have both `rowsecurity` and `forced` true; `legacy_rpc_allowed = false`; every existing business has `active_admins >= 1`.

---

## 4. Out-of-Band Platform CEO Binding (Mandatory After Code Deploy / Before Public Traffic)

Once the CEO user exists in Supabase Auth (and has verified email and an enrolled TOTP authenticator), bind the singleton CEO slot **from a secure operator shell (never via HTTP)**:

```powershell
cd backend
.\.venv\Scripts\python.exe -m scripts.provision_ceo --user-id <VERIFIED_SUPABASE_AUTH_UUID> --operator "saicharan" --reason "initial_staging_binding"
```

The command only prints SQL. Verify the target project and identity independently. After explicit approval, a database operator must review and execute the printed transaction as the migration owner. The application service role cannot bind or rotate the CEO.

---

## 5. Post-Migration Staging Smoke Checklist (Operator Execution)

1. Verify `GET /api/v1/health` returns `200`.
2. Sign in as CEO -> verify `/platform` loads real `company_requests` & `/platform/audit` records binding event.
3. Register synthetic company via `/register` -> verify `POST /api/v1/businesses` direct bypass is blocked (`403`) -> approve via CEO -> activate via founder -> confirm workspace opens `/`.
4. Invite one employee + one client -> verify delegated capability enforcement, project/task workflow, internal vs. client channel isolation, analytics export, and scoped AI query.
5. Delete/clean synthetic test entities cleanly when done (respecting immutable audit logs).
