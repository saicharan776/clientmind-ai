# ClientMind AI — Phase 6.2C.12: Storage Binary Backup & Recovery Design

**Date:** 16 December 2026  
**Target Architecture:** ClientMind AI Backend Document Storage (`client-documents` private bucket, `public.documents`, deterministic `uuid5` pathing, SHA-256 verification)

---

## 1. Existing Architecture Summary

- **Bucket definition (`0003_activity.sql`):** Private bucket `client-documents` (`public = false`, `file_size_limit = 5000000`, `allowed_mime_types = ['application/pdf', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'text/plain']`).
- **Metadata & integrity constraints (`0001`, `0004`, `0006`):**
  - `public.documents` stores `business_id`, `client_id`, `uploaded_by`, `file_name`, `file_type`, `file_size_bytes` (`<= 5000000`), `file_sha256` (`^[a-f0-9]{64}$`, `NOT NULL`, per-client unique), and `storage_path` (`^{business_id}/{client_id}/{uuid}.{file_type}$`).
- **Upload workflow ([activity.py](file:///d:/ClientMind%20AI/backend/app/api/v1/activity.py#L227-L273)):**
  - Staff-only upload validates 5 MB max, extracts UTF-8 TXT / PDF (<= 60 pages) / DOCX text (<= 20,000 chars), hashes bytes (`sha256`), computes deterministic `uuid5(NAMESPACE_URL, f"clientmind-doc:{business_id}:{client_id}:{digest}:{kind}")`, uploads via backend `service_role` client to `client-documents/{business_id}/{client_id}/{doc_uuid}.{kind}`, and cleans up orphaned objects if the DB insert fails.
- **Why PostgreSQL dumps are insufficient alone:** `pg_dump` captures `public.documents`, `storage.buckets`, and `storage.objects` rows, **never** S3 object binary bytes.

---

## 2. Implemented Tooling

- **Core service module:** [storage_backup.py](file:///d:/ClientMind%20AI/backend/app/services/storage_backup.py)
- **CLI runner:** [storage_backup.py](file:///d:/ClientMind%20AI/backend/scripts/storage_backup.py) (subcommands: `backup`, `verify`, `restore`)

### 2.1 Backup Design (`backup_storage`)
1. **Path containment:** Rejects any destination inside `D:\ClientMind AI` (`ensure_outside_repo`); defaults CLI output to `%LOCALAPPDATA%\ClientMindAI\backups\staging\storage\storage-<ref>-<UTC>-<shortid>\`.
2. **Path traversal protection:** Validates every `bucket_id` (single segment) and `object_path` (`[A-Za-z0-9._-]+` segments, no `..`, `\`, leading `/`, or drive prefixes).
3. **Bucket & object enumeration:** Lists buckets (`storage.list_buckets()`), recursively walks virtual prefixes via offset pagination (`iter_bucket_objects`, `sortBy: name asc`), and fails closed on duplicate object paths (`DuplicateObjectPathError`).
4. **Resilient download & partial-download prevention:**
   - Retries transient errors (`max_retries=2`), validates downloaded byte count against `metadata.size` when reported, writes to `.part.<guid>` temporary files, flushes/`fsync`s, and atomically replaces final files.
   - Writes `manifest.json` with `status: "in_progress"` before starting, `"failed"` on exception, and `"complete"` only after every bucket and file succeeds.
5. **Credential & content safety:** Reads `SUPABASE_URL` / `SUPABASE_SERVICE_ROLE_KEY` exclusively from environment variables in CLI; never logs credentials, URLs with keys, or file contents; stores only `project_ref`, bucket configs, object paths, `size_bytes`, `sha256`, `mime_type`, and timestamps.

### 2.2 Manifest Integrity & Recovery Design (`verify_backup` / `restore_storage_backup`)
1. **Strict pre-restore verification (`verify_backup`):**
   - Rejects missing/malformed `manifest.json` or `status != "complete"` (`IncompleteBackupError`).
   - Rejects stray `.part.` temporary files or duplicate manifest paths.
   - Verifies every object exists on disk with exact `size_bytes` and `sha256`.
2. **Dry-run by default & explicit write gate:**
   - `restore_storage_backup` defaults to `dry_run=True` (zero mutations).
   - Live writes require **both** `dry_run=False` (`--execute`) and `authorize_write=True` (`--authorize-write`).
3. **Bucket & overwrite protection:**
   - Fails closed if destination buckets are missing (unless `--create-missing-buckets` is explicitly passed) or if `public`, `file_size_limit`, or `allowed_mime_types` mismatch the manifest (`StorageBucketConflictError`).
   - Checks `bucket.exists(object_path)` and sends `upsert: "false"` when `overwrite=False`, reporting existing paths in `conflicts` rather than silently overwriting.
4. **Post-upload verification:** After each upload, re-downloads remote bytes and checks `len(bytes) == size_bytes` and `sha256 == expected_sha256`, reporting `uploaded`, `verified`, `conflicts`, `missing`, `mismatched`, and `failed`.

---

## 3. PostgreSQL + Storage Reconciliation Procedure (Post-Recovery)

1. Restore PostgreSQL database (`public.documents`, `storage.buckets`, `client-documents` configuration).
2. Run `python backend/scripts/storage_backup.py verify --backup-dir <backup_dir>`.
3. Run `python backend/scripts/storage_backup.py restore --backup-dir <backup_dir>` (dry-run) to inspect `would_upload` and `conflicts`.
4. With explicit approval, execute `restore --execute --authorize-write` and verify `mismatched == 0` and `failed == 0`.
5. Reconcile in PostgreSQL: `SELECT count(*) FROM public.documents` == `SELECT count(*) FROM storage.objects WHERE bucket_id = 'client-documents'` and every `public.documents.storage_path` exists in `storage.objects.name`.
