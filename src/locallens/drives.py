"""USB Pen Drive / external volume auto-detector, FAT32 checker, and speed benchmark."""

from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
import time
from pathlib import Path
from uuid import uuid4

from locallens.models import DestinationKind, DriveInfo

ARCHIVE_FOLDER_NAME = "LocalLens_Archive"
SYSTEM_VOLUMES_IGNORE: frozenset[str] = frozenset(
    {
        "Macintosh HD",
        "Macintosh HD - Data",
        "Preboot",
        "Recovery",
        "Update",
        "VM",
        "com.apple.TimeMachine.localsnapshots",
    }
)


def get_macbook_disk_usage(path: Path | None = None) -> tuple[int, int]:
    """Return ``(total_bytes, free_bytes)`` for the MacBook's internal drive."""
    target = path if path is not None and path.exists() else Path.home()
    usage = shutil.disk_usage(target)
    return usage.total, usage.free


def _detect_filesystem_type(mount_path: Path) -> str:
    """Query macOS ``diskutil info -plist`` for the filesystem type of a mounted volume."""
    try:
        proc = subprocess.run(
            ["/usr/sbin/diskutil", "info", "-plist", str(mount_path)],
            capture_output=True,
            check=False,
            timeout=3.0,
        )
        if proc.returncode == 0 and proc.stdout:
            info = plistlib.loads(proc.stdout)
            fs = (
                info.get("FilesystemName")
                or info.get("FilesystemType")
                or info.get("TypeBundle")
                or "Unknown"
            )
            return str(fs)
    except (OSError, subprocess.TimeoutExpired, plistlib.InvalidFileException):
        pass
    return "APFS/Local"


def _is_fat32(fs_name: str) -> bool:
    """Return True if filesystem is FAT16/FAT32/MS-DOS (4 GB single-file limit)."""
    lowered = fs_name.lower()
    if "exfat" in lowered:
        return False
    return any(token in lowered for token in ("fat32", "ms-dos", "vfat", "fat16", "msdos"))


def build_macbook_destination(custom_dir: Path | None = None) -> DriveInfo:
    """Return a DriveInfo target representing a MacBook archive directory."""
    base = (
        custom_dir.expanduser().resolve()
        if custom_dir is not None
        else (Path.home() / "Pictures" / ARCHIVE_FOLDER_NAME)
    )
    probe = base if base.exists() else Path.home()
    usage = shutil.disk_usage(probe)
    archive_path = base if base.name == ARCHIVE_FOLDER_NAME else (base / ARCHIVE_FOLDER_NAME)
    return DriveInfo(
        name="MacBook Folder",
        mount_path=probe,
        archive_path=archive_path,
        kind=DestinationKind.MACBOOK,
        filesystem="APFS",
        total_bytes=usage.total,
        free_bytes=usage.free,
        used_bytes=usage.total - usage.free,
        fat32_warning=False,
    )


def list_external_drives(volumes_root: Path = Path("/Volumes")) -> list[DriveInfo]:
    """Auto-detect mounted USB Pen Drives and external drives under ``/Volumes``."""
    drives: list[DriveInfo] = []
    if not volumes_root.exists() or not volumes_root.is_dir():
        return drives

    root_dev = Path("/").stat().st_dev

    for entry in sorted(volumes_root.iterdir()):
        if entry.name.startswith(".") or entry.name in SYSTEM_VOLUMES_IGNORE:
            continue
        if entry.is_symlink() or not entry.is_dir():
            continue
        try:
            st = entry.stat()
            # Skip symlink/firmlink to internal root volume on real /Volumes
            if volumes_root == Path("/Volumes") and st.st_dev == root_dev:
                continue
            if not os.access(entry, os.W_OK):
                continue
            usage = shutil.disk_usage(entry)
        except OSError:
            continue

        fs_name = _detect_filesystem_type(entry) if volumes_root == Path("/Volumes") else "ExFAT"
        drives.append(
            DriveInfo(
                name=entry.name,
                mount_path=entry,
                archive_path=entry / ARCHIVE_FOLDER_NAME,
                kind=DestinationKind.PENDRIVE,
                filesystem=fs_name,
                total_bytes=usage.total,
                free_bytes=usage.free,
                used_bytes=usage.total - usage.free,
                fat32_warning=_is_fat32(fs_name),
            )
        )

    return drives


def benchmark_drive_speed(target_dir: Path, payload_mb: int = 8) -> float:
    """Run a non-destructive write+fsync benchmark and return throughput in MB/s."""
    target_dir.mkdir(parents=True, exist_ok=True)
    probe_file = target_dir / f".locallens_speedtest_{uuid4().hex}.tmp"
    block = os.urandom(1024 * 1024)  # 1 MiB random incompressible buffer
    total_bytes = payload_mb * len(block)

    start = time.perf_counter()
    try:
        with probe_file.open("wb") as handle:
            for _ in range(payload_mb):
                handle.write(block)
            handle.flush()
            os.fsync(handle.fileno())
        elapsed = max(0.001, time.perf_counter() - start)
        return round((total_bytes / (1024 * 1024)) / elapsed, 1)
    finally:
        probe_file.unlink(missing_ok=True)
