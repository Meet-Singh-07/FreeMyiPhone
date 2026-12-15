"""Precision Day/Media vault organizer, SHA-256 streaming verifier, and safe cleanup gate."""

from __future__ import annotations

import contextlib
import errno
import hashlib
import os
import subprocess
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from locallens.db import VaultDB, vault_db_path
from locallens.ios_device import MediaSourceProvider
from locallens.media_utils import classify_media_category
from locallens.models import (
    CleanupResult,
    FolderDepth,
    MediaCategory,
    SourceMediaItem,
    TransferProgress,
)

HASH_CHUNK = 1024 * 1024  # 1 MiB


def compute_sha256(path: Path) -> str:
    """Compute the lowercase hex SHA-256 digest of ``path``."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(HASH_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def build_daily_media_path(
    archive_root: Path,
    item: SourceMediaItem,
    depth: FolderDepth = FolderDepth.YEAR_MONTH_DAY,
) -> Path:
    """Build destination path according to chosen ``FolderDepth``."""
    dt = item.captured_at
    year = f"{dt.year:04d}"
    year_month = f"{dt.year:04d}-{dt.month:02d}"
    year_month_day = f"{dt.year:04d}-{dt.month:02d}-{dt.day:02d}"
    if depth is FolderDepth.YEAR_MONTH:
        return archive_root / year / year_month / item.category.value / item.name
    if depth is FolderDepth.DAY_ONLY:
        return archive_root / year_month_day / item.category.value / item.name
    return archive_root / year / year_month / year_month_day / item.category.value / item.name


def _resolve_collision_free_path(base_dest: Path, incoming_sha256: str) -> tuple[Path, bool, bool]:
    """Return ``(final_path, is_exact_duplicate, was_renamed)`` without ever overwriting."""
    candidate = base_dest
    suffix = 0
    while candidate.exists():
        if candidate.is_file() and compute_sha256(candidate) == incoming_sha256:
            return candidate, True, False
        suffix += 1
        candidate = base_dest.with_name(f"{base_dest.stem}_{suffix}{base_dest.suffix}")
    return candidate, False, suffix > 0


def _publish_atomic_never_overwrite(tmp_path: Path, dest_path: Path) -> None:
    """Publish ``tmp_path`` to ``dest_path`` without overwriting existing files (POSIX & ExFAT)."""
    if dest_path.exists():
        raise FileExistsError(f"Destination already exists: {dest_path}")
    try:
        os.link(tmp_path, dest_path)
    except OSError as exc:
        if exc.errno == errno.EEXIST:
            raise FileExistsError(f"Destination already exists: {dest_path}") from exc
        # ExFAT / FAT32 Pen Drives do not support POSIX hard links -> guarded rename
        if dest_path.exists():
            raise FileExistsError(f"Destination already exists: {dest_path}") from exc
        tmp_path.rename(dest_path)
    else:
        tmp_path.unlink(missing_ok=True)


def run_verified_offload(
    *,
    provider: MediaSourceProvider,
    items: list[SourceMediaItem],
    archive_root: Path,
    filter_mode: str = "auto_fit",
    folder_depth: FolderDepth = FolderDepth.YEAR_MONTH_DAY,
    progress: TransferProgress | None = None,
    on_progress: Callable[[TransferProgress], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> TransferProgress:
    """Stream items directly to ``archive_root`` in precision daily folders and verify SHA-256.

    - Creates ``Photos/``, ``Videos/``, and ``LivePhotos/`` subfolders lazily (no empty folders).
    - Resumes seamlessly if interrupted (already-verified files on disk are skipped).
    - Never deletes or modifies source files during offload.
    """
    resolved_archive = archive_root.expanduser().resolve()
    resolved_archive.mkdir(parents=True, exist_ok=True)

    session_id = uuid4().hex[:12]
    state = progress if progress is not None else TransferProgress(job_id=session_id)
    state.job_id = session_id
    state.running = True
    state.phase = "streaming"
    state.source_kind = provider.source_kind
    state.dest_archive_path = str(resolved_archive)
    state.total_files = len(items)
    state.total_bytes = sum(i.size_bytes for i in items)
    state.started_at = datetime.now(tz=UTC).isoformat()

    staging_dir = resolved_archive / ".locallens" / "staging"
    staging_dir.mkdir(parents=True, exist_ok=True)
    run_t0 = time.perf_counter()
    newly_streamed_bytes = 0

    # Keep MacBook awake automatically during long USB transfers via macOS caffeinate
    caffeinate_proc: subprocess.Popen[bytes] | None = None
    if Path("/usr/bin/caffeinate").exists():
        with contextlib.suppress(OSError):
            caffeinate_proc = subprocess.Popen(
                ["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

    try:
        with VaultDB(resolved_archive) as vault:
            vault.start_session(
                session_id=session_id,
                source_label=provider.label,
                filter_mode=filter_mode,
                total_files=len(items),
            )

            for item in items:
                if cancel_event is not None and cancel_event.is_set():
                    state.phase = "stopped"
                    break
                state.current_file = item.name
                if on_progress is not None:
                    on_progress(state)

                # 1. Cable-bump resume / incremental sync check
                if vault.is_already_verified_on_disk(item.item_id, item.size_bytes):
                    state.skipped_already_verified += 1
                    state.verified_files += 1
                    state.verified_bytes += item.size_bytes
                    continue

                tmp_file = staging_dir / f".part.{uuid4().hex}_{item.name}"
                bytes_before_file = state.verified_bytes
                streamed_for_file = 0

                def _on_chunk(chunk_len: int, base_bytes: int = bytes_before_file) -> None:
                    nonlocal newly_streamed_bytes, streamed_for_file
                    streamed_for_file += chunk_len
                    newly_streamed_bytes += chunk_len
                    state.verified_bytes = base_bytes + streamed_for_file
                    elapsed = max(0.2, time.perf_counter() - run_t0)
                    mbps = (newly_streamed_bytes / (1024 * 1024)) / elapsed
                    state.speed_mbps = round(mbps, 1)
                    remaining_bytes = max(0, state.total_bytes - state.verified_bytes)
                    if mbps > 0.05:
                        state.eta_seconds = round((remaining_bytes / (1024 * 1024)) / mbps, 1)

                try:
                    # 2. Stream directly onto destination drive with single-pass SHA-256
                    stream_digest = provider.fetch_to_temp(item, tmp_file, on_chunk=_on_chunk)
                    if not tmp_file.exists():
                        raise OSError("Temporary downloaded file missing on destination drive")

                    actual_size = tmp_file.stat().st_size
                    if item.size_bytes > 0 and actual_size != item.size_bytes:
                        raise OSError(
                            f"Byte size mismatch for {item.name}: expected {item.size_bytes}, "
                            f"got {actual_size}"
                        )

                    # 3. Use single-pass SHA-256 (avoids 2x USB read-back on large 4K videos!)
                    digest = (
                        stream_digest if stream_digest is not None else compute_sha256(tmp_file)
                    )

                    # Check if identical content already lives in this vault
                    existing_rel = vault.find_existing_by_sha256(digest)
                    if existing_rel is not None:
                        tmp_file.unlink(missing_ok=True)
                        vault.record_verified_file(
                            item_id=item.item_id,
                            session_id=session_id,
                            source_name=item.name,
                            category=item.category,
                            captured_at=item.captured_at.isoformat(),
                            size_bytes=actual_size,
                            sha256=digest,
                            rel_dest_path=existing_rel,
                        )
                        state.skipped_already_verified += 1
                        state.verified_files += 1
                        state.verified_bytes = bytes_before_file + actual_size
                        continue

                    # 4. Build daily category path lazily (zero empty directories)
                    base_dest = build_daily_media_path(resolved_archive, item, depth=folder_depth)
                    final_dest, is_dup, was_renamed = _resolve_collision_free_path(
                        base_dest, digest
                    )
                    if not is_dup:
                        final_dest.parent.mkdir(parents=True, exist_ok=True)
                        _publish_atomic_never_overwrite(tmp_file, final_dest)
                        if not final_dest.exists() or final_dest.stat().st_size != actual_size:
                            raise OSError(f"Post-publish verification failed for {final_dest}")
                    else:
                        tmp_file.unlink(missing_ok=True)

                    if was_renamed:
                        state.renamed_collisions += 1

                    rel_dest = str(final_dest.relative_to(resolved_archive))
                    vault.record_verified_file(
                        item_id=item.item_id,
                        session_id=session_id,
                        source_name=item.name,
                        category=item.category,
                        captured_at=item.captured_at.isoformat(),
                        size_bytes=actual_size,
                        sha256=digest,
                        rel_dest_path=rel_dest,
                    )
                    state.verified_files += 1
                    state.verified_bytes = bytes_before_file + actual_size
                    state.recent_files = [*state.recent_files[-9:], rel_dest]
                except Exception as exc:
                    state.verified_bytes = bytes_before_file
                    state.failed_files += 1
                    state.errors.append(f"{item.name}: {exc}")
                finally:
                    tmp_file.unlink(missing_ok=True)

            if cancel_event is not None and cancel_event.is_set():
                terminal = "stopped"
            else:
                terminal = "completed_with_errors" if state.failed_files else "completed"
            vault.finish_session(session_id, state.verified_files, terminal)
    finally:
        if caffeinate_proc is not None:
            with contextlib.suppress(OSError):
                caffeinate_proc.terminate()

    state.running = False
    state.phase = terminal
    state.current_file = ""
    state.finished_at = datetime.now(tz=UTC).isoformat()
    if on_progress is not None:
        on_progress(state)
    return state


def cleanup_verified_on_source(
    *,
    provider: MediaSourceProvider,
    archive_root: Path,
    verify_hashes_before_delete: bool = True,
) -> CleanupResult:
    """Move ONLY 100% drive-verified items into iPhone Recently Deleted.

    Re-checks right before deletion that the destination drive is mounted, every backup
    file exists on disk, and (by default) its SHA-256 still matches ``vault.db``.
    """
    resolved_archive = archive_root.expanduser().resolve()
    if not vault_db_path(resolved_archive).exists():
        return CleanupResult(
            eligible_verified_count=0,
            eligible_bytes=0,
            moved_to_recently_deleted=0,
            failed_count=0,
            message="No verified vault.db found on destination drive — refusing to delete.",
        )

    with VaultDB(resolved_archive) as vault:
        candidates = vault.get_verified_cleanup_candidates()
        verified_ids: list[str] = []
        eligible_bytes = 0

        for row in candidates:
            dest_file = resolved_archive / str(row["rel_dest_path"])
            if not dest_file.exists():
                continue
            if verify_hashes_before_delete and compute_sha256(dest_file) != str(row["sha256"]):
                continue
            verified_ids.append(str(row["item_id"]))
            eligible_bytes += int(row["size_bytes"])

        if not verified_ids:
            return CleanupResult(
                eligible_verified_count=0,
                eligible_bytes=0,
                moved_to_recently_deleted=0,
                failed_count=0,
                message="No uncleaned verified items eligible on the mounted drive.",
            )

        moved, failed = provider.move_to_recently_deleted(verified_ids)
        if moved > 0 and failed == 0:
            vault.mark_cleaned_from_source(verified_ids)
        elif moved > 0:
            # Conservatively mark only confirmed prefix if partial
            vault.mark_cleaned_from_source(verified_ids[:moved])

    msg = (
        f"Moved {moved} verified file(s) to Recently Deleted. "
        "Check Photos -> Recently Deleted on your iPhone, then tap Delete All to reclaim space."
        if moved > 0
        else "USB delete could not remove items (check iPhone unlock / iCloud Photos settings)."
    )
    return CleanupResult(
        eligible_verified_count=len(verified_ids),
        eligible_bytes=eligible_bytes,
        moved_to_recently_deleted=moved,
        failed_count=failed,
        message=msg,
    )


def verify_vault_integrity(archive_root: Path) -> dict[str, object]:
    """Re-hash every file recorded in ``vault.db`` to confirm 100% bit-rot-free storage."""
    resolved = archive_root.expanduser().resolve()
    if not vault_db_path(resolved).exists():
        return {
            "healthy": True,
            "total_checked": 0,
            "verified_ok": 0,
            "missing": [],
            "mismatched": [],
        }

    with VaultDB(resolved) as vault:
        records = vault.list_all_verified_records()

    missing: list[str] = []
    mismatched: list[str] = []
    ok = 0

    for rec in records:
        rel = str(rec["rel_dest_path"])
        fp = resolved / rel
        if not fp.exists():
            missing.append(rel)
            continue
        if compute_sha256(fp) != str(rec["sha256"]):
            mismatched.append(rel)
        else:
            ok += 1

    return {
        "healthy": not missing and not mismatched,
        "total_checked": len(records),
        "verified_ok": ok,
        "missing": missing,
        "mismatched": mismatched,
    }


def resort_existing_archive(archive_root: Path) -> dict[str, int]:
    """Re-sort already-verified files in place into the 5 buckets (Photos/Screenshots/Downloads).

    Moves files directly on the destination drive and updates ``vault.db`` without re-downloading.
    """
    resolved = archive_root.expanduser().resolve()
    if not vault_db_path(resolved).exists():
        return {"checked": 0, "moved": 0}

    moved = 0
    with VaultDB(resolved) as vault:
        records = vault.list_all_verified_records()
        photo_stems = {
            Path(str(r["source_name"])).stem.upper()
            for r in records
            if str(r["category"]) in {MediaCategory.PHOTOS.value, MediaCategory.SCREENSHOTS.value}
        }

        for rec in records:
            old_rel = str(rec["rel_dest_path"])
            old_path = resolved / old_rel
            if not old_path.exists():
                continue

            new_cat = classify_media_category(
                str(rec["source_name"]),
                int(rec["size_bytes"]),
                None,
                photo_stems,
            )
            if new_cat is None or new_cat.value == str(rec["category"]):
                continue

            # Replace category parent folder (e.g. Photos/IMG.PNG -> Screenshots/IMG.PNG)
            new_path = old_path.parent.parent / new_cat.value / old_path.name
            if new_path == old_path:
                continue

            new_path.parent.mkdir(parents=True, exist_ok=True)
            final_dest = new_path
            idx = 1
            while final_dest.exists():
                final_dest = new_path.with_name(f"{new_path.stem}_{idx}{new_path.suffix}")
                idx += 1

            old_path.rename(final_dest)
            # Clean up old category dir if now empty
            if old_path.parent.exists() and not any(old_path.parent.iterdir()):
                old_path.parent.rmdir()

            vault.update_verified_rel_path(
                str(rec["item_id"]),
                new_cat,
                str(final_dest.relative_to(resolved)),
            )
            moved += 1

    return {"checked": len(records), "moved": moved}
