# ClientMind AI — Antigravity Bug Fix Log

**Date:** 2026-12-19  
**Branch:** `codex/staging` (`e3f017c` -> `e87a170`)

---

## `BUG-001` — PostgreSQL 17 Restore Rehearsal Timed Out Under Windows Sandbox (`initdb` Pipe Hang)
- **Severity:** High (Blocked local PG17 backup-restore-upgrade rehearsal verification)
- **Steps to Reproduce:** Run `python -B database/rehearse_restore.py` on Windows inside the workspace environment.
- **Expected Result:** `initdb`, `pg_ctl`, `pg_dump`, `pg_restore`, and upgrade through `0018` pass within ~20 seconds.
- **Actual Result:** `subprocess.TimeoutExpired` after `100` seconds inside `initdb.exe` when invoked with `stdout=subprocess.DEVNULL`.
- **Root Cause:** On Windows sandbox handles, `initdb.exe` blocks when `stdout=subprocess.DEVNULL`, whereas `pg_ctl` keeps inherited `PIPE` stdout open from spawned `postgres.exe`.
- **Files Modified:** `database/rehearse_restore.py`
- **Fix Implemented:** Redirected `pg_ctl` execution output to a temporary log file inside `tmp` (`pg_ctl_wrap.log`) and switched `initdb`, `createdb`, `pg_dump`, `pg_restore`, and `psql` to `capture_output=True`.
- **Regression Check & Result:** Ran `python -B database/rehearse_restore.py` — **PASSED** (`18s`, printed `PASS backup restore upgrade and runtime checks`).

---

## `BUG-002` — Live Sidebar Exposed Preview-Only `<DemoScopeGate>` Pages and Ignored Delegated Admin Capabilities
- **Severity:** High (Live users encountered disabled preview screens; delegated admins saw links that yielded backend `403`s)
- **Steps to Reproduce:** Sign in cleanly (live mode) as an Owner or as a Delegated Admin with `capabilities=["team"]`; inspect primary navigation links in `Sidebar.tsx`.
- **Expected Result:** Live workspaces show only backed live routes; staff do not see `/portal`; delegated admins only see routes matching `admin_grants` capabilities (`zero employee fallback`).
- **Actual Result:** Sidebar showed `/interactions`, `/documents`, `/commitments`, `/memory` (all disabled via `DemoScopeGate`), `/portal` for staff, and `/clients`, `/projects`, `/analytics`, `/assistant` for a `team`-only delegated admin.
- **Files Modified:** `frontend/src/components/layout/Sidebar.tsx`, `frontend/src/components/team/TeamView.tsx`
- **Fix Implemented:** Marked `/interactions`, `/documents`, `/commitments`, `/memory` as `demoOnly: true` (kept intact in demo mode, hidden in live mode), hid `/portal` for non-client live roles, filtered delegated admin sidebar items strictly by granted capabilities, and hid `<option value="client">` invite option in `TeamView.tsx` when admin lacks `clients` capability.
- **Regression Test & Result:** Verified in `frontend/tests/browser_qa_extended.py` (`PASS 8 viewports + live sidebar clean`, `PASS delegated team-only admin isolation`) and `npm run build` (`35/35`).

---

## `BUG-003` — Live Client Users Hitting `/` or Restricted Staff Routes Saw `DemoScopeGate` ("Disabled")
- **Severity:** High (Clicking the app brand logo `/` broke client UX with a `"Preview feature disabled"` alert)
- **Steps to Reproduce:** Sign in as a live `client` user -> click the top-left `ClientMind AI` logo (`href="/"`) or visit `/clients`.
- **Expected Result:** `/` renders the isolated Client Portal (`OverviewView` -> `PortalView`); restricted staff routes display a clear staff-only notice above `PortalView`.
- **Actual Result:** `AppShell.tsx` excluded `"/"` in live mode and fell back to `<DemoScopeGate featureName="Client Portal" />`.
- **Files Modified:** `frontend/src/components/layout/AppShell.tsx`
- **Fix Implemented:** Allowed `"/"` cleanly in `AppShell.tsx` `limited` exclusion list (matching `OverviewView.tsx`) and replaced the `DemoScopeGate` fallback on restricted client paths with `<PortalView />` + explicit `"Restricted to staff accounts. Your isolated Client Portal is shown below."` status banner.
- **Regression Test & Result:** Verified in `frontend/tests/browser_qa_extended.py` (`PASS live client portal routing, isolation, refresh & sign out`).

---

## `BUG-004` — Delegated Admin Capability Mismatch Across `OverviewView`, `ClientsView`, `AnalyticsPage`, and `TopBar`
- **Severity:** Medium (Caused unnecessary `403` network requests, misleading `"Employee"` scope labels, and broken `"New Client"` / `"Clients ->"` / `"Ask AI"` shortcuts)
- **Steps to Reproduce:** Sign in as a delegated admin holding only `["team"]` and open `/`, `/clients`, and `/analytics`.
- **Expected Result:** Scope card shows `Delegated Admin (team)`; `"New Client"`, `"Clients ->"`, and `"Ask AI"` are hidden; `/analytics` and `/clients` display explicit capability-restricted notices without calling `/clients` or `/reports/me` (`403`).
- **Actual Result:** `OverviewView` labeled the admin `"Employee — assigned clients only"` and displayed `"New Client"` + `"Clients ->"`; `TopBar` checked demo `activeUser.role` for `"Ask AI"`; `/analytics` called `/reports/me` (`403`) and `/clients` called `/clients` (`403`).
- **Files Modified:** `frontend/src/components/dashboard/OverviewView.tsx`, `frontend/src/components/clients/ClientsView.tsx`, `frontend/src/app/analytics/page.tsx`, `frontend/src/components/layout/TopBar.tsx`
- **Fix Implemented:** Added explicit capability checks (`isDelegatedAdminNoClients`, `isDelegatedAdminNoReports`, `showAskAi`, `canCreateClient`) and accurate delegated capability scope rendering.
- **Regression Test & Result:** Verified zero forbidden network calls (`blocked_calls == []`) in `frontend/tests/browser_qa_extended.py`.

---

## `BUG-005` — Mobile TopBar Horizontal Overflow at `320px` Viewport Width
- **Severity:** Medium (Responsive defect failing strict `320px` viewport check: `scrollWidth 348 > clientWidth 320`)
- **Steps to Reproduce:** Render `/` as signed-in Owner at `320x900` viewport.
- **Expected Result:** `document.documentElement.scrollWidth <= 320` with clean workspace switcher truncation and accessible `Sign out` button.
- **Actual Result:** Workspace `<select>` (`max-w-[40vw]`) + icon + Sign out button overflowed right edge to `348px`.
- **Files Modified:** `frontend/src/components/layout/TopBar.tsx`
- **Fix Implemented:** Added `min-w-0` flex shrinking, compact horizontal padding (`px-3 sm:px-6`), `hidden sm:block` on switcher icon, constrained `<select>` max width (`max-w-[116px] truncate sm:max-w-[220px]`), and `shrink-0` on action buttons.
- **Regression Test & Result:** Verified in `frontend/tests/browser_qa_extended.py` across all 8 widths (`320`, `375`, `390`, `768`, `1024`, `1366`, `1440`, `1920`) with zero horizontal overflow (`PASS 8 viewports + live sidebar clean`).
