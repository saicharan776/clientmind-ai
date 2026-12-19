# ClientMind AI — Antigravity Final Staging QA Report

**Date:** 2026-12-19  
**Branch:** `codex/staging`  
**Starting Commit:** `e3f017c`  
**Code Fix Commit:** `e87a170` (`Fix live capability UI gating, client root routing, 320px TopBar layout, and PG17 restore script`)  
**Scope:** End-to-end QA, security audit, responsive UI testing, defect remediation, local Playwright/PG17/pytest verification, and hosted staging API verification.

---

## 1. Executive Summary

- **Backend, Database, Build, and Local Browser QA:** All automated local checks **PASSED** after fixes (`160` backend tests passed, `35` frontend tests passed, `tsc --noEmit` 0 errors, Next.js `35/35` routes built, PG17 `20` migration files `0001`–`0018` + negative checks passed, PG17 backup/restore rehearsal passed, Playwright `browser_smoke.py` 7 role/state views + 34 guest pages passed, Playwright `browser_qa_extended.py` across `320px`–`1920px` + capability gating + client routing passed).
- **Hosted Staging Backend (`https://clientmind-qa-api.onrender.com`):** **VERIFIED** (`GET /api/v1/health` returned `200` with `environment: "staging"`, CORS allowed staging Vercel origin `200` and rejected production origin `400`, all `14` tested protected endpoints returned `401` unauthenticated, invalid login returned `401` without traceback).
- **Hosted Staging Frontend (`https://clientmind-ai-git-codex-staging-letmein-76-s-projects.vercel.app`):** **BLOCKED BY VERCEL DEPLOYMENT PROTECTION (SSO)** (`GET /login` redirects to `https://vercel.com/login?next=%2Fsso-api...`). Interactive authenticated multi-role flows on the live Vercel preview require an authorized operator Vercel session (or temporary Protection Bypass header) and synthetic test logins/MFA.
- **Readiness Recommendation:** **2. READY FOR REVIEW WITH DOCUMENTED LIMITATIONS** (all local/PG17 checks green and fixes pushed to `codex/staging`; hosted Vercel interactive browser walkthrough and post-revocation temporary provider checks await authorized operator access).

---

## 2. Architecture & Worker Summary

- **Multi-Tenant Backend (`backend/`):** FastAPI with Supabase ES256/HS256 JWT validation, `account_state` active checks, `token_valid_after` timestamp validation, singleton `platform_principal` CEO AAL2 MFA enforcement, atomic PostgreSQL transition RPCs (`0018_atomic_workflows.sql`), and leased delivery workers (`backend/app/services/delivery.py` backed by `0017_delivery.sql`).
- **Worker Reliability Notes:** Workers use 2-minute leases (`claim_delivery`), `clock_timestamp()`, attempt caps (`5`), exponential backoff (`30s * 2^attempts`), and staging recipient allowlists (`QA_EMAIL_ALLOWLIST`). Free Render web service sleeping behavior prevents claiming continuous zero-gap delivery on sleeping dynos without an external keep-alive or dedicated worker plan.
- **Frontend (`frontend/`):** Next.js 15 App Router with `frontend/next.config.ts` build guard enforcing staging Supabase + staging Render API endpoints when `VERCEL_GIT_COMMIT_REF === "codex/staging"`.

---

## 3. Defects Found & Fixed (`e87a170`)

