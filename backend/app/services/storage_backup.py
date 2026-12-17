"""Offline-testable Supabase Storage binary backup, verification, and recovery service.

Never stores credentials, never writes backups inside the source repository,
and uses atomic temporary files plus SHA-256 verification to reject partial backups.
"""

from __future__ import annotations

import hashlib
import json
import os
import posixpath
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Protocol
from uuid import uuid4

MANIFEST_VERSION = "1.0"
MANIFEST_FILENAME = "manifest.json"
PROJECT_REF_RE = re.compile(r"^https://([a-z0-9]{20})\.supabase\.co/?$", re.IGNORECASE)
SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")
PART_SUFFIX = ".part."

EXTENSION_MIME_FALLBACKS = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
}


class StorageBackupError(Exception):
    """Base error for storage backup and recovery failures."""


class UnsafePathError(StorageBackupError):
    """Raised when a backup destination or object path violates containment rules."""


class DuplicateObjectPathError(StorageBackupError):
    """Raised when Storage enumeration returns duplicate bucket object paths."""


class IncompleteBackupError(StorageBackupError):
    """Raised when a manifest is missing, failed, or still in progress."""


class BackupIntegrityError(StorageBackupError):
    """Raised when local backup files are missing, unexpected, or SHA-256/size mismatched."""


class StorageBucketConflictError(StorageBackupError):
    """Raised when destination bucket settings mismatch manifest expectations."""


class BucketClientProtocol(Protocol):
    """Minimal subset of storage3 SyncBucketActionsMixin used by backup/recovery."""

    def list(self, path: str | None = None, options: dict[str, Any] | None = None) -> list[dict[str, Any]]: ...

    def download(self, path: str) -> bytes: ...

    def exists(self, path: str) -> bool: ...

    def upload(self, path: str, file: bytes, file_options: dict[str, Any] | None = None) -> Any: ...


class StorageClientProtocol(Protocol):
    """Minimal subset of storage3 SyncStorageClient used by backup/recovery."""

    def list_buckets(self) -> list[Any]: ...

    def create_bucket(self, id: str, name: str | None = None, options: dict[str, Any] | None = None) -> Any: ...

    def from_(self, id: str) -> BucketClientProtocol: ...


@dataclass
class BackupRunResult:
    """Summary returned after a Storage binary backup run."""

    project_ref: str
    backup_dir: Path
    manifest_path: Path
    status: str
    bucket_count: int
    object_count: int
    total_bytes: int


@dataclass
class VerificationReport:
    """Integrity report produced by validating a backup directory against manifest.json."""

    backup_dir: Path
    manifest_status: str
    valid_objects: list[str] = field(default_factory=list)
    missing_files: list[str] = field(default_factory=list)
    corrupted_files: list[dict[str, Any]] = field(default_factory=list)
    part_files: list[str] = field(default_factory=list)
    duplicate_paths: list[str] = field(default_factory=list)
    unexpected_files: list[str] = field(default_factory=list)
    summary_mismatches: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return (
            self.manifest_status == "complete"
            and not self.missing_files
            and not self.corrupted_files
            and not self.part_files
            and not self.duplicate_paths
            and not self.unexpected_files
            and not self.summary_mismatches
        )


