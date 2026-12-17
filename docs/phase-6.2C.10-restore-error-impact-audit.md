# ClientMind AI — Phase 6.2C.10: Restore Error Impact Audit

**Date:** 16 December 2026 (`2026-12-16T22:57+05:30`)  
**Audited Database:** `clientmind_restore_rehearsal` (`127.0.0.1:5432`, PostgreSQL `17.12`)  
**Audited Archive:** `C:\Users\saich\AppData\Local\ClientMindAI\backups\staging\clientmind-staging-20261216T171802Z-649907ec.dump` (`386,906` bytes, `590` TOC entries, SHA-256 `9e5692536b7535cee7545134afecb29364e8b4b676f0d14bbe1389b5a9814463`)  
**Final Verdict:** **PASS — All application-critical objects are recoverable, with only understood platform-specific omissions.**

---

## 1. Complete Classification of All 263 `pg_restore` Errors

All `263` errors recorded in `pg_restore` (exit code `1`) fall into exactly two non-application causes (`0` unexplained errors):

### 1.1 By Missing Dependency / Error Reason

| Error Cause | Missing Dependency | Count | Share |
|---|---|---:|---:|
| Missing Supabase cluster role | `dashboard_user` | `105` | 39.9% |
| Missing Supabase cluster role | `supabase_auth_admin` | `45` | 17.1% |
| Missing Supabase cluster role | `supabase_storage_admin` | `38` | 14.4% |
| Missing Supabase cluster role | `supabase_admin` | `38` | 14.4% |
| Missing Supabase cluster role | `supabase_realtime_admin` | `27` | 10.3% |
| Missing Supabase cluster role | `pgbouncer` | `2` | 0.8% |
| Unavailable Supabase extension | `supabase_vault` (`supabase_vault.control` + `vault.*`) | `8` | 3.0% |
| **Unexplained / application failures** | None | **`0`** | **0.0%** |
| **Total** | | **`263`** | **100.0%** |

### 1.2 By SQL Operation & Missing Dependency

| Dependency | SQL Operation | Count |
|---|---|---:|
| `dashboard_user` | `REVOKE` / `GRANT` ACL | `105` |
| `supabase_auth_admin` | `ALTER TABLE ... OWNER TO` | `27` |
| `supabase_storage_admin` | `ALTER FUNCTION ... OWNER TO` | `24` |
| `supabase_realtime_admin` | `ALTER FUNCTION ... OWNER TO` | `19` |
| `supabase_admin` | `ALTER DEFAULT PRIVILEGES` | `15` |
| `supabase_storage_admin` | `ALTER TABLE ... OWNER TO` | `10` |
| `supabase_auth_admin` | `ALTER TYPE ... OWNER TO` | `9` |
| `supabase_admin` | `ALTER FUNCTION ... OWNER TO` | `8` |
| `supabase_admin` | `ALTER EVENT TRIGGER ... OWNER TO` | `6` |
| `supabase_admin` | `ALTER SCHEMA ... OWNER TO` (incl. stderr line-1 `auth` schema wrapper) | `6` |
| `supabase_realtime_admin` | `ALTER TYPE ... OWNER TO` | `5` |
| `supabase_auth_admin` | `ALTER FUNCTION ... OWNER TO` | `4` |
| `supabase_storage_admin` | `REVOKE` / `GRANT` ACL | `3` |
| `supabase_auth_admin` | `ALTER DEFAULT PRIVILEGES` | `3` |
| `supabase_realtime_admin` | `ALTER TABLE ... OWNER TO` | `2` |
| `supabase_admin` | `REVOKE` / `GRANT` ACL | `2` |
| `supabase_auth_admin` | `REVOKE` / `GRANT` ACL | `1` |
| `supabase_auth_admin` | `ALTER SEQUENCE ... OWNER TO` | `1` |
| `supabase_admin` | `ALTER TABLE ... OWNER TO` | `1` |
| `supabase_storage_admin` | `ALTER TYPE ... OWNER TO` | `1` |
| `supabase_realtime_admin` | `REVOKE` / `GRANT` ACL | `1` |
| `pgbouncer` | `ALTER SCHEMA ... OWNER TO` | `1` |
| `pgbouncer` | `REVOKE` / `GRANT` ACL | `1` |
| `supabase_vault` | `CREATE EXTENSION IF NOT EXISTS supabase_vault WITH SCHEMA vault` | `1` |
| `supabase_vault` | `COMMENT ON EXTENSION supabase_vault` | `1` |
| `supabase_vault` | `COPY vault.secrets ... FROM stdin` | `1` |
| `supabase_vault` | `GRANT ...` on `vault.secrets`, `vault.decrypted_secrets`, `vault._crypto_aead_det_decrypt`, `vault.create_secret`, `vault.update_secret` | `5` |
| **Total** | | **`263`** |