| Bug ID | Severity | Summary | Resolution |
| :--- | :--- | :--- | :--- |
| `BUG-001` | High | `database/rehearse_restore.py` timed out at `100s` on Windows due to `initdb.exe` hanging when `stdout=subprocess.DEVNULL`. | Switched `pg_ctl` output to temp log file and other PostgreSQL CLI calls to `capture_output=True`; restore + `0018` upgrade rehearsal now passes cleanly (`18s`). |
| `BUG-002` | High | Live sidebar (`Sidebar.tsx`) exposed 4 preview-only `<DemoScopeGate>` routes (`/interactions`, `/documents`, `/commitments`, `/memory`) to live users, showed `/portal` to staff, and failed to filter delegated admin links by granted `capabilities`. | Marked demo-only routes (`demoOnly: true`), restricted `/portal` link to live clients, and enforced capability checks across delegated admin sidebar items. |
| `BUG-003` | High | Live `client` users navigating to `/` (or clicking the `ClientMind AI` logo) hit `<DemoScopeGate>` (`disabled`) instead of rendering `<PortalView />`; restricted routes also showed `DemoScopeGate` instead of fallback `<PortalView />`. | Updated `AppShell.tsx` to allow `/` for live clients (`OverviewView` -> `PortalView`) and show a clean `"Restricted to staff accounts"` notice + `PortalView` on staff routes. |
| `BUG-004` | Medium | Delegated admins lacking `reports` or `clients` fired guaranteed `403` calls on `/analytics` (`fetchEmployeeSelfReportApi`) and `/clients`, and saw `"New Client"` / `"Clients ->"` links + `"Employee"` scope label on `OverviewView`. | Gated `/analytics`, `ClientsView`, `OverviewView`, `TopBar` `"Ask AI"` shortcut, and `TeamView` client-invite option cleanly by actual capabilities (`isDelegatedAdminNo*`). |
| `BUG-005` | Medium | TopBar workspace switcher overflowed `320px` mobile viewports (`348px > 320px`). | Tightened flex container (`min-w-0`), responsive padding, hidden redundant icon <`sm`, and bounded `<select>` width (`max-w-[116px]` mobile / `sm:max-w-[220px]`); `320px`–`1920px` now have zero horizontal overflow. |

See [antigravity-bug-fix-log.md](antigravity-bug-fix-log.md) for full reproduction and verification records.

---

## 4. Test Totals Observed Personally After Fixes

| Category | Executed Command / Target | Result |
| :--- | :--- | :--- |
| Backend Automated Suite | `backend/.venv/Scripts/python.exe -m pytest -q --tb=short` | **`160 passed, 0 failed`** (`6` deprecation warnings, `43.76s`) |
| Frontend TypeScript | `cd frontend; npm.cmd run typecheck` | **Passed (`0` errors)** |
| Frontend Unit Suite | `cd frontend; npm.cmd test` | **`35 passed, 0 failed, 0 skipped`** |
| Frontend Production Build | `cd frontend; npm.cmd run build` | **Passed (`35/35` routes built)** |
| Database Schema Validation | `python -B database/validate_migrations_0001_0016.py` | **Passed (`20` migration files `0001`–`0018` + negative checks)** |
| Database Restore Rehearsal | `python -B database/rehearse_restore.py` | **Passed (`18s`: `0010` dump -> `pg_restore` -> `0018` upgrade)** |
| Local Chromium Role/Guest Smoke | `python -B frontend/tests/browser_smoke.py` | **Passed (`7` role/account states + `34` guest redirects)** |
| Local Chromium Extended QA | `python -B frontend/tests/browser_qa_extended.py` | **Passed (`8` viewports `320px`–`1920px`, team-only admin, live client portal, sign-out)** |
| Hosted Render Staging API | Live HTTPS probes to `clientmind-qa-api.onrender.com` | **Passed** (`health` `200`, staging CORS `200`, prod CORS `400`, `14/14` protected routes `401`, invalid login `401`) |
| Hosted Vercel Staging Browser | `clientmind-ai-git-codex-staging-letmein-76-s-projects.vercel.app` | **BLOCKED** by Vercel Deployment Protection SSO login (`https://vercel.com/login?next=%2Fsso-api...`) |

---

## 5. Remaining Limitations
1. Hosted Vercel browser E2E requires disabling Deployment Protection or authenticating an operator Vercel session + temporary synthetic staging logins/CEO TOTP.
2. Live external providers (Brevo, Groq, Hindsight Cloud) have temporary keys intentionally removed from Render staging per security policy; worker retries and fallback modes were tested cleanly offline (`test_delivery.py`, `test_phase9_ai_security.py`), while historical live provider tests remain recorded in Codex's earlier [clientmind-staging-verification.md](clientmind-staging-verification.md).
3. `npm.cmd run lint` is unconfigured (`next lint` prompts interactively for `.eslintrc`).
4. Malware/antivirus scanning for uploaded attachments is not implemented (only structural UTF-8/PDF/DOCX magic-byte and size checks exist).
