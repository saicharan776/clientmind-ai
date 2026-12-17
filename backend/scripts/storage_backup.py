"""CLI wrapper for ClientMind AI Supabase Storage binary backup, verify, and restore.

Reads SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY strictly from environment
variables (never CLI arguments) and defaults backups outside the repository.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import subprocess
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from supabase import create_client

from app.services.storage_backup import (
    StorageBackupError,
    backup_storage,
    ensure_outside_repo,
    extract_project_ref,
    restore_storage_backup,
    verify_backup,
)


def _default_backup_root() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "ClientMindAI" / "backups" / "staging" / "storage"
    return Path.home() / ".local" / "share" / "ClientMindAI" / "backups" / "staging" / "storage"


def _build_storage_client() -> tuple[str, object]:
    url = os.environ.get("SUPABASE_URL", "").strip()
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if not url or not key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY environment variables are required")
    project_ref = extract_project_ref(url)
    client = create_client(url, key)
    return project_ref, client.storage


def _restrict_windows_acl(path: Path) -> None:
    """Restrict backup directory ACL to the current Windows user when running live CLI commands."""
    if os.name != "nt":
        return
    user = getpass.getuser()
    if not user:
        return
    subprocess.run(
        ["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:(OI)(CI)(F)"],
        check=False,
        capture_output=True,
        text=True,
    )


def _run_command(args: argparse.Namespace) -> int:
    if args.command == "verify":
        manifest, report = verify_backup(args.backup_dir)
        print(
            json.dumps(
                {
                    "ok": report.ok,
                    "project_ref": manifest.get("project_ref"),
                    "manifest_status": report.manifest_status,
                    "valid_count": len(report.valid_objects),
                    "missing_count": len(report.missing_files),
                    "corrupted_count": len(report.corrupted_files),
                    "part_files_count": len(report.part_files),
                    "unexpected_files_count": len(report.unexpected_files),
                    "summary_mismatches": report.summary_mismatches,
                },
                indent=2,
            )
        )
        return 0 if report.ok else 1

    if args.command == "backup":
        safe_root = ensure_outside_repo(args.backup_root, REPO_ROOT)
        project_ref, storage = _build_storage_client()
        result = backup_storage(
            storage,
            project_ref=project_ref,
            backup_root=safe_root,
            repo_root=REPO_ROOT,
            bucket_filter=set(args.buckets) if args.buckets else None,
            page_size=args.page_size,
        )
        _restrict_windows_acl(result.backup_dir)
        print(
            json.dumps(
                {
                    "status": result.status,
                    "project_ref": result.project_ref,
                    "backup_dir": str(result.backup_dir),
                    "bucket_count": result.bucket_count,
                    "object_count": result.object_count,
                    "total_bytes": result.total_bytes,
                },
                indent=2,
            )
        )
        return 0

    project_ref, storage = _build_storage_client()
    dry_run = not args.execute
    report = restore_storage_backup(
        storage,
        backup_dir=args.backup_dir,
        dry_run=dry_run,
        authorize_write=args.authorize_write,
        overwrite=args.overwrite,
        create_missing_buckets=args.create_missing_buckets,
        target_project_ref=project_ref,
        allow_cross_project=args.allow_cross_project,
    )
    print(
        json.dumps(
            {
                "ok": report.ok,
                "dry_run": report.dry_run,
                "would_upload": len(report.would_upload),
                "uploaded": len(report.uploaded),
                "verified": len(report.verified),
                "conflicts": report.conflicts,
                "mismatched_paths": [m["path"] for m in report.mismatched],
                "failed": report.failed,
            },
            indent=2,
        )
    )
    return 0 if report.ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ClientMind AI Storage binary backup and restore CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_backup = sub.add_parser("backup", help="Export all Storage buckets and objects outside the repo")
    p_backup.add_argument("--backup-root", type=Path, default=_default_backup_root())
    p_backup.add_argument("--bucket", action="append", dest="buckets", default=None)
    p_backup.add_argument("--page-size", type=int, default=100)

    p_verify = sub.add_parser("verify", help="Verify backup manifest, sizes, and SHA-256 digests")
    p_verify.add_argument("--backup-dir", type=Path, required=True)

    p_restore = sub.add_parser("restore", help="Verify and dry-run or restore Storage objects")
    p_restore.add_argument("--backup-dir", type=Path, required=True)
    p_restore.add_argument("--execute", action="store_true", help="Perform live uploads instead of dry-run")
    p_restore.add_argument(
        "--authorize-write",
        action="store_true",
        help="Explicit authorization flag required when --execute is used",
    )
    p_restore.add_argument("--overwrite", action="store_true", help="Allow overwriting existing remote objects")
    p_restore.add_argument("--create-missing-buckets", action="store_true")
    p_restore.add_argument(
        "--allow-cross-project",
        action="store_true",
        help="Allow restoring into a project ref that differs from manifest.json",
    )

    args = parser.parse_args(argv)
    try:
        return _run_command(args)
    except (StorageBackupError, PermissionError, RuntimeError, ValueError) as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error_type": type(exc).__name__,
                    "message": str(exc),
                },
                indent=2,
            ),
            file=sys.stderr,
        )
        return 1
    except Exception as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error_type": type(exc).__name__,
                    "message": "Storage operation failed; inspect sanitized status without credentials",
                },
                indent=2,
            ),
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
