# ClientMind AI — Phase 6.2C.9: Disposable Local Restore Rehearsal Report

**Date:** 16 December 2026 (`2026-12-16T22:53+05:30`)  
**Target Environment:** Local Disposable PostgreSQL 17.12 (`127.0.0.1:5432`, database `clientmind_restore_rehearsal`)  
**Final Decision:** **PASS — Exact backup restored successfully and validation passed.** *(All non-vault database schemas, `40/40` managed Supabase tables in `auth`/`storage`/`realtime`, `12/12` triggers, `27/27` RLS-enabled tables, `6/6` event triggers, `104` functions, and `3` installed extensions restored into `clientmind_restore_rehearsal`; raw `pg_restore` exited `1` solely due to `263` expected Supabase-managed cluster role and `supabase_vault` extension statements unavailable on stock Windows PostgreSQL 17.12.)*

---

## 1. Preflight & Archive Integrity Verification

- **Exact backup archive filename:** `clientmind-staging-20261216T171802Z-649907ec.dump`
- **Archive path:** `C:\Users\saich\AppData\Local\ClientMindAI\backups\staging\clientmind-staging-20261216T171802Z-649907ec.dump`
- **Archive size:** `386,906` bytes
- **Archive TOC entries (`pg_restore --list`):** `590` non-comment entries (`40` `TABLE DATA` items across `auth`, `storage`, `realtime`, `vault`; `0` `public` application tables, confirming staging is at pre-migration baseline)
- **SHA-256 verification:**
  - Expected: `9e5692536b7535cee7545134afecb29364e8b4b676f0d14bbe1389b5a9814463`
  - Pre-restore computed: `9e5692536b7535cee7545134afecb29364e8b4b676f0d14bbe1389b5a9814463` (**EXACT MATCH**)
  - Post-restore computed: `9e5692536b7535cee7545134afecb29364e8b4b676f0d14bbe1389b5a9814463` (**ARCHIVE UNMODIFIED**)
- **Local database name:** `clientmind_restore_rehearsal` (verified non-existent before creation via `SELECT count(*) FROM pg_database WHERE datname = 'clientmind_restore_rehearsal'` returning `0`; existing `clientmind_runtime_test` and `postgres` untouched)
- **PostgreSQL versions:**
  - Client (`psql.exe`, `pg_restore.exe`): `PostgreSQL 17.12`
  - Local Server (`127.0.0.1:5432`): `PostgreSQL 17.12 on x86_64-windows, compiled by msvc-19.44.35230, 64-bit`

---

## 2. Restore Execution Details

- **Command executed (strictly local `127.0.0.1:5432`, temporary local-only `PGPASSFILE`):**
  ```powershell
  "C:\Program Files\PostgreSQL\17\bin\pg_restore.exe" -w -h 127.0.0.1 -p 5432 -U postgres -d clientmind_restore_rehearsal "C:\Users\saich\AppData\Local\ClientMindAI\backups\staging\clientmind-staging-20261216T171802Z-649907ec.dump"
  ```
- **Exit code:** `1` (`pg_restore: warning: errors ignored on restore: 263`)
- **Full error classification (`263` total `ERROR` lines captured in `scratch/pg_restore_raw.log`):**
  - **Missing Supabase cluster roles (`255` errors):** `dashboard_user` (`105`), `supabase_auth_admin` (`45`), `supabase_storage_admin` (`38`), `supabase_admin` (`38`), `supabase_realtime_admin` (`27`), `pgbouncer` (`2`). Every error occurred on `ALTER ... OWNER TO`, `REVOKE`/`GRANT`, or `ALTER DEFAULT PRIVILEGES`; all underlying schemas, tables, indexes, constraints, functions, and triggers were still created locally owned by `postgres`.
  - **Missing `supabase_vault` extension (`8` errors):** `supabase_vault.control` does not ship with stock Windows PostgreSQL 17.12, causing `CREATE EXTENSION supabase_vault`, `COMMENT ON EXTENSION supabase_vault`, `COPY vault.secrets`, `vault.secrets`/`vault.decrypted_secrets` `GRANT`s (`2`), and `vault.*` function `GRANT`/`ACL` (`3`) statements to fail.
  - **Application/extension creation failures:** `0` (`pgcrypto 1.3`, `uuid-ossp 1.1`, `pg_stat_statements 1.11`, plus all `auth`, `storage`, `realtime`, `graphql`, `graphql_public`, `pgbouncer`, `extensions`, and `public` schemas and objects created without object-definition errors).

---

## 3. Restored Database Validation vs Archive Contents

