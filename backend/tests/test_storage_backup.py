"""Offline tests for Supabase Storage binary backup, verification, and recovery."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from app.services.storage_backup import (
    BackupIntegrityError,
    DuplicateObjectPathError,
    IncompleteBackupError,
    MANIFEST_FILENAME,
    StorageBackupError,
    StorageBucketConflictError,
    UnsafePathError,
    _fs_path,
    backup_storage,
    extract_project_ref,
    restore_storage_backup,
    sanitize_relative_path,
    sha256_bytes,
    verify_backup,
)


@dataclass
class FakeBucketMeta:
    id: str
    name: str
    public: bool = False
    file_size_limit: int | None = 5000000
    allowed_mime_types: list[str] | None = None


class FakeBucketClient:
    """In-memory mock of storage3 bucket actions supporting pagination, conflicts, and faults."""

    def __init__(self, initial_objects: dict[str, tuple[bytes, str]] | None = None) -> None:
        self.objects: dict[str, tuple[bytes, str]] = dict(initial_objects or {})
        self.upload_calls: list[tuple[str, dict[str, Any]]] = []
        self.download_failures: dict[str, int] = {}
        self.truncated_paths: set[str] = set()
        self.duplicate_in_list: str | None = None
        self.corrupt_after_upload: set[str] = set()

    def list(self, path: str | None = None, options: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        opts = options or {}
        limit = int(opts.get("limit", 100))
        offset = int(opts.get("offset", 0))
        prefix = (path or "").strip("/")
        prefix_slash = f"{prefix}/" if prefix else ""

        folders: set[str] = set()
        files: list[dict[str, Any]] = []
        for full_path in sorted(self.objects):
            if prefix and not full_path.startswith(prefix_slash):
                continue
            remainder = full_path[len(prefix_slash):]
            if "/" in remainder:
                folder_name = remainder.split("/", 1)[0]
                folders.add(folder_name)
            else:
                raw, mime = self.objects[full_path]
                entry = {
                    "id": f"obj-{full_path}",
                    "name": remainder,
                    "metadata": {"size": len(raw), "mimetype": mime},
                    "created_at": "2026-12-16T00:00:00Z",
                    "updated_at": "2026-12-16T00:00:00Z",
                }
                files.append(entry)
                if self.duplicate_in_list == full_path:
                    files.append(dict(entry))

        combined: list[dict[str, Any]] = [
            {"id": None, "name": f, "metadata": None} for f in sorted(folders)
        ] + sorted(files, key=lambda item: item["name"])
        return combined[offset : offset + limit]

    def download(self, path: str) -> bytes:
        remaining = self.download_failures.get(path, 0)
        if remaining > 0:
            self.download_failures[path] = remaining - 1
            raise RuntimeError("Transient network timeout")
        if path not in self.objects:
            raise FileNotFoundError(path)
        raw, _ = self.objects[path]
        if path in self.truncated_paths:
            return raw[:-1] if len(raw) > 1 else b""
        return raw

    def exists(self, path: str) -> bool:
        return path in self.objects

    def upload(self, path: str, file: bytes, file_options: dict[str, Any] | None = None) -> dict[str, str]:
        opts = dict(file_options or {})
        self.upload_calls.append((path, opts))
        upsert = str(opts.get("upsert", "false")).lower() == "true"
        if path in self.objects and not upsert:
            raise RuntimeError("Object already exists (upsert=false)")
        mime = str(opts.get("content-type") or "application/octet-stream")
        stored = b"CORRUPTED" if path in self.corrupt_after_upload else bytes(file)
        self.objects[path] = (stored, mime)
        return {"Key": path}


class FakeStorageClient:
    """In-memory mock of storage3 SyncStorageClient."""

    def __init__(self, buckets: list[FakeBucketMeta] | None = None) -> None:
        self._buckets: dict[str, FakeBucketMeta] = {b.id: b for b in (buckets or [])}
        self._clients: dict[str, FakeBucketClient] = {b.id: FakeBucketClient() for b in (buckets or [])}
        self.created_buckets: list[str] = []

    def list_buckets(self) -> list[FakeBucketMeta]:
        return list(self._buckets.values())

    def create_bucket(self, id: str, name: str | None = None, options: dict[str, Any] | None = None) -> dict[str, str]:
        opts = options or {}
        meta = FakeBucketMeta(
            id=id,
            name=name or id,
            public=bool(opts.get("public", False)),
            file_size_limit=opts.get("file_size_limit"),
            allowed_mime_types=opts.get("allowed_mime_types"),
        )
        self._buckets[id] = meta
        self._clients.setdefault(id, FakeBucketClient())
        self.created_buckets.append(id)
        return {"name": id}

    def from_(self, id: str) -> FakeBucketClient:
        if id not in self._clients:
            raise KeyError(f"Unknown bucket {id}")
        return self._clients[id]


def _make_sample_storage() -> tuple[FakeStorageClient, dict[str, bytes]]:
    mimes = [
        "application/pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "text/plain",
    ]
    client = FakeStorageClient(
        [FakeBucketMeta(id="client-documents", name="client-documents", public=False, file_size_limit=5000000, allowed_mime_types=mimes)]
    )
    samples = {
        "11111111-1111-1111-1111-111111111111/22222222-2222-2222-2222-222222222222/aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa.txt": (
            b"CLIENT-SECRET-TXT: budget 25000\n",
            "text/plain",
        ),
        "11111111-1111-1111-1111-111111111111/22222222-2222-2222-2222-222222222222/bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb.pdf": (
            b"%PDF-1.4 sample binary bytes 01",
            "application/pdf",
        ),
        "11111111-1111-1111-1111-111111111111/33333333-3333-3333-3333-333333333333/cccccccc-cccc-cccc-cccc-cccccccccccc.docx": (
            b"PK\x03\x04 synthetic docx payload",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ),
        "11111111-1111-1111-1111-111111111111/33333333-3333-3333-3333-333333333333/dddddddd-dddd-dddd-dddd-dddddddddddd.txt": (
            b"fourth file across pages",
            "text/plain",
        ),
        "11111111-1111-1111-1111-111111111111/33333333-3333-3333-3333-333333333333/eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee.txt": (
            b"fifth file across pages",
            "text/plain",
        ),
    }
    bucket = client.from_("client-documents")
    bucket.objects.update(samples)
    return client, {k: v[0] for k, v in samples.items()}


def test_backup_manifest_pagination_and_sha256_verification(tmp_path: Path) -> None:
    storage, expected = _make_sample_storage()
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    backup_root = tmp_path / "outside_backups"

    # page_size=1 forces multi-page pagination at every folder and file level
    result = backup_storage(
        storage,
        project_ref="pekzbvylferbhtnpaysu",
        backup_root=backup_root,
        repo_root=repo_root,
        page_size=1,
        sleep_fn=lambda _: None,
    )

    assert result.status == "complete"
    assert result.bucket_count == 1
    assert result.object_count == len(expected)
    assert result.total_bytes == sum(len(v) for v in expected.values())

    manifest, report = verify_backup(result.backup_dir)
    assert report.ok is True
    assert len(report.valid_objects) == len(expected)
    assert report.missing_files == []
    assert report.corrupted_files == []
    assert report.part_files == []

    # Never leak document contents or secrets into manifest.json
    manifest_text = result.manifest_path.read_text(encoding="utf-8")
    assert "CLIENT-SECRET-TXT" not in manifest_text
    assert manifest["project_ref"] == "pekzbvylferbhtnpaysu"
    for entry in manifest["objects"]:
        raw = expected[entry["object_path"]]
        assert entry["size_bytes"] == len(raw)
        assert entry["sha256"] == sha256_bytes(raw)


def test_backup_rejects_destination_inside_repo_and_traversal(tmp_path: Path) -> None:
    storage, _ = _make_sample_storage()
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    with pytest.raises(UnsafePathError):
        backup_storage(
            storage,
            project_ref="pekzbvylferbhtnpaysu",
            backup_root=repo_root / "backups",
            repo_root=repo_root,
        )

    with pytest.raises(UnsafePathError):
        sanitize_relative_path("../escape.txt", allow_nested=True)
    with pytest.raises(UnsafePathError):
        sanitize_relative_path("a\\b.txt", allow_nested=True)
    with pytest.raises(UnsafePathError):
        sanitize_relative_path("nested/bucket", allow_nested=False)
    assert extract_project_ref("https://pekzbvylferbhtnpaysu.supabase.co") == "pekzbvylferbhtnpaysu"


def test_backup_retries_transient_error_and_marks_interrupted_download_failed(tmp_path: Path) -> None:
    storage, expected = _make_sample_storage()
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    backup_root = tmp_path / "outside_backups"

    first_path = sorted(expected)[0]
    bucket = storage.from_("client-documents")
    bucket.download_failures[first_path] = 1  # succeeds on retry

    ok_res = backup_storage(
        storage,
        project_ref="pekzbvylferbhtnpaysu",
        backup_root=backup_root,
        repo_root=repo_root,
        max_retries=2,
        sleep_fn=lambda _: None,
    )
    assert ok_res.object_count == len(expected)

    # Now simulate truncated / interrupted download
    bucket.truncated_paths.add(first_path)
    with pytest.raises(StorageBackupError, match="Interrupted download"):
        backup_storage(
            storage,
            project_ref="pekzbvylferbhtnpaysu",
            backup_root=backup_root,
            repo_root=repo_root,
            max_retries=1,
            sleep_fn=lambda _: None,
        )

    manifests = [
        p for p in backup_root.glob("storage-pekzbvylferbhtnpaysu-*/manifest.json")
        if p.parent != ok_res.backup_dir
    ]
    assert len(manifests) == 1
    latest_failed = json.loads(manifests[0].read_text(encoding="utf-8"))
    assert latest_failed["status"] == "failed"

    _, failed_report = verify_backup(manifests[0].parent)
    assert failed_report.ok is False


def test_backup_detects_duplicate_paths(tmp_path: Path) -> None:
    storage, expected = _make_sample_storage()
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    dup_path = sorted(expected)[0]
    storage.from_("client-documents").duplicate_in_list = dup_path

    with pytest.raises(DuplicateObjectPathError):
        backup_storage(
            storage,
            project_ref="pekzbvylferbhtnpaysu",
            backup_root=tmp_path / "backups",
            repo_root=repo_root,
            sleep_fn=lambda _: None,
        )


def test_verify_and_restore_detect_missing_corrupted_and_partial_backups(tmp_path: Path) -> None:
    storage, _ = _make_sample_storage()
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    res = backup_storage(
        storage,
        project_ref="pekzbvylferbhtnpaysu",
        backup_root=tmp_path / "backups",
        repo_root=repo_root,
        sleep_fn=lambda _: None,
    )

    manifest = json.loads(res.manifest_path.read_text(encoding="utf-8"))
    first_rel = manifest["objects"][0]["relative_local_path"]
    second_rel = manifest["objects"][1]["relative_local_path"]

    # Missing file detection
    first_file = _fs_path(res.backup_dir / Path(*first_rel.split("/")))
    saved_bytes = first_file.read_bytes()
    first_file.unlink()
    _, rep_missing = verify_backup(res.backup_dir)
    assert rep_missing.ok is False
    assert len(rep_missing.missing_files) == 1
    with pytest.raises(BackupIntegrityError):
        restore_storage_backup(FakeStorageClient(), backup_dir=res.backup_dir, dry_run=True, create_missing_buckets=True)
    first_file.write_bytes(saved_bytes)

    # Corrupted file detection
    second_file = _fs_path(res.backup_dir / Path(*second_rel.split("/")))
    saved_second = second_file.read_bytes()
    second_file.write_bytes(b"tampered")
    _, rep_corrupt = verify_backup(res.backup_dir)
    assert rep_corrupt.ok is False
    assert len(rep_corrupt.corrupted_files) == 1
    with pytest.raises(BackupIntegrityError):
        restore_storage_backup(FakeStorageClient(), backup_dir=res.backup_dir, dry_run=True, create_missing_buckets=True)
    second_file.write_bytes(saved_second)

    # Stray .part file detection (partial backup artifact)
    part_file = _fs_path((res.backup_dir / Path(*second_rel.split("/"))).with_name(second_file.name + ".part.abc"))
    part_file.write_bytes(b"half")
    _, rep_part = verify_backup(res.backup_dir)
    assert rep_part.ok is False
    assert len(rep_part.part_files) == 1
    with pytest.raises(BackupIntegrityError):
        restore_storage_backup(FakeStorageClient(), backup_dir=res.backup_dir, dry_run=True, create_missing_buckets=True)
    part_file.unlink()

    # Non-complete manifest detection
    manifest["status"] = "in_progress"
    res.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(IncompleteBackupError):
        restore_storage_backup(FakeStorageClient(), backup_dir=res.backup_dir, dry_run=True, create_missing_buckets=True)


def test_restore_dry_run_overwrite_protection_and_post_upload_verification(tmp_path: Path) -> None:
    source_storage, expected = _make_sample_storage()
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    res = backup_storage(
        source_storage,
        project_ref="pekzbvylferbhtnpaysu",
        backup_root=tmp_path / "backups",
        repo_root=repo_root,
        sleep_fn=lambda _: None,
    )

    mimes = [
        "application/pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "text/plain",
    ]
    dest = FakeStorageClient(
        [FakeBucketMeta(id="client-documents", name="client-documents", public=False, file_size_limit=5000000, allowed_mime_types=mimes)]
    )
    conflict_path = sorted(expected)[0]
    dest.from_("client-documents").objects[conflict_path] = (b"EXISTING-DO-NOT-OVERWRITE", "text/plain")

    # Dry-run writes nothing, flags 1 conflict and remaining would_upload
    dry_report = restore_storage_backup(dest, backup_dir=res.backup_dir, dry_run=True)
    assert dry_report.dry_run is True
    assert dry_report.conflicts == [f"client-documents/{conflict_path}"]
    assert len(dry_report.would_upload) == len(expected) - 1
    assert dest.from_("client-documents").upload_calls == []
    assert dry_report.ok is False  # conflict flagged

    # Live execute without explicit authorize_write must fail closed
    with pytest.raises(PermissionError):
        restore_storage_backup(dest, backup_dir=res.backup_dir, dry_run=False, authorize_write=False)

    # Authorized execute with overwrite=False preserves existing file and verifies uploaded ones
    live_report = restore_storage_backup(dest, backup_dir=res.backup_dir, dry_run=False, authorize_write=True, overwrite=False)
    assert live_report.conflicts == [f"client-documents/{conflict_path}"]
    assert dest.from_("client-documents").objects[conflict_path][0] == b"EXISTING-DO-NOT-OVERWRITE"
    assert len(live_report.uploaded) == len(expected) - 1
    assert len(live_report.verified) == len(expected) - 1
    assert all(opts["upsert"] == "false" for _, opts in dest.from_("client-documents").upload_calls)

    # Explicit overwrite=True restores remaining file cleanly
    overwrite_report = restore_storage_backup(dest, backup_dir=res.backup_dir, dry_run=False, authorize_write=True, overwrite=True)
    assert overwrite_report.ok is True
    assert len(overwrite_report.verified) == len(expected)
    assert dest.from_("client-documents").objects[conflict_path][0] == expected[conflict_path]

    # Bucket configuration conflict fails closed
    bad_dest = FakeStorageClient([FakeBucketMeta(id="client-documents", name="client-documents", public=True)])
    with pytest.raises(StorageBucketConflictError):
        restore_storage_backup(bad_dest, backup_dir=res.backup_dir, dry_run=True)


def test_restore_detects_post_upload_remote_mismatch_and_cli_verify(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    source_storage, expected = _make_sample_storage()
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    res = backup_storage(
        source_storage,
        project_ref="pekzbvylferbhtnpaysu",
        backup_root=tmp_path / "backups",
        repo_root=repo_root,
        sleep_fn=lambda _: None,
    )

    mimes = [
        "application/pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "text/plain",
    ]
    dest = FakeStorageClient(
        [FakeBucketMeta(id="client-documents", name="client-documents", public=False, file_size_limit=5000000, allowed_mime_types=mimes)]
    )
    corrupt_path = sorted(expected)[0]
    dest.from_("client-documents").corrupt_after_upload.add(corrupt_path)

    report = restore_storage_backup(dest, backup_dir=res.backup_dir, dry_run=False, authorize_write=True)
    assert report.ok is False
    assert len(report.mismatched) == 1
    assert report.mismatched[0]["path"] == f"client-documents/{corrupt_path}"

    # Verify CLI offline verify subcommand outputs JSON without exposing secrets
    scripts_dir = Path(__file__).resolve().parents[1] / "scripts"
    sys.path.insert(0, str(scripts_dir))
    import storage_backup as cli_mod

    exit_code = cli_mod.main(["verify", "--backup-dir", str(res.backup_dir)])
    out = json.loads(capsys.readouterr().out)
    assert exit_code == 0
    assert out["ok"] is True
    assert out["valid_count"] == len(expected)
    assert "CLIENT-SECRET-TXT" not in json.dumps(out)


def test_empty_bucket_and_concurrent_deletion_fail_closed(tmp_path: Path) -> None:
    mimes = ["application/pdf", "text/plain"]
    empty_storage = FakeStorageClient(
        [FakeBucketMeta(id="client-documents", name="client-documents", public=False, file_size_limit=5000000, allowed_mime_types=mimes)]
    )
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    empty_res = backup_storage(
        empty_storage,
        project_ref="pekzbvylferbhtnpaysu",
        backup_root=tmp_path / "backups",
        repo_root=repo_root,
        sleep_fn=lambda _: None,
    )
    assert empty_res.object_count == 0
    assert empty_res.total_bytes == 0
    _, empty_verify = verify_backup(empty_res.backup_dir)
    assert empty_verify.ok is True
    empty_dry = restore_storage_backup(empty_storage, backup_dir=empty_res.backup_dir, dry_run=True)
    assert empty_dry.ok is True

    # Simulate concurrent deletion between list() and download()
    deleting_storage, expected = _make_sample_storage()
    target = sorted(expected)[0]
    bucket = deleting_storage.from_("client-documents")
    orig_download = bucket.download

    def delete_during_download(path: str) -> bytes:
        if path == target:
            bucket.objects.pop(path, None)
        return orig_download(path)

    bucket.download = delete_during_download  # type: ignore[method-assign]
    with pytest.raises(StorageBackupError, match="Failed downloading"):
        backup_storage(
            deleting_storage,
            project_ref="pekzbvylferbhtnpaysu",
            backup_root=tmp_path / "backups_concurrent",
            repo_root=repo_root,
            max_retries=0,
            sleep_fn=lambda _: None,
        )


def test_manifest_summary_tampering_unexpected_file_and_symlink_rejection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage, _ = _make_sample_storage()
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    res = backup_storage(
        storage,
        project_ref="pekzbvylferbhtnpaysu",
        backup_root=tmp_path / "backups",
        repo_root=repo_root,
        sleep_fn=lambda _: None,
    )

    # Summary mismatch (tampered summary object_count)
    manifest = json.loads(res.manifest_path.read_text(encoding="utf-8"))
    orig_summary = dict(manifest["summary"])
    manifest["summary"]["object_count"] = 999
    res.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    _, rep_summary = verify_backup(res.backup_dir)
    assert rep_summary.ok is False
    assert "object_count" in rep_summary.summary_mismatches
    with pytest.raises(BackupIntegrityError):
        restore_storage_backup(FakeStorageClient(), backup_dir=res.backup_dir, dry_run=True, create_missing_buckets=True)
    manifest["summary"] = orig_summary
    res.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    # Unexpected stray file inside objects/
    stray = _fs_path(res.backup_dir / "objects" / "client-documents" / "stray.txt")
    stray.write_bytes(b"stray")
    _, rep_stray = verify_backup(res.backup_dir)
    assert rep_stray.ok is False
    assert "objects/client-documents/stray.txt" in rep_stray.unexpected_files
    with pytest.raises(BackupIntegrityError):
        restore_storage_backup(FakeStorageClient(), backup_dir=res.backup_dir, dry_run=True, create_missing_buckets=True)
    stray.unlink()

    # Symlink rejection (real OS symlink if permitted; simulated is_symlink guard otherwise)
    outside = tmp_path / "outside_secret.txt"
    outside.write_bytes(b"secret")
    sym_path = res.backup_dir / "objects" / "client-documents" / "sym.txt"
    created_real_symlink = False
    try:
        sym_path.symlink_to(outside)
        created_real_symlink = True
    except OSError:
        real_is_symlink = Path.is_symlink
        monkeypatch.setattr(
            Path,
            "is_symlink",
            lambda self: True if self.name == "sym.txt" else real_is_symlink(self),
        )
        _fs_path(sym_path).write_bytes(b"sym-placeholder")
    try:
        with pytest.raises(UnsafePathError, match="Symlink"):
            verify_backup(res.backup_dir)
    finally:
        if created_real_symlink:
            sym_path.unlink(missing_ok=True)


def test_cross_project_protection_bucket_tightening_and_idempotent_upload_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source_storage, expected = _make_sample_storage()
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    res = backup_storage(
        source_storage,
        project_ref="pekzbvylferbhtnpaysu",
        backup_root=tmp_path / "backups",
        repo_root=repo_root,
        sleep_fn=lambda _: None,
    )

    mimes = [
        "application/pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "text/plain",
    ]
    dest = FakeStorageClient(
        [FakeBucketMeta(id="client-documents", name="client-documents", public=False, file_size_limit=5000000, allowed_mime_types=mimes)]
    )

    # Cross-project target_project_ref must fail closed by default
    with pytest.raises(StorageBackupError, match="does not match backup project_ref"):
        restore_storage_backup(
            dest,
            backup_dir=res.backup_dir,
            dry_run=True,
            target_project_ref="zzzzzzzzzzzzzzzzzzzz",
            allow_cross_project=False,
        )

    # Narrower bucket MIME types or file size limit must fail closed
    narrow_dest = FakeStorageClient(
        [FakeBucketMeta(id="client-documents", name="client-documents", public=False, file_size_limit=5000000, allowed_mime_types=["text/plain"])]
    )
    with pytest.raises(StorageBucketConflictError):
        restore_storage_backup(narrow_dest, backup_dir=res.backup_dir, dry_run=True)

    # Simulate timeout after object landed on attempt 1 under overwrite=False (idempotent verification on retry)
    bucket = dest.from_("client-documents")
    target_path = sorted(expected)[0]
    orig_upload = bucket.upload
    timed_out_once = {"done": False}

    def timeout_after_write(path: str, file: bytes, file_options: dict[str, Any] | None = None) -> dict[str, str]:
        result = orig_upload(path, file, file_options)
        if path == target_path and not timed_out_once["done"]:
            timed_out_once["done"] = True
            raise RuntimeError("Simulated response read timeout after upload landed")
        return result

    bucket.upload = timeout_after_write  # type: ignore[method-assign]
    retry_report = restore_storage_backup(
        dest,
        backup_dir=res.backup_dir,
        dry_run=False,
        authorize_write=True,
        overwrite=False,
        target_project_ref="pekzbvylferbhtnpaysu",
        max_retries=2,
        sleep_fn=lambda _: None,
    )
    assert retry_report.ok is True
    assert len(retry_report.verified) == len(expected)

    # Verify CLI restore refuses mismatched project ref cleanly without leaking env secrets
    scripts_dir = Path(__file__).resolve().parents[1] / "scripts"
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    import storage_backup as cli_mod

    monkeypatch.setattr(cli_mod, "_build_storage_client", lambda: ("otherproj12345678901", dest))
    rc = cli_mod.main(["restore", "--backup-dir", str(res.backup_dir)])
    err_text = capsys.readouterr().err
    assert rc == 1
    assert "otherproj12345678901" in err_text
    assert "SERVICE_ROLE" not in err_text
