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

DRIVE_SAFETY_RATIO = 0.96
ICLOUD_PLACEHOLDER_SUSPECT_BYTES = 2048


def analyze_source(provider: MediaSourceProvider) -> tuple[XRayReport, list[SourceMediaItem]]:
    """Scan ``provider`` and return a 5-bucket XRayReport plus discovered items."""
    items = provider.list_media()

    counts: dict[MediaCategory, int] = dict.fromkeys(MediaCategory, 0)
    byte_totals: dict[MediaCategory, int] = dict.fromkeys(MediaCategory, 0)
    suspect_placeholders = 0

    by_year: dict[int, list[SourceMediaItem]] = defaultdict(list)
    real_videos: list[SourceMediaItem] = []

    for item in items:
        by_year[item.captured_at.year].append(item)
        if 0 < item.size_bytes < ICLOUD_PLACEHOLDER_SUSPECT_BYTES:
            suspect_placeholders += 1
        counts[item.category] += 1
        byte_totals[item.category] += item.size_bytes
        if item.category is MediaCategory.VIDEOS:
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
                screenshots_count=sum(
                    1 for i in bucket_items if i.category is MediaCategory.SCREENSHOTS
                ),
                videos_count=sum(1 for i in bucket_items if i.category is MediaCategory.VIDEOS),
                live_photos_count=sum(
                    1 for i in bucket_items if i.category is MediaCategory.LIVE_PHOTOS
                ),
                downloads_count=sum(
                    1 for i in bucket_items if i.category is MediaCategory.DOWNLOADS_OTHER
                ),
            )
        )

    top_videos = tuple(sorted(real_videos, key=lambda x: x.size_bytes, reverse=True)[:25])
    total_bytes = sum(byte_totals.values())

    report = XRayReport(
        source_kind=provider.source_kind,
        source_label=provider.label,
        total_items=len(items),
        total_bytes=total_bytes,
        photos_count=counts[MediaCategory.PHOTOS],
        photos_bytes=byte_totals[MediaCategory.PHOTOS],
        screenshots_count=counts[MediaCategory.SCREENSHOTS],
        screenshots_bytes=byte_totals[MediaCategory.SCREENSHOTS],
        videos_count=counts[MediaCategory.VIDEOS],
        videos_bytes=byte_totals[MediaCategory.VIDEOS],
        live_photos_count=counts[MediaCategory.LIVE_PHOTOS],
        live_photos_bytes=byte_totals[MediaCategory.LIVE_PHOTOS],
        downloads_count=counts[MediaCategory.DOWNLOADS_OTHER],
        downloads_bytes=byte_totals[MediaCategory.DOWNLOADS_OTHER],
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
    selected_days: set[str] | None = None,
    skip_categories: set[MediaCategory] | None = None,
    min_video_mb: int = 50,
    write_speed_mbps: float | None = None,
) -> FitPlan:
    """Compute the exact media slice respecting skip toggles, days, and destination capacity."""
    safe_budget = int(dest_free_bytes * DRIVE_SAFETY_RATIO)
    skipped = skip_categories or set()
    eligible = [i for i in items if i.category not in skipped]
    ordered_oldest = sorted(eligible, key=lambda i: (i.captured_at, i.name))

    chosen: list[SourceMediaItem] = []

    if mode is FilterMode.EVERYTHING:
        chosen = ordered_oldest
    elif mode is FilterMode.BIG_VIDEOS:
        min_bytes = min_video_mb * 1024 * 1024
        chosen = sorted(
            (
                i
                for i in eligible
                if i.category is MediaCategory.VIDEOS and i.size_bytes >= min_bytes
            ),
            key=lambda i: i.size_bytes,
            reverse=True,
        )
    elif mode is FilterMode.PHOTOS_ONLY:
        chosen = [i for i in ordered_oldest if i.category is MediaCategory.PHOTOS]
    elif mode is FilterMode.SCREENSHOTS_ONLY:
        chosen = [i for i in ordered_oldest if i.category is MediaCategory.SCREENSHOTS]
    elif mode is FilterMode.VIDEOS_ONLY:
        chosen = [i for i in ordered_oldest if i.category is MediaCategory.VIDEOS]
    elif mode is FilterMode.DOWNLOADS_ONLY:
        chosen = [i for i in ordered_oldest if i.category is MediaCategory.DOWNLOADS_OTHER]
    elif mode is FilterMode.YEARS:
        active_years = selected_years or set()
        chosen = [i for i in ordered_oldest if i.captured_at.year in active_years]
    elif mode is FilterMode.DAYS:
        active_days = selected_days or set()
        chosen = [i for i in ordered_oldest if i.captured_at.strftime("%Y-%m-%d") in active_days]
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
    effective_mbps = write_speed_mbps if (write_speed_mbps and write_speed_mbps > 0) else 15.0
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
