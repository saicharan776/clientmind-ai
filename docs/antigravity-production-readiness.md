# ClientMind AI — Antigravity Production Readiness Checklist

**Date:** 2026-12-19  
**Target Production (DO NOT MODIFY WITHOUT EXPLICIT APPROVAL):**
- Branch: `master`
- Frontend: `https://clientmind-ai.vercel.app`
- Backend: `clientmind-ai-api` (Render)
- Supabase: `pekzbvylferbhtnpaysu`

| Gate Item | Current Evidence / Status | Operator Pre-Release Action Required |
| :--- | :--- | :--- |
| **1. Database Backup** | Local PG17 backup-restore-upgrade rehearsal (`rehearse_restore.py`) **PASSED** cleanly (`18s`). | Run `database/backup-staging.ps1` / production pre-migration `pg_dump` + verify SHA-256 checksum & `pg_restore --list` before any production SQL. |
| **2. Migration Order & Validation** | All `20` migration files (`0001`–`0018`) validated cleanly on PG17 (`validate_migrations_0001_0016.py`). | Inventory exact applied migrations in `pekzbvylferbhtnpaysu` first (`0001`–`0008` applied -> verify `0009`–`0010` before applying `0011`–`0018` in exact order per [production-migration-plan.md](production-migration-plan.md)). Never replay `0006` on an already-initialized DB. |
| **3. Backend & Worker Env Vars** | All env var names documented in [environment-variable-checklist.md](environment-variable-checklist.md). | Confirm `APP_ENV=production`, `CORS_ORIGINS=https://clientmind-ai.vercel.app`, `SUPABASE_*`, `GROQ_*`, `HINDSIGHT_*`, `BREVO_API_KEY`, `INVITE_SENDER`, `INVITE_ORIGIN`, `DELIVERY_ENABLED=true`, `CEO_REQUIRE_MFA=true` in Render. |
| **4. Vercel Deployment & Redirects** | Production build (`35/35` routes), `tsc` (`0` errors), and staging build guard (`next.config.ts`) verified. | Configure Vercel production env vars (`NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, `NEXT_PUBLIC_API_BASE_URL`), ensure `NEXT_PUBLIC_ENABLE_DEMO_MODE` is unset/false, and verify Supabase Auth redirects (`/reset-password`, `/join`, `/activate`, `/accept-invite`). |
| **5. External Providers (Groq / Hindsight / Brevo)** | Fallback/degraded/retry paths verified offline (`160` backend tests); temporary staging keys removed. | Populate production keys in Render dashboard only (never commit) and run 1 post-deploy synthetic smoke test per provider. |
| **6. Background Worker** | Leased `claim_delivery` / `finish_delivery` + `test_delivery.py` verified. | Evaluate upgrading Render plan or scheduling worker keep-alive if continuous email/memory polling is required on production (free tier sleeps when idle). |
| **7. Hosted Staging Browser UAT** | Local Playwright verified 7 roles + 34 routes + 8 viewports (`320px`–`1920px`); Render staging API verified live (`health`, CORS, `401` matrix). | Sign in to Vercel SSO & complete interactive hosted staging multi-role walkthrough (`CEO MFA`, `Founder`, `Delegated Admin`, `Employee`, `Client Portal`) before approving production merge/deploy. |
| **8. Rollback & CEO Binding** | `production-rollback-plan.md` & `scripts/provision_ceo.py` ready. | Generate & apply out-of-band CEO binding SQL (`provision_ceo.py`) on production DB and verify TOTP MFA enrollment immediately. |
