"""Media classification, Live Photo pairing, and 4-tier capture date parsing."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from PIL import Image, UnidentifiedImageError

from locallens.models import MediaCategory

PHOTO_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".jpg",
        ".jpeg",
        ".png",
        ".heic",
        ".heif",
        ".webp",
        ".tif",
        ".tiff",
        ".gif",
        ".bmp",
        ".dng",
        ".raw",
        ".cr2",
        ".nef",
        ".arw",
    }
)

VIDEO_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".mov",
        ".mp4",
        ".m4v",
        ".avi",
        ".mkv",
        ".3gp",
        ".mts",
        ".m2ts",
        ".webm",
    }
)

IGNORED_FILENAMES: frozenset[str] = frozenset({".ds_store", "thumbs.db", "desktop.ini"})

# Live Photo companion threshold: paired .MOV with matching photo stem and <= 18 MB / <= 4.0s
LIVE_PHOTO_MAX_BYTES = 18 * 1024 * 1024
LIVE_PHOTO_MAX_DURATION_SEC = 4.0

_EXIF_DT_RE = re.compile(
    r"^(?P<year>\d{4}):(?P<month>\d{2}):(?P<day>\d{2})"
    r"[ T](?P<hour>\d{2}):(?P<minute>\d{2}):(?P<second>\d{2})"
)

_FILENAME_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"(?<!\d)(?P<year>(?:19|20)\d{2})(?P<month>\d{2})(?P<day>\d{2})"
        r"[_-](?P<hour>\d{2})(?P<minute>\d{2})(?P<second>\d{2})(?!\d)"
    ),
    re.compile(
        r"(?<!\d)(?P<year>(?:19|20)\d{2})[-_](?P<month>\d{2})[-_](?P<day>\d{2})"
        r"[ _T-](?P<hour>\d{2})[:.-](?P<minute>\d{2})[:.-](?P<second>\d{2})(?!\d)"
    ),
    re.compile(r"(?<!\d)(?P<year>(?:19|20)\d{2})[-_](?P<month>\d{2})[-_](?P<day>\d{2})(?!\d)"),
    re.compile(r"(?<!\d)(?P<year>(?:19|20)\d{2})(?P<month>\d{2})(?P<day>\d{2})(?!\d)"),
)


def is_ignored_filename(name: str) -> bool:
    """Return True if a filename is OS junk."""
    return name.lower() in IGNORED_FILENAMES or name.startswith("._")


def base_media_kind(filename: str) -> str | None:
    """Return ``'photo'``, ``'video'``, or ``None`` from file extension."""
    ext = Path(filename).suffix.lower()
    if ext in PHOTO_EXTENSIONS:
        return "photo"
    if ext in VIDEO_EXTENSIONS:
        return "video"
    return None


DOWNLOAD_PHOTO_EXTENSIONS: frozenset[str] = frozenset({".webp", ".gif", ".bmp"})
DOWNLOAD_VIDEO_EXTENSIONS: frozenset[str] = frozenset(
    {".mp4", ".m4v", ".avi", ".mkv", ".3gp", ".webm"}
)


def classify_media_category(
    filename: str,
    size_bytes: int,
    duration_seconds: float | None,
    photo_stems_upper: set[str],
    *,
    has_camera_exif: bool | None = None,
) -> MediaCategory | None:
    """Classify a file into Photos, Screenshots, Videos, LivePhotos, or Downloads_Other."""
    kind = base_media_kind(filename)
    if kind is None:
        return None

    path_obj = Path(filename)
    ext = path_obj.suffix.lower()
    stem_upper = path_obj.stem.upper()

    if kind == "photo":
        # iPhone screenshots are saved as .PNG (or explicitly named Screenshot)
        if ext == ".png" or "SCREENSHOT" in stem_upper:
            return MediaCategory.SCREENSHOTS
        # Web/WhatsApp/meme formats or non-EXIF downloaded JPEGs
        if (
            ext in DOWNLOAD_PHOTO_EXTENSIONS
            or "-WA" in stem_upper
            or stem_upper.startswith("WHATSAPP")
        ):
            return MediaCategory.DOWNLOADS_OTHER
        if has_camera_exif is False and ext in {".jpg", ".jpeg"}:
            return MediaCategory.DOWNLOADS_OTHER
        return MediaCategory.PHOTOS

    # Video classification: check Live Photo companion first
    is_mov = ext == ".mov"
    has_paired_photo = stem_upper in photo_stems_upper
    short_duration = (
        duration_seconds is not None and 0 < duration_seconds <= LIVE_PHOTO_MAX_DURATION_SEC
    )
    small_clip = size_bytes <= LIVE_PHOTO_MAX_BYTES

    if is_mov and has_paired_photo and (short_duration or small_clip):
        return MediaCategory.LIVE_PHOTOS
    if ext in DOWNLOAD_VIDEO_EXTENSIONS or "-WA" in stem_upper:
        return MediaCategory.DOWNLOADS_OTHER
    return MediaCategory.VIDEOS


def parse_timestamp(raw: str | None) -> datetime | None:
    """Parse EXIF or ISO-8601 date string into a UTC-aware datetime."""
    if not raw:
        return None
    value = raw.strip()
    if not value or value.startswith("0000"):
        return None

    m = _EXIF_DT_RE.match(value)
    if m:
        try:
            year = int(m.group("year"))
            if not (1970 <= year <= 2100):
                return None
            return datetime(
                year,
                int(m.group("month")),
                int(m.group("day")),
                int(m.group("hour")),
                int(m.group("minute")),
                int(m.group("second")),
                tzinfo=UTC,
            )
        except ValueError:
            return None

    iso_str = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        dt = datetime.fromisoformat(iso_str)
    except ValueError:
        return None
    if not (1970 <= dt.year <= 2100):
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def parse_filename_date(filename: str) -> datetime | None:
    """Extract capture timestamp from common phone/camera filename patterns."""
    stem = Path(filename).stem
    for pattern in _FILENAME_PATTERNS:
        match = pattern.search(stem)
        if not match:
            continue
        groups = match.groupdict()
        try:
            year = int(groups["year"])
            if not (1970 <= year <= 2100):
                continue
            return datetime(
                year,
                int(groups["month"]),
                int(groups["day"]),
                int(groups.get("hour") or 0),
                int(groups.get("minute") or 0),
                int(groups.get("second") or 0),
                tzinfo=UTC,
            )
        except ValueError:
            continue
    return None


def extract_local_photo_info(path: Path) -> tuple[datetime | None, int | None, int | None]:
    """Read EXIF DateTimeOriginal and dimensions from a local photo using Pillow."""
    try:
        with Image.open(path) as img:
            width, height = img.size
            exif = img.getexif()
            raw_dt: Any = None
            ifd = exif.get_ifd(34665)
            if isinstance(ifd, Mapping):
                raw_dt = ifd.get(36867)
            if raw_dt is None:
                raw_dt = exif.get(36867)
            if isinstance(raw_dt, bytes):
                raw_dt = raw_dt.decode("utf-8", errors="ignore")
            dt = parse_timestamp(raw_dt if isinstance(raw_dt, str) else None)
            return dt, (width if width > 0 else None), (height if height > 0 else None)
    except (UnidentifiedImageError, OSError, ValueError):
        return None, None, None
