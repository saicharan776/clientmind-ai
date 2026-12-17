# ClientMind AI — Phase 6.2C.13: Independent Security & Recovery Acceptance Audit

**Date:** 16 December 2026 (`2026-12-16T23:12+05:30`)  
**Audited Components:** [storage_backup.py](file:///d:/ClientMind%20AI/backend/app/services/storage_backup.py), [storage_backup.py](file:///d:/ClientMind%20AI/backend/scripts/storage_backup.py), [test_storage_backup.py](file:///d:/ClientMind%20AI/backend/tests/test_storage_backup.py), [phase-6.2C.12-storage-backup-recovery-design.md](file:///d:/ClientMind%20AI/docs/phase-6.2C.12-storage-backup-recovery-design.md), [phase-6.2C.12-auth-recovery-inventory.md](file:///d:/ClientMind%20AI/docs/phase-6.2C.12-auth-recovery-inventory.md), [phase-6.2C.12-implementation-report.md](file:///d:/ClientMind%20AI/docs/phase-6.2C.12-implementation-report.md)  
**Final Acceptance Decision:** **PASS — Independent audit finds the implementation safe for controlled live testing.** *(All confirmed high/medium audit defects were fixed and verified offline `92/92`; live Supabase Storage & end-to-end Auth recovery remain unverified until controlled live staging verification.)*

---

## 1. Findings by Severity & Confirmed Defects Resolved

| Severity | Finding & Confirmed Defect | Fix Applied & Verified | Status |
|---|---|---|---|
| **High** | **Missing target `project_ref` check on restore:** CLI `restore` discarded `project_ref` from `_build_storage_client()`, and `restore_storage_backup()` did not reject mismatched target Supabase projects (risking cross-environment restore into the wrong project). | Added `target_project_ref` and `allow_cross_project` parameters to `restore_storage_backup()` (failing closed on mismatch unless `--allow-cross-project`), and wired CLI `restore` to validate `project_ref` by default. | **FIXED & TESTED** |
| **High** | **Manifest tampering, symlink & stray-file gaps in `verify_backup()`:** Removing entries from `manifest["objects"]` while leaving `summary` unchanged was undetected; symlinks under `objects/` pointing within `backup_dir` and stray undeclared files in `objects/` were not flagged. | Updated `verify_backup()` to verify `summary` (`bucket_count`, `object_count`, `total_bytes`) and per-bucket totals, reject any symlink (`is_symlink()` + `_reject_symlink_ancestors()`), and flag `unexpected_files`. | **FIXED & TESTED** |
| **Medium** | **Bucket compatibility blind spot:** `_validate_bucket_compatibility()` ignored destination `file_size_limit` / `allowed_mime_types` restrictions when the manifest values were `None` / `[]`. | Enforced exact comparison on `public`, `file_size_limit`, and `allowed_mime_types` whenever either manifest or destination constrains them. | **FIXED & TESTED** |
| **Medium** | **Missing idempotent upload retry on restore:** `_download_with_retry()` handled backup downloads, whereas `restore_storage_backup()` did not retry transient upload/verification failures or check `exists()` + remote SHA-256 if an upload timed out after landing on the server. | Added `_upload_and_verify_with_retry()` (`overwrite=False` checks `exists()` + downloads & hashes remote bytes on retry instead of blindingly failing or overwriting). | **FIXED & TESTED** |
| **Medium** | **CLI secret/traceback hygiene & OS permission hardening:** Unhandled client/HTTP exceptions in CLI could expose raw exception tracebacks; backup folders lacked explicit restrictive file modes / Windows ACL lockdown. | Wrapped `main()` in sanitized JSON error handling, applied `0o700`/`0o600` POSIX modes in service writes, and added Windows `icacls /inheritance:r` lockdown to live CLI backups. | **FIXED & TESTED** |
| **Low / Test Gap** | **Missing edge-case coverage + test ordering bug:** Initial 7 tests omitted empty-bucket (`0` objects) baseline, concurrent deletion mid-backup, manifest summary tampering, stray files, symlinks, and same-second directory ordering in tests caused nondeterminism. | Added 3 regression test suites covering all missing scenarios (fixed test assertion for same-second runs; symlink guard exercised via OS symlink or `is_symlink` fallback when OS Developer Mode is absent). | **FIXED & TESTED** |

---

## 2. Independent Audit Review by Area

- **A. Backup Correctness (`PASS`):** Enumerates all buckets via `list_buckets()`, recurses virtual folders with offset pagination (`limit`/`offset`), fails closed on duplicate full paths (`DuplicateObjectPathError`), treats concurrent object deletions/truncations as hard failures leaving `manifest.json` in `status="failed"` (never `"complete"`), writes via atomic `.part.` + `fsync` + `os.replace`, and handles Windows paths >260 chars cleanly via `_fs_path()`.
- **B. Restore Security (`PASS`):** `dry_run=True` by default; live writes require both `dry_run=False` and `authorize_write=True` (`PermissionError` otherwise); rejects incomplete/tampered manifests before contacting Storage; rejects mismatched `project_ref` and bucket metadata conflicts; prevents overwrites (`exists()` check + `upsert="false"` when `overwrite=False`); verifies uploaded remote bytes via post-upload `download()` + size/SHA-256 match.
- **C. Security (`PASS`):** Enforces `ensure_outside_repo()`, single-segment `bucket_id`, normalized relative segments without `..`/`\`/drive prefixes, symlink rejection (`is_symlink()`), secret-free `manifest.json` & CLI outputs, env-var-only credential loading, and restrictive permissions. *(Windows `icacls` restriction in CLI `backup` runs only on live Windows CLI invocation and was not invoked in sandboxed unit tests.)*
- **D. Testing (`PASS`):** Reviewed existing 7 tests and added 3 comprehensive tests covering empty buckets, concurrent object deletion, summary tampering, unexpected files, symlinks, cross-project ref rejection, tighter destination bucket checks, idempotent upload retry, and CLI failure scrubbing.
- **E. Auth Recovery Review (`DOCUMENTED — NOT LIVE-VERIFIED`):**
  - **Database-recoverable (inspectable in `pg_dump`):** `auth.users` (`id` UUIDs, emails, `encrypted_password`, metadata), `auth.identities`, `auth.mfa_factors`.
  - **External to `pg_dump`:** Site URL, Redirect URLs, OAuth client IDs/secrets, SMTP credentials, JWKS / JWT signing keys (`{SUPABASE_URL}/auth/v1/.well-known/jwks.json`), plus Auth hooks, custom email templates, password/HIBP policies, and token expiry/rotation settings.
  - **Missing recovery dependencies & caveats:** Direct superuser `pg_restore` into managed `auth` is restricted; current Free tier lacks Pro+ Dashboard Restore-to-New-Project / PITR. **End-to-end Auth recovery is NOT verified** and must remain clearly separated from offline-tested Storage tooling.

---

## 3. Offline Test Execution Results (Post-Fix Final Run)

Command executed (`sys.addaudithook` blocking external network and `.env`/`.env.local` reads):
```powershell
cd backend; .venv\Scripts\python.exe -B tests/run_offline.py
```

- **Result:** **`92 passed, 1 warning in 11.34s`** (`82` existing backend tests + `10` Storage backup/recovery tests in [test_storage_backup.py](file:///d:/ClientMind%20AI/backend/tests/test_storage_backup.py); `0` failed, `0` skipped, `Blocked network attempts: 0`).

---

## 4. Remaining Limitations & Exact Live-Test Requirements

### Remaining Limitations
1. **Live Supabase Storage `storage3` behavior untested:** All tests ran against `FakeStorageClient`/`FakeBucketClient` (`list()` folder pagination shape, `exists()`, `create_bucket()`, `upload()`, `download()` behavior against live Supabase Storage remain untested until controlled live staging verification).
2. **Symlink creation fallback:** On Windows without Developer Mode/elevated symlink privilege, real filesystem symlink creation raises `OSError`, so the symlink rejection check exercised `Path.is_symlink` monkeypatching in that sub-assertion.
3. **Auth end-to-end recovery untested:** Free-tier staging lacks Pro+ PITR/Dashboard Restore-to-New-Project, and Auth user export/rebuild has not been tested live (`0` Auth users currently).

### Exact Controlled Live-Test Requirements (After Staging Migrations `0001`–`0008`)
1. Run `python backend/scripts/storage_backup.py backup` against empty staging (`client-documents`) -> confirm `status: "complete"`, `bucket_count: 1`, `object_count: 0`, and restrictive Windows ACL on the output directory.
2. Upload 1 non-sensitive synthetic test file (`.txt`/`.pdf`), run `backup`, run `verify` -> confirm SHA-256 and `size_bytes` match, plus `public.documents` count == `storage.objects` count.
3. Delete the synthetic test object from `client-documents`, run `restore` (dry-run) -> confirm `would_upload == 1` and `conflicts == []`; then run `restore --execute --authorize-write` -> confirm `uploaded == 1`, `verified == 1`, `mismatched_paths == []`; then test conflict preservation (`restore --execute --authorize-write` without `--overwrite`) -> confirm `conflicts` skips overwrite cleanly.
4. Confirm Auth inventory settings (Site URL, Redirect URLs, provider list, token expiry) are recorded securely outside Git before creating persistent test users.

---

**Final Acceptance Decision:** **PASS — Independent audit finds the implementation safe for controlled live testing.**