**Critical verification:** Every `missing_role` failure was strictly on ownership assignment (`ALTER ... OWNER TO`), role-specific ACL (`GRANT`/`REVOKE`), or `ALTER DEFAULT PRIVILEGES`. Zero `CREATE SCHEMA`, `CREATE TYPE`, `CREATE TABLE`, `CREATE SEQUENCE`, `CREATE FUNCTION`, `CREATE INDEX`, `CREATE TRIGGER`, `CREATE EVENT TRIGGER`, `CREATE PUBLICATION`, `ALTER TABLE ... ADD CONSTRAINT`, or `ALTER TABLE ... ENABLE ROW LEVEL SECURITY` statements failed outside `supabase_vault`.

---

## 2. Restored Objects vs Omitted Objects (Archive TOC Comparison)

### 2.1 Objects Successfully Restored

| Object Category | Archive TOC | Restored in `clientmind_restore_rehearsal` | Verification Notes |
|---|---:|---:|---|
| **Non-system schemas** | `8` (`CREATE SCHEMA`) + `public` | **`9`** | `auth`, `extensions`, `graphql`, `graphql_public`, `pgbouncer`, `public`, `realtime`, `storage`, `vault` |
| **Application tables (`public`)** | `0` | **`0`** | Expected empty pre-migration staging baseline |
| **Auth tables (`auth`)** | `27` | **`27`** | All `27` tables restored; owned by `postgres` locally |
| **Auth functions (`auth`)** | `4` | **`4`** | `auth.email()`, `auth.jwt()`, `auth.role()`, `auth.uid()` |
| **Auth sequences (`auth`)** | `1` | **`1`** | `auth` sequence restored |
| **Storage tables (`storage`)** | `10` | **`10`** | `storage.buckets`, `storage.objects`, `storage.migrations`, etc. |
| **Storage functions (`storage`)** | `24` | **`24`** | Including `storage.extension(text)` and folder helpers |
| **Realtime tables (`realtime`)** | `3` | **`3`** | `messages`, `schema_migrations`, `subscription` (`1` sequence, `19` functions) |
| **Other functions & views** | `extensions`, `graphql_public`, `pgbouncer` | **`57` functions, `2` views** | `extensions`: `55` funcs + `2` views; `graphql_public`: `1`; `pgbouncer`: `1` (`104` total non-system functions) |
| **Indexes (non-system)** | `92` explicit + constraint indexes | **`145`** | `auth`: `112`, `storage`: `27`, `realtime`: `6` |
| **Constraints (non-system)** | `53` table constraints + `30` `FK` + `1` `CHECK` + PK/UK/NOT NULL | **`141`** | `30/30` `FK` (`24` `auth`, `6` `storage`), `40/40` `PK` (`27` `auth`, `10` `storage`, `3` `realtime`), `13` `UNIQUE`, `58` `CHECK` |
| **Table triggers (non-system)** | `12` (`11` `storage` + `1` `realtime`) | **`12`** | `storage.buckets` (`9`), `storage.objects` (`2`), `realtime.subscription` (`1`) |
| **Event triggers & publications** | `6` event triggers, `1` publication | **`6` / `1`** | `issue_*` (`4`), `pgrst_*` (`2`), `supabase_realtime` publication (`1`) |
| **Installed extensions** | `4` (`pg_stat_statements`, `pgcrypto`, `uuid-ossp`, `supabase_vault`) | **`3` + `plpgsql`** | `pg_stat_statements 1.11`, `pgcrypto 1.3`, `uuid-ossp 1.1` (all in `extensions` schema) |
| **RLS-enabled tables / policies** | `27` `ROW SECURITY`, `0` policies | **`27` / `0`** | `auth` (`16`), `storage` (`10`, including `storage.objects`), `realtime` (`1`) |

### 2.2 Baseline Row Counts Verified (`auth`, `storage`, `realtime`, `public`)

All `40` restored tables were queried for exact row counts:
- **Zero-row user/tenant/bucket baseline confirmed (`0` rows each):**
  - `auth.users = 0`, `auth.identities = 0`, `auth.sessions = 0`, `auth.refresh_tokens = 0`, `auth.audit_log_entries = 0`, and all remaining `21` non-migration `auth.*` tables (`0` rows).
  - `storage.buckets = 0`, `storage.objects = 0`, `storage.s3_multipart_uploads = 0`, `storage.s3_multipart_uploads_parts = 0`, `storage.buckets_analytics = 0`, `storage.buckets_vectors = 0`, `storage.vector_indexes = 0`, `storage.bucket_lifecycle_states = 0`, `storage.lifecycle_abandoned_artifacts = 0`.
  - `realtime.messages = 0`, `realtime.subscription = 0`.