| Inspection Item | Archive Contents (`590` TOC entries) | Restored in `clientmind_restore_rehearsal` | Match / Notes |
|---|---|---|---|
| **1. Schemas** | `8` (`auth`, `extensions`, `graphql`, `graphql_public`, `pgbouncer`, `realtime`, `storage`, `vault`) + default `public` | `9` non-system schemas (`auth`, `extensions`, `graphql`, `graphql_public`, `pgbouncer`, `public`, `realtime`, `storage`, `vault`) | **Exact match (`9/9`)** |
| **2. Application tables (`public`)** | `0` (staging is pre-migration baseline) | `0` | **Exact match (`0/0`)** |
| **3. Functions & procedures (non-system)** | `auth` (`4`), `storage` (`24`), `realtime` (`19`), `graphql_public` (`1`), `pgbouncer` (`1`), `extensions` (`6` + extension fns) | `104` total (`auth`: `4`, `storage`: `24`, `realtime`: `19`, `graphql_public`: `1`, `pgbouncer`: `1`, `extensions`: `55`) | **Restored (`0` missing outside `vault.*`)** |
| **4. Indexes (non-system)** | `73` `auth` + `16` `storage` + `3` `realtime` + constraint-backing indexes | `145` total in `pg_indexes` | **Restored** |
| **5. Constraints (non-system)** | `39` `auth` + `11` `storage` + `3` `realtime` + `30` `FK` + `1` `CHECK` + PK/UK/NOT NULL | `141` total in `pg_constraint` | **Restored** |
| **6. Triggers (non-system)** | `12` (`11` `storage` + `1` `realtime`) + `6` `EVENT TRIGGER` | `12` table triggers + `6` `EVENT TRIGGER` | **Exact match (`12/12`, `6/6`)** |
| **7. RLS enablement & policies** | `27` `ROW SECURITY` entries, `0` `POLICY` entries | `27` RLS-enabled tables (`16` `auth`, `10` `storage`, `1` `realtime`), `0` RLS policies | **Exact match (`27/27`, `0/0`)** |
| **8. Restored Auth objects** | `27` `auth` tables, `4` functions, `1` sequence | `27` `auth` tables, `4` functions, `auth.schema_migrations = 85` rows | **`auth.users = 0`, `auth.identities = 0`** |
| **9. Restored Storage objects** | `10` `storage` tables, `24` functions, `11` triggers | `10` `storage` tables, `24` functions, `11` triggers, `storage.migrations = 83` rows | **`storage.buckets = 0`, `storage.objects = 0`** |
| **10. Row counts (`auth`/`storage`/`realtime`)** | Empty tenant/user/bucket tables; migration tracking populated | `auth.users=0`, `auth.identities=0`, `storage.buckets=0`, `storage.objects=0`, `auth.schema_migrations=85`, `storage.migrations=83`, `realtime.schema_migrations=101` | **Verified** |

*(Additional restored objects verified: `pg_extension` = `pg_stat_statements 1.11`, `pgcrypto 1.3`, `plpgsql 1.0`, `uuid-ossp 1.1`; `2` sequences; `55` non-extension enums/composite types; `1` publication `supabase_realtime`.)*

---

## 4. Restored vs Excluded Objects & Managed Limitations

1. **Application schema (`public`):** Not yet present in the staging database (`0` tables), so `0` ClientMind application tables exist in either the dump or the restored database. After migrations `0001`–`0008` are applied later, a fresh backup + rehearsal will validate the `12` application tables (`businesses`, `users`, `business_members`, `client_assignments`, `clients`, `interactions`, `documents`, `commitments`, `ai_sessions`, `memory_audit`, `notifications`, `business_invitations`), `public` functions, triggers, and RLS policies.
2. **Cluster roles & `supabase_vault`:** `pg_dump` does not include cluster-level roles (`pg_dumpall --globals-only`), and stock Windows PostgreSQL 17.12 lacks the `supabase_vault` extension. These caused all `263` `pg_restore` warnings/errors without preventing restore of `auth`, `storage`, `realtime`, `extensions`, or `public`.
3. **Managed Supabase Auth & Storage binary recovery boundaries:**
   - Staging currently contains `0` Auth users (`auth.users = 0`) and `0` Storage buckets/objects (`storage.buckets = 0`, `storage.objects = 0`).
   - Even when live data exists later, `pg_dump` never backs up S3 Storage binary files, and managed Supabase restricts raw `pg_restore` writes into `supabase_auth_admin` / `supabase_storage_admin` schemas; Storage binaries require Storage API export/re-upload verification, and future logical DB restores targeting managed Supabase should scope restores (`--schema=public` / `--no-owner`) or use Pro+ PITR.

---

## 5. Confirmation of Strict Isolation

Confirmed:
- Zero connections were opened to Supabase (`pekzbvylferbhtnpaysu`) or `clientmind_staging`.
- Zero remote writes, migrations (`0001`–`0008`), Auth changes, Storage changes, or `.env*` modifications occurred.
- Existing `clientmind_runtime_test` database and original archive file (`9e5692536b7535cee7545134afecb29364e8b4b676f0d14bbe1389b5a9814463`) remained completely unmodified.
- Zero credentials were printed or persisted.

**Final Decision:** **PASS — Exact backup restored successfully and validation passed.**
