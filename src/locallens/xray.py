"""iPhone Storage X-Ray analyzer and Smart Fit-to-128GB capacity planner."""

from __future__ import annotations

from collections import defaultdict

from locallens.ios_device import MediaSourceProvider
from locallens.models import (
    FilterMode,
    FitPlan,
    MediaCategory,
    SourceMediaItem,
    XRayReport,
    YearBucket,
)

# Leave 4% headroom on Pen Drives so ExFAT/FAT allocation tables & vault.db never choke
DRIVE_SAFETY_RATIO = 0.96
ICLOUD_PLACEHOLDER_SUSPECT_BYTES = 2048


def analyze_source(provider: MediaSourceProvider) -> tuple[XRayReport, list[SourceMediaItem]]:
    """Scan ``provider`` and return an XRayReport plus the raw discovered items."""
    items = provider.list_media()

    photos_count = 0
    photos_bytes = 0
    videos_count = 0
    videos_bytes = 0
    live_count = 0
    live_bytes = 0
    suspect_placeholders = 0

    by_year: dict[int, list[SourceMediaItem]] = defaultdict(list)
    real_videos: list[SourceMediaItem] = []

    for item in items:
        by_year[item.captured_at.year].append(item)
        if 0 < item.size_bytes < ICLOUD_PLACEHOLDER_SUSPECT_BYTES:
            suspect_placeholders += 1

        if item.category is MediaCategory.PHOTOS:
            photos_count += 1
            photos_bytes += item.size_bytes
        elif item.category is MediaCategory.LIVE_PHOTOS:
            live_count += 1
            live_bytes += item.size_bytes
        else:
            videos_count += 1
            videos_bytes += item.size_bytes
            real_videos.append(item)

    year_buckets: list[YearBucket] = []
    for year in sorted(by_year.keys()):
        bucket_items = by_year[year]
        year_buckets.append(
            YearBucket(
                year=year,
                count=len(bucket_items),
                total_bytes=sum(i.size_bytes for i in bucket_items),
                photos_count=sum(1 for i in bucket_items if i.category is MediaCategory.PHOTOS),
                videos_count=sum(1 for i in bucket_items if i.category is MediaCategory.VIDEOS),
                live_photos_count=sum(
                    1 for i in bucket_items if i.category is MediaCategory.LIVE_PHOTOS
                ),
            )
        )

    top_videos = tuple(sorted(real_videos, key=lambda x: x.size_bytes, reverse=True)[:25])
    total_bytes = photos_bytes + videos_bytes + live_bytes

    report = XRayReport(
        source_kind=provider.source_kind,
        source_label=provider.label,
        total_items=len(items),
        total_bytes=total_bytes,
        photos_count=photos_count,
        photos_bytes=photos_bytes,
        videos_count=videos_count,
        videos_bytes=videos_bytes,
        live_photos_count=live_count,
        live_photos_bytes=live_bytes,
        years=tuple(year_buckets),
        top_videos=top_videos,
        icloud_placeholder_suspects=suspect_placeholders,
    )
    return report, items


def compute_fit_plan(
    items: list[SourceMediaItem],
    *,
    mode: FilterMode,
    dest_free_bytes: int,
    selected_years: set[int] | None = None,
    min_video_mb: int = 50,
    write_speed_mbps: float | None = None,
) -> FitPlan:
    """Compute the exact media slice and verify it fits inside ``dest_free_bytes``."""
    safe_budget = int(dest_free_bytes * DRIVE_SAFETY_RATIO)
    ordered_oldest = sorted(items, key=lambda i: (i.captured_at, i.name))

    chosen: list[SourceMediaItem] = []

    if mode is FilterMode.EVERYTHING:
        chosen = ordered_oldest
    elif mode is FilterMode.BIG_VIDEOS:
        min_bytes = min_video_mb * 1024 * 1024
        chosen = sorted(
            (i for i in items if i.category is MediaCategory.VIDEOS and i.size_bytes >= min_bytes),
            key=lambda i: i.size_bytes,
            reverse=True,
        )
    elif mode is FilterMode.PHOTOS_ONLY:
        chosen = [i for i in ordered_oldest if i.category is MediaCategory.PHOTOS]
    elif mode is FilterMode.VIDEOS_ONLY:
        chosen = [i for i in ordered_oldest if i.category is MediaCategory.VIDEOS]
    elif mode is FilterMode.YEARS:
        active_years = selected_years or set()
        chosen = [i for i in ordered_oldest if i.captured_at.year in active_years]
    elif mode is FilterMode.AUTO_FIT:
        running = 0
        for item in ordered_oldest:
            if running + item.size_bytes <= safe_budget:
                chosen.append(item)
                running += item.size_bytes

    selected_bytes = sum(i.size_bytes for i in chosen)
    fits = selected_bytes <= safe_budget
    headroom = dest_free_bytes - selected_bytes

    eta: float | None = None
    effective_mbps = write_speed_mbps if (write_speed_mbps and write_speed_mbps > 0) else 35.0
    if selected_bytes > 0:
        eta = round((selected_bytes / (1024 * 1024)) / effective_mbps, 1)

    return FitPlan(
        mode=mode,
        selected_items=tuple(chosen),
        selected_bytes=selected_bytes,
        dest_free_bytes=dest_free_bytes,
        fits_destination=fits,
        headroom_bytes=headroom,
        estimated_seconds=eta,
    )