- **Internal Supabase migration-tracking rows restored intact:**
  - `auth.schema_migrations = 85` rows
  - `storage.migrations = 83` rows
  - `realtime.schema_migrations = 101` rows

### 2.3 Objects Not Restored & Vault Clean-Omission Check

1. **`supabase_vault` & `vault.*` objects (cleanly omitted — `0` partial artifacts):**
   - `pg_class` in `vault`: `0`
   - `pg_proc` in `vault`: `0`
   - `pg_type` in `vault`: `0`
   - `pg_extension` (`supabase_vault`): `0`
   - `vault` schema itself exists as an empty schema container (`0` tables, `0` views such as `vault.decrypted_secrets`, `0` functions). Nothing in `vault` was half-installed or corrupted.
2. **Cluster-global roles (`supabase_admin`, `supabase_auth_admin`, `supabase_storage_admin`, `supabase_realtime_admin`, `dashboard_user`, `pgbouncer`):** Not part of single-database `pg_dump` archives; `ALTER ... OWNER TO` / ACLs for those roles failed while objects were restored cleanly under `postgres`. Roles used by ClientMind AI (`anon`, `authenticated`, `service_role`, `postgres`) already exist locally.

---

## 3. Dependency Audit Against ClientMind AI Migrations & Application Code

Static inspection of `database/migrations/` (`0001`–`0008`), [verify-staging.sql](file:///d:/ClientMind%20AI/database/verify-staging.sql), [check-6.2C-final.sql](file:///d:/ClientMind%20AI/database/check-6.2C-final.sql), and `backend/app/` confirms:

- **Zero dependencies on any omitted object:** Neither ClientMind AI SQL migrations nor Python backend code reference `supabase_vault`, `vault.*`, `dashboard_user`, `pgbouncer`, `realtime.*`, `supabase_admin`, `supabase_auth_admin`, `supabase_storage_admin`, `supabase_realtime_admin`, `uuid-ossp`, or `pg_stat_statements`.
- **Every prerequisite required by migrations `0001`–`0008` is present and verified in `clientmind_restore_rehearsal`:**
  - `auth.users` table and `auth.uid()` function (`0002_rls_policies.sql`, `0006_tenant_integrity.sql`).
  - `storage.buckets` and `storage.objects` with RLS enabled (`0003_activity.sql`, `0006_tenant_integrity.sql`).
  - Built-in `gen_random_uuid()` (`0001_initial_schema.sql` uses `gen_random_uuid()` exclusively and makes zero calls to `extensions.gen_random_bytes()`, `digest()`, `hmac()`, or `crypt()`).
  - Roles `postgres`, `anon`, `authenticated`, `service_role` (`0001a`–`0008`).

---

## 4. Impact on Database Recovery, Limitations & Readiness

1. **Impact on database recovery:** **None for ClientMind AI application data or schema.** The `263` errors represent expected PostgreSQL behavior when restoring a managed Supabase full-database `pg_dump` onto a local non-Supabase PostgreSQL cluster that lacks `pg_dumpall` cluster globals and Supabase's proprietary `supabase_vault` C extension.
2. **Remaining limitations (already documented):**
   - Future logical `pg_restore` targeting a *managed Supabase* instance must restore application scope (`--schema=public` with `--no-owner` where needed) or use Supabase Pro+ PITR, because managed Supabase forbids superuser writes into `auth`/`storage` schemas owned by `supabase_auth_admin`/`supabase_storage_admin`.
   - `pg_dump` does not copy S3 Storage object binaries or make managed GoTrue password hashes portable across separate projects without Admin API / CLI tooling.
   - Staging currently has `0` application tables (`public` empty); once migrations `0001`–`0008` are executed in staging, another staging dump + rehearsal should confirm the `12` application tables (`businesses`, `users`, `business_members`, `client_assignments`, `clients`, `interactions`, `documents`, `commitments`, `ai_sessions`, `memory_audit`, `notifications`, `business_invitations`) recover cleanly.
3. **Sufficiency for staging migration preparation:** **Sufficient.** Together with the verified baseline dump (`9e5692536b7535cee7545134afecb29364e8b4b676f0d14bbe1389b5a9814463`), live pre-migration state (`0` application tables, `0` Auth users, `0` Storage buckets/objects) and full schema/Auth/Storage base recoverability are proven.

---

## 5. Strict Isolation Confirmation

- Zero Supabase connections were opened.
- Zero migrations, remote writes, or schema changes occurred.
- `clientmind_restore_rehearsal` and the original backup archive (`9e5692536b7535cee7545134afecb29364e8b4b676f0d14bbe1389b5a9814463`) were neither altered nor dropped, and no fake Supabase roles or external extensions were created.

**Final Verdict:** **PASS — All application-critical objects are recoverable, with only understood platform-specific omissions.**