@dataclass
class RestoreReport:
    """Execution or dry-run outcome of restoring a verified Storage backup."""

    backup_dir: Path
    dry_run: bool
    created_buckets: list[str] = field(default_factory=list)
    uploaded: list[str] = field(default_factory=list)
    verified: list[str] = field(default_factory=list)
    would_upload: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    mismatched: list[dict[str, Any]] = field(default_factory=list)
    failed: list[dict[str, str]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.missing and not self.mismatched and not self.failed and not self.conflicts


def extract_project_ref(supabase_url: str) -> str:
    """Extract and validate a Supabase project reference from SUPABASE_URL."""
    match = PROJECT_REF_RE.match((supabase_url or "").strip())
    if not match:
        raise StorageBackupError("SUPABASE_URL must be an https://<20-char-ref>.supabase.co URL")
    return match.group(1).lower()


def ensure_outside_repo(destination: Path, repo_root: Path) -> Path:
    """Resolve destination (including symlink parents) and reject paths inside the repository."""
    if destination.expanduser().is_symlink():
        raise UnsafePathError("Backup destination must not be a symlink")
    resolved_dest = destination.expanduser().resolve()
    resolved_repo = repo_root.resolve()
    try:
        resolved_dest.relative_to(resolved_repo)
    except ValueError:
        return resolved_dest
    raise UnsafePathError("Backup destination must be outside the application repository")


def _reject_symlink_ancestors(target: Path, boundary: Path) -> None:
    """Reject symlinks at target or any component below boundary."""
    current = target
    while True:
        if _fs_path(current).is_symlink():
            raise UnsafePathError(f"Symlink path rejected inside backup: {current}")
        if current == boundary or current.parent == current:
            break
        current = current.parent


def sanitize_relative_path(raw_path: str, *, allow_nested: bool) -> str:
    """Validate bucket IDs or object paths so traversal outside backup root is impossible."""
    if not raw_path or "\x00" in raw_path or "\\" in raw_path:
        raise UnsafePathError(f"Invalid storage path: {raw_path!r}")
    if raw_path.startswith("/") or ":" in raw_path.split("/")[0]:
        raise UnsafePathError(f"Absolute or drive-prefixed path rejected: {raw_path!r}")
    normalized = posixpath.normpath(raw_path)
    if normalized in {".", ".."} or normalized.startswith("../") or normalized != raw_path.rstrip("/"):
        raise UnsafePathError(f"Unnormalized or traversal path rejected: {raw_path!r}")
    parts = normalized.split("/")
    if not allow_nested and len(parts) != 1:
        raise UnsafePathError(f"Bucket identifier must be single-segment: {raw_path!r}")
    for part in parts:
        if part in {"", ".", ".."} or not SAFE_SEGMENT_RE.match(part):
            raise UnsafePathError(f"Unsupported path segment {part!r} in {raw_path!r}")
    return normalized


def sha256_bytes(data: bytes) -> str:
    """Return lowercase hexadecimal SHA-256 digest of bytes."""
    return hashlib.sha256(data).hexdigest()


def _bucket_attr(bucket: Any, name: str, default: Any = None) -> Any:
    if isinstance(bucket, dict):
        return bucket.get(name, default)
    return getattr(bucket, name, default)


def _fs_path(path: Path) -> Path:
    """Apply Windows extended-length prefix when needed so deep UUID object paths never hit MAX_PATH."""
    resolved = path.resolve()
    if os.name == "nt":
        text = str(resolved)
        if not text.startswith("\\\\?\\"):
            if text.startswith("\\\\"):
                return Path("\\\\?\\UNC\\" + text.lstrip("\\"))
            return Path("\\\\?\\" + text)
    return resolved


def _restrict_permissions(path: Path, *, is_dir: bool) -> None:
    """Apply restrictive POSIX permissions where supported (Windows ACLs are enforced by CLI/host)."""
    try:
        os.chmod(_fs_path(path), 0o700 if is_dir else 0o600)
    except OSError:
        pass


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    tmp_path = path.with_name(f"{path.name}{PART_SUFFIX}{uuid4().hex[:8]}")
    fs_tmp = _fs_path(tmp_path)
    fs_tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    _restrict_permissions(tmp_path, is_dir=False)
    os.replace(fs_tmp, _fs_path(path))
    _restrict_permissions(path, is_dir=False)


def _atomic_write_bytes(target_path: Path, data: bytes) -> None:
    _fs_path(target_path.parent).mkdir(parents=True, exist_ok=True)
    _restrict_permissions(target_path.parent, is_dir=True)
    tmp_path = target_path.with_name(f"{target_path.name}{PART_SUFFIX}{uuid4().hex[:8]}")
    fs_tmp = _fs_path(tmp_path)
    try:
        with fs_tmp.open("wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        _restrict_permissions(tmp_path, is_dir=False)
        os.replace(fs_tmp, _fs_path(target_path))
        _restrict_permissions(target_path, is_dir=False)
    finally:
        if fs_tmp.exists():
            fs_tmp.unlink()


def iter_bucket_objects(
    bucket_client: BucketClientProtocol,
    *,
    bucket_id: str,
    page_size: int = 100,
) -> list[dict[str, Any]]:
    """Recursively enumerate every object in a bucket using offset pagination."""
    if page_size < 1 or page_size > 1000:
        raise ValueError("page_size must be between 1 and 1000")

    results: list[dict[str, Any]] = []
    seen_paths: set[str] = set()
    queue: list[str] = [""]
    seen_prefixes: set[str] = set()

    while queue:
        prefix = queue.pop(0)
        if prefix in seen_prefixes:
            continue
        seen_prefixes.add(prefix)

        offset = 0
        while True:
            options = {
                "limit": page_size,
                "offset": offset,
                "sortBy": {"column": "name", "order": "asc"},
            }
            page = bucket_client.list(prefix or None, options) or []
            if not page:
                break

            for entry in page:
                name = str(entry.get("name") or "")
                if not name:
                    continue
                full_path = sanitize_relative_path(f"{prefix}/{name}" if prefix else name, allow_nested=True)
                metadata = entry.get("metadata")
                is_folder = entry.get("id") is None and not metadata
                if is_folder:
                    queue.append(full_path)
                    continue
                if full_path in seen_paths:
                    raise DuplicateObjectPathError(
                        f"Duplicate object path {bucket_id}/{full_path} returned during enumeration"
                    )
                seen_paths.add(full_path)
                results.append(
                    {
                        "bucket_id": bucket_id,
                        "object_path": full_path,
                        "metadata": metadata if isinstance(metadata, dict) else {},
                        "created_at": entry.get("created_at"),
                        "updated_at": entry.get("updated_at"),
                    }
                )

            if len(page) < page_size:
                break
            offset += len(page)

    return sorted(results, key=lambda item: item["object_path"])


def _download_with_retry(
    bucket_client: BucketClientProtocol,
    *,
    bucket_id: str,
    object_path: str,
    expected_size: int | None,
    max_retries: int,
    sleep_fn: Callable[[float], None],
) -> bytes:
    last_error: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            data = bucket_client.download(object_path)
            if not isinstance(data, (bytes, bytearray)):
                raise StorageBackupError(f"Download for {bucket_id}/{object_path} did not return bytes")
            raw = bytes(data)
            if expected_size is not None and len(raw) != expected_size:
                raise StorageBackupError(
                    f"Interrupted download for {bucket_id}/{object_path}: "
                    f"expected {expected_size} bytes, got {len(raw)}"
                )
            return raw
        except Exception as exc:
            last_error = exc
            if attempt < max_retries:
                sleep_fn(0.25 * (attempt + 1))
    raise StorageBackupError(f"Failed downloading {bucket_id}/{object_path}: {last_error}") from last_error


def _resolve_mime_type(object_path: str, metadata: dict[str, Any]) -> str:
    raw = str(metadata.get("mimetype") or metadata.get("contentType") or "").strip()
    if raw:
        return raw
    suffix = Path(object_path).suffix.lower()
    return EXTENSION_MIME_FALLBACKS.get(suffix, "application/octet-stream")


def backup_storage(
    storage_client: StorageClientProtocol,
    *,
    project_ref: str,
    backup_root: Path,
    repo_root: Path,
    bucket_filter: set[str] | None = None,
    page_size: int = 100,
    max_retries: int = 2,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> BackupRunResult:
    """Back up all configured Storage buckets and object binaries atomically outside the repo."""
    safe_root = ensure_outside_repo(backup_root, repo_root)
    fs_root = _fs_path(safe_root)
    fs_root.mkdir(parents=True, exist_ok=True)
    _restrict_permissions(safe_root, is_dir=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = safe_root / f"storage-{project_ref}-{stamp}-{uuid4().hex[:8]}"
    _fs_path(run_dir).mkdir(parents=True, exist_ok=False)
    _restrict_permissions(run_dir, is_dir=True)
    objects_root = run_dir / "objects"
    _fs_path(objects_root).mkdir(parents=True, exist_ok=True)
    _restrict_permissions(objects_root, is_dir=True)
    manifest_path = run_dir / MANIFEST_FILENAME

    buckets_raw = sorted(storage_client.list_buckets() or [], key=lambda b: str(_bucket_attr(b, "id", "")))
    manifest_buckets: list[dict[str, Any]] = []
    manifest_objects: list[dict[str, Any]] = []
    total_bytes = 0

    initial_manifest = {
        "manifest_version": MANIFEST_VERSION,
        "status": "in_progress",
        "project_ref": project_ref,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "buckets": [],
        "objects": [],
        "summary": {"bucket_count": 0, "object_count": 0, "total_bytes": 0},
    }
    _atomic_write_json(manifest_path, initial_manifest)

    try:
        for bucket in buckets_raw:
            raw_bucket_id = str(_bucket_attr(bucket, "id") or _bucket_attr(bucket, "name") or "")
            bucket_id = sanitize_relative_path(raw_bucket_id, allow_nested=False)
            if bucket_filter is not None and bucket_id not in bucket_filter:
                continue

            bucket_client = storage_client.from_(bucket_id)
            enumerated = iter_bucket_objects(bucket_client, bucket_id=bucket_id, page_size=page_size)
            bucket_bytes = 0

            for item in enumerated:
                object_path = item["object_path"]
                metadata = item["metadata"]
                expected_size_raw = metadata.get("size")
                expected_size = int(expected_size_raw) if isinstance(expected_size_raw, int) else None

                raw_bytes = _download_with_retry(
                    bucket_client,
                    bucket_id=bucket_id,
                    object_path=object_path,
                    expected_size=expected_size,
                    max_retries=max_retries,
                    sleep_fn=sleep_fn,
                )
                digest = sha256_bytes(raw_bytes)
                rel_local = posixpath.join("objects", bucket_id, object_path)
                target_file = run_dir / Path(*rel_local.split("/"))
                _atomic_write_bytes(target_file, raw_bytes)

                size_bytes = len(raw_bytes)
                bucket_bytes += size_bytes
                total_bytes += size_bytes

                manifest_objects.append(
                    {
                        "bucket_id": bucket_id,
                        "object_path": object_path,
                        "relative_local_path": rel_local,
                        "size_bytes": size_bytes,
                        "sha256": digest,
                        "mime_type": _resolve_mime_type(object_path, metadata),
                        "created_at": item.get("created_at"),
                        "updated_at": item.get("updated_at"),
                    }
                )

            manifest_buckets.append(
                {
                    "id": bucket_id,
                    "name": str(_bucket_attr(bucket, "name") or bucket_id),
                    "public": bool(_bucket_attr(bucket, "public", False)),
                    "file_size_limit": _bucket_attr(bucket, "file_size_limit"),
                    "allowed_mime_types": list(_bucket_attr(bucket, "allowed_mime_types") or []),
                    "object_count": len(enumerated),
                    "total_bytes": bucket_bytes,
                }
            )

        completed_manifest = {
            "manifest_version": MANIFEST_VERSION,
            "status": "complete",
            "project_ref": project_ref,
            "created_at_utc": initial_manifest["created_at_utc"],
            "completed_at_utc": datetime.now(timezone.utc).isoformat(),
            "buckets": manifest_buckets,
            "objects": manifest_objects,
            "summary": {
                "bucket_count": len(manifest_buckets),
                "object_count": len(manifest_objects),
                "total_bytes": total_bytes,
            },
        }
        _atomic_write_json(manifest_path, completed_manifest)
    except Exception:
        failed_manifest = dict(initial_manifest)
        failed_manifest["status"] = "failed"
        failed_manifest["buckets"] = manifest_buckets
        failed_manifest["objects"] = manifest_objects
        failed_manifest["summary"] = {
            "bucket_count": len(manifest_buckets),
            "object_count": len(manifest_objects),
            "total_bytes": total_bytes,
        }
        _atomic_write_json(manifest_path, failed_manifest)
        raise

    return BackupRunResult(
        project_ref=project_ref,
        backup_dir=run_dir,
        manifest_path=manifest_path,
        status="complete",
        bucket_count=len(manifest_buckets),
        object_count=len(manifest_objects),
        total_bytes=total_bytes,
    )


def _load_manifest(backup_dir: Path) -> dict[str, Any]:
    manifest_path = backup_dir / MANIFEST_FILENAME
    fs_manifest = _fs_path(manifest_path)
    if not fs_manifest.exists():
        raise IncompleteBackupError(f"Missing {MANIFEST_FILENAME} in {backup_dir}")
    try:
        manifest = json.loads(fs_manifest.read_text(encoding="utf-8"))
    except Exception as exc:
        raise IncompleteBackupError(f"Malformed {MANIFEST_FILENAME} in {backup_dir}") from exc
    if not isinstance(manifest, dict) or manifest.get("manifest_version") != MANIFEST_VERSION:
        raise IncompleteBackupError("Unsupported or invalid manifest version")
    return manifest


def verify_backup(backup_dir: Path) -> tuple[dict[str, Any], VerificationReport]:
    """Validate manifest completion, path safety, summary consistency, files, sizes, and SHA-256."""
    if backup_dir.is_symlink():
        raise UnsafePathError(f"Symlink backup directory rejected: {backup_dir}")
    resolved_dir = backup_dir.resolve()
    manifest = _load_manifest(resolved_dir)
    status = str(manifest.get("status") or "unknown")
    report = VerificationReport(backup_dir=resolved_dir, manifest_status=status)

    fs_dir = _fs_path(resolved_dir)
    for item in fs_dir.rglob("*"):
        if item.is_symlink():
            raise UnsafePathError(f"Symlink entry rejected inside backup: {item.name}")
        if item.is_file() and PART_SUFFIX in item.name:
            report.part_files.append(str(item.relative_to(fs_dir)).replace("\\", "/"))
    report.part_files.sort()

    expected_local_rels: set[str] = set()
    seen_keys: set[tuple[str, str]] = set()
    bucket_counts: dict[str, tuple[int, int]] = {}
    computed_total_bytes = 0
    objects_list = manifest.get("objects")
    buckets_list = manifest.get("buckets")
    if not isinstance(objects_list, list) or not isinstance(buckets_list, list):
        raise IncompleteBackupError("Manifest buckets or objects field is malformed")

    for entry in objects_list:
        bucket_id = sanitize_relative_path(str(entry["bucket_id"]), allow_nested=False)
        object_path = sanitize_relative_path(str(entry["object_path"]), allow_nested=True)
        rel_local = str(entry["relative_local_path"])
        key = (bucket_id, object_path)
        if key in seen_keys:
            report.duplicate_paths.append(f"{bucket_id}/{object_path}")
            continue
        seen_keys.add(key)

        expected_rel = posixpath.join("objects", bucket_id, object_path)
        if rel_local != expected_rel:
            raise UnsafePathError(f"Manifest path mismatch: {rel_local!r} != {expected_rel!r}")
        expected_local_rels.add(expected_rel)

        raw_target = resolved_dir / Path(*rel_local.split("/"))
        _reject_symlink_ancestors(raw_target, resolved_dir)
        local_file = raw_target.resolve()
        try:
            local_file.relative_to(resolved_dir)
        except ValueError as exc:
            raise UnsafePathError(f"Escaped local backup file path: {rel_local!r}") from exc

        fs_file = _fs_path(local_file)
        if not fs_file.is_file():
            report.missing_files.append(f"{bucket_id}/{object_path}")
            continue

        raw = fs_file.read_bytes()
        actual_size = len(raw)
        actual_sha = sha256_bytes(raw)
        expected_size = int(entry["size_bytes"])
        expected_sha = str(entry["sha256"]).lower()
        prev_cnt, prev_bytes = bucket_counts.get(bucket_id, (0, 0))
        bucket_counts[bucket_id] = (prev_cnt + 1, prev_bytes + expected_size)
        computed_total_bytes += expected_size

        if actual_size != expected_size or actual_sha != expected_sha:
            report.corrupted_files.append(
                {
                    "path": f"{bucket_id}/{object_path}",
                    "expected_size": expected_size,
                    "actual_size": actual_size,
                    "expected_sha256": expected_sha,
                    "actual_sha256": actual_sha,
                }
            )
            continue

        report.valid_objects.append(f"{bucket_id}/{object_path}")

    # Verify manifest summary & per-bucket totals match objects list (catches manifest tampering)
    summary = manifest.get("summary") or {}
    if summary.get("bucket_count") != len(buckets_list):
        report.summary_mismatches.append("bucket_count")
    if summary.get("object_count") != len(objects_list):
        report.summary_mismatches.append("object_count")
    if summary.get("total_bytes") != computed_total_bytes:
        report.summary_mismatches.append("total_bytes")
    for b_meta in buckets_list:
        b_id = str(b_meta.get("id") or "")
        c_cnt, c_bytes = bucket_counts.get(b_id, (0, 0))
        if b_meta.get("object_count") != c_cnt or b_meta.get("total_bytes") != c_bytes:
            report.summary_mismatches.append(f"bucket:{b_id}")

    # Detect stray unexpected files under objects/
    fs_objects_root = _fs_path(resolved_dir / "objects")
    if fs_objects_root.is_dir():
        for f in fs_objects_root.rglob("*"):
            if f.is_file() and PART_SUFFIX not in f.name:
                rel_posix = str(f.relative_to(fs_dir)).replace("\\", "/")
                if rel_posix not in expected_local_rels:
                    report.unexpected_files.append(rel_posix)
        report.unexpected_files.sort()

    return manifest, report


def _validate_bucket_compatibility(expected: dict[str, Any], actual: Any) -> None:
    if bool(_bucket_attr(actual, "public", False)) != bool(expected.get("public", False)):
        raise StorageBucketConflictError(f"Bucket {expected['id']} public flag does not match backup manifest")
    expected_limit = expected.get("file_size_limit")
    actual_limit = _bucket_attr(actual, "file_size_limit")
    if expected_limit != actual_limit and (expected_limit is not None or actual_limit is not None):
        raise StorageBucketConflictError(f"Bucket {expected['id']} file_size_limit does not match backup manifest")
    expected_mimes = sorted(expected.get("allowed_mime_types") or [])
    actual_mimes = sorted(_bucket_attr(actual, "allowed_mime_types") or [])
    if actual_mimes != expected_mimes:
        raise StorageBucketConflictError(f"Bucket {expected['id']} allowed_mime_types do not match backup manifest")


def _upload_and_verify_with_retry(
    bucket_client: BucketClientProtocol,
    *,
    object_path: str,
    raw: bytes,
    expected_size: int,
    expected_sha: str,
    file_options: dict[str, Any],
    overwrite: bool,
    max_retries: int,
    sleep_fn: Callable[[float], None],
) -> tuple[bool, dict[str, Any] | None, str | None]:
    """Upload bytes safely with idempotent transient retry and strict post-upload SHA-256 check."""
    last_err: str | None = None
    for attempt in range(max_retries + 1):
        try:
            # If an earlier attempt timed out after landing the object under overwrite=False, verify instead of failing
            if attempt > 0 and not overwrite and bucket_client.exists(object_path):
                remote_bytes = bucket_client.download(object_path)
            else:
                bucket_client.upload(object_path, raw, file_options)
                remote_bytes = bucket_client.download(object_path)
            actual_size = len(remote_bytes)
            actual_sha = sha256_bytes(remote_bytes)
            if actual_size != expected_size or actual_sha != expected_sha:
                return (
                    False,
                    {
                        "expected_size": expected_size,
                        "actual_size": actual_size,
                        "expected_sha256": expected_sha,
                        "actual_sha256": actual_sha,
                    },
                    None,
                )
            return True, None, None
        except Exception as exc:
            last_err = type(exc).__name__
            if attempt < max_retries:
                sleep_fn(0.25 * (attempt + 1))
    return False, None, last_err


def restore_storage_backup(
    storage_client: StorageClientProtocol,
    *,
    backup_dir: Path,
    dry_run: bool = True,
    authorize_write: bool = False,
    overwrite: bool = False,
    create_missing_buckets: bool = False,
    target_project_ref: str | None = None,
    allow_cross_project: bool = False,
    max_retries: int = 2,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> RestoreReport:
    """Validate and optionally restore backed-up Storage objects with strict overwrite & target safety."""
    manifest, verification = verify_backup(backup_dir)
    if verification.manifest_status != "complete":
        raise IncompleteBackupError(
            f"Refusing restore from non-complete backup (status={verification.manifest_status})"
        )
    if (
        verification.part_files
        or verification.duplicate_paths
        or verification.unexpected_files
        or verification.summary_mismatches
    ):
        raise BackupIntegrityError(
            "Refusing restore: temporary .part files, duplicate paths, unexpected files, or summary mismatches detected"
        )

    report = RestoreReport(
        backup_dir=verification.backup_dir,
        dry_run=dry_run,
        missing=list(verification.missing_files),
        mismatched=list(verification.corrupted_files),
    )
    if report.missing or report.mismatched:
        raise BackupIntegrityError(
            f"Refusing restore: {len(report.missing)} missing and {len(report.mismatched)} corrupted files"
        )

    manifest_ref = str(manifest.get("project_ref") or "").lower()
    if target_project_ref and manifest_ref and target_project_ref.lower() != manifest_ref and not allow_cross_project:
        raise StorageBackupError(
            f"Target project ref {target_project_ref!r} does not match backup project_ref {manifest_ref!r}"
        )

    if not dry_run and not authorize_write:
        raise PermissionError("Live Storage write requires both dry_run=False and authorize_write=True")

    existing_buckets = {
        str(_bucket_attr(b, "id") or _bucket_attr(b, "name")): b
        for b in (storage_client.list_buckets() or [])
    }

    for bucket_meta in manifest.get("buckets", []):
        bucket_id = sanitize_relative_path(str(bucket_meta["id"]), allow_nested=False)
        existing = existing_buckets.get(bucket_id)
        if existing is None:
            if not create_missing_buckets:
                raise StorageBucketConflictError(f"Destination bucket {bucket_id!r} does not exist")
            if not dry_run:
                storage_client.create_bucket(
                    bucket_id,
                    name=bucket_meta.get("name") or bucket_id,
                    options={
                        "public": bool(bucket_meta.get("public", False)),
                        "file_size_limit": bucket_meta.get("file_size_limit"),
                        "allowed_mime_types": bucket_meta.get("allowed_mime_types") or None,
                    },
                )
                report.created_buckets.append(bucket_id)
        else:
            _validate_bucket_compatibility(bucket_meta, existing)

    bucket_cache: dict[str, BucketClientProtocol] = {}
    for entry in manifest.get("objects", []):
        bucket_id = str(entry["bucket_id"])
        object_path = str(entry["object_path"])
        key = f"{bucket_id}/{object_path}"
        local_file = verification.backup_dir / Path(*str(entry["relative_local_path"]).split("/"))
        raw = _fs_path(local_file).read_bytes()

        bucket_client = bucket_cache.get(bucket_id)
        if bucket_client is None:
            bucket_client = storage_client.from_(bucket_id)
            bucket_cache[bucket_id] = bucket_client

        object_exists = False
        if bucket_id in existing_buckets or not dry_run:
            object_exists = bool(bucket_client.exists(object_path))

        if object_exists and not overwrite:
            report.conflicts.append(key)
            continue

        if dry_run:
            report.would_upload.append(key)
            continue

        file_options = {
            "content-type": str(entry.get("mime_type") or "application/octet-stream"),
            "upsert": "true" if overwrite else "false",
        }
        ok, mismatch_detail, err_name = _upload_and_verify_with_retry(
            bucket_client,
            object_path=object_path,
            raw=raw,
            expected_size=int(entry["size_bytes"]),
            expected_sha=str(entry["sha256"]),
            file_options=file_options,
            overwrite=overwrite,
            max_retries=max_retries,
            sleep_fn=sleep_fn,
        )
        if ok:
            report.uploaded.append(key)
            report.verified.append(key)
        elif mismatch_detail is not None:
            report.mismatched.append({"path": key, **mismatch_detail})
        else:
            report.failed.append({"path": key, "error": err_name or "UploadFailed"})

    return report
