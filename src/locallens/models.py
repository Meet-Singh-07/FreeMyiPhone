"""Core domain models for LocalLens v2.0 (iPhone -> Pen Drive / MacBook Rescue)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path


class MediaCategory(StrEnum):
    """Exact daily subfolder names inside LocalLens_Archive."""

    PHOTOS = "Photos"
    SCREENSHOTS = "Screenshots"
    VIDEOS = "Videos"
    LIVE_PHOTOS = "LivePhotos"
    DOWNLOADS_OTHER = "Downloads_Other"


class FolderDepth(StrEnum):
    """Selectable destination folder depth."""

    YEAR_MONTH_DAY = "year_month_day"
    YEAR_MONTH = "year_month"
    DAY_ONLY = "day_only"


class SourceKind(StrEnum):
    """Media origin: USB-connected iPhone or a local/demo folder."""

    IPHONE_USB = "iphone_usb"
    LOCAL_FOLDER = "local_folder"


class DestinationKind(StrEnum):
    """Target storage type: removable USB Pen Drive or MacBook folder."""

    PENDRIVE = "pendrive"
    MACBOOK = "macbook"


class FilterMode(StrEnum):
    """Smart selection modes for fitting a 256 GB iPhone onto a 128 GB Pen Drive."""

    AUTO_FIT = "auto_fit"
    EVERYTHING = "everything"
    BIG_VIDEOS = "big_videos"
    PHOTOS_ONLY = "photos_only"
    SCREENSHOTS_ONLY = "screenshots_only"
    VIDEOS_ONLY = "videos_only"
    DOWNLOADS_ONLY = "downloads_only"
    YEARS = "years"
    DAYS = "days"


@dataclass(frozen=True, slots=True)
class IPhoneHealth:
    """Live USB iPhone & MacBook storage, speed-headroom, and battery telemetry."""

    connected: bool
    usb_mux_detected: bool
    name: str
    model: str
    serial: str | None
    locked_or_untrusted: bool
    icloud_photos_enabled: bool
    battery_level: int | None
    battery_cycle_count: int | None
    battery_health_pct: int | None
    total_bytes: int | None
    free_bytes: int | None
    used_bytes: int | None
    free_pct: float | None
    is_storage_choked: bool
    speed_status: str
    speed_tips: tuple[str, ...]
    macbook_total_bytes: int
    macbook_free_bytes: int


@dataclass(frozen=True, slots=True)
class DriveInfo:
    """Detected USB Pen Drive / external volume or MacBook archive target."""

    name: str
    mount_path: Path
    archive_path: Path
    kind: DestinationKind
    filesystem: str
    total_bytes: int
    free_bytes: int
    used_bytes: int
    fat32_warning: bool
    write_speed_mbps: float | None = None


@dataclass(frozen=True, slots=True)
class SourceMediaItem:
    """A single photo, video, or Live Photo discovered on the iPhone or local folder."""

    item_id: str
    name: str
    size_bytes: int
    captured_at: datetime
    date_source: str
    category: MediaCategory
    width: int | None = None
    height: int | None = None
    duration_seconds: float | None = None
    local_path: Path | None = None


@dataclass(frozen=True, slots=True)
class YearBucket:
    """Aggregated media counts and bytes for a single capture year."""

    year: int
    count: int
    total_bytes: int
    photos_count: int
    screenshots_count: int
    videos_count: int
    live_photos_count: int
    downloads_count: int


@dataclass(frozen=True, slots=True)
class XRayReport:
    """Complete media breakdown, timeline history, and top space hogs."""

    source_kind: SourceKind
    source_label: str
    total_items: int
    total_bytes: int
    photos_count: int
    photos_bytes: int
    screenshots_count: int
    screenshots_bytes: int
    videos_count: int
    videos_bytes: int
    live_photos_count: int
    live_photos_bytes: int
    downloads_count: int
    downloads_bytes: int
    years: tuple[YearBucket, ...]
    top_videos: tuple[SourceMediaItem, ...]
    icloud_placeholder_suspects: int = 0


@dataclass(frozen=True, slots=True)
class FitPlan:
    """Calculated subset of media items checked against destination free capacity."""

    mode: FilterMode
    selected_items: tuple[SourceMediaItem, ...]
    selected_bytes: int
    dest_free_bytes: int
    fits_destination: bool
    headroom_bytes: int
    estimated_seconds: float | None


@dataclass(slots=True)
class TransferProgress:
    """Live state of an active or completed streaming offload + SHA-256 verification job."""

    job_id: str
    running: bool = False
    phase: str = "idle"
    source_kind: SourceKind = SourceKind.IPHONE_USB
    dest_archive_path: str = ""
    total_files: int = 0
    verified_files: int = 0
    skipped_already_verified: int = 0
    renamed_collisions: int = 0
    failed_files: int = 0
    total_bytes: int = 0
    verified_bytes: int = 0
    current_file: str = ""
    speed_mbps: float | None = None
    eta_seconds: float | None = None
    recent_files: list[str] = field(default_factory=list)
    started_at: str = ""
    finished_at: str | None = None
    errors: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class CleanupResult:
    """Outcome of moving SHA-256 verified items to iPhone Recently Deleted."""

    eligible_verified_count: int
    eligible_bytes: int
    moved_to_recently_deleted: int
    failed_count: int
    message: str
