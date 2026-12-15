"""Tests for v2.1.0: 5-bucket separation, skip toggles, day selection, and drive re-sort."""

from __future__ import annotations

from pathlib import Path

from locallens.ios_device import LocalFolderProvider, create_demo_iphone_sandbox
from locallens.media_utils import classify_media_category
from locallens.models import FilterMode, FolderDepth, MediaCategory
from locallens.vault import resort_existing_archive, run_verified_offload
from locallens.xray import analyze_source, compute_fit_plan


def test_five_buckets_skip_toggles_day_filter_and_resort(tmp_path: Path) -> None:
    """Verify Screenshots/Downloads separation, skip toggles, day filter, and in-place re-sort."""
    assert (
        classify_media_category("IMG_6175.PNG", 500_000, None, set()) is MediaCategory.SCREENSHOTS
    )
    assert (
        classify_media_category("IMG-20250501-WA0001.JPG", 50_000, None, set())
        is MediaCategory.DOWNLOADS_OTHER
    )
    assert (
        classify_media_category("clip.mp4", 5_000_000, None, set()) is MediaCategory.DOWNLOADS_OTHER
    )

    sandbox = create_demo_iphone_sandbox(tmp_path / "iphone_v21")
    (sandbox / "100APPLE" / "IMG_20251010_120000.PNG").write_bytes(b"\x89PNG\r\n\x1a\nscreenshot")
    (sandbox / "100APPLE" / "VID-20251010-WA0001.MP4").write_bytes(b"mp4-download-bytes")

    provider = LocalFolderProvider(sandbox)
    report, items = analyze_source(provider)
    assert report.screenshots_count == 1
    assert report.downloads_count == 1

    # Skip Screenshots + Live Photos -> excluded from plan
    plan = compute_fit_plan(
        items,
        mode=FilterMode.EVERYTHING,
        dest_free_bytes=100_000_000,
        skip_categories={MediaCategory.SCREENSHOTS, MediaCategory.LIVE_PHOTOS},
    )
    names = {i.name for i in plan.selected_items}
    assert "IMG_20251010_120000.PNG" not in names
    assert "IMG_2105.MOV" not in names

    # Day-only filter picks only 2025-10-10
    day_plan = compute_fit_plan(
        items,
        mode=FilterMode.DAYS,
        dest_free_bytes=100_000_000,
        selected_days={"2025-10-10"},
    )
    assert len(day_plan.selected_items) == 2

    # Offload with YEAR_MONTH depth and verify in-place re-sort runs cleanly
    archive = tmp_path / "archive_v21"
    prog = run_verified_offload(
        provider=provider,
        items=items,
        archive_root=archive,
        folder_depth=FolderDepth.YEAR_MONTH,
    )
    assert prog.verified_files == len(items)
    assert (archive / "2025" / "2025-10" / "Screenshots" / "IMG_20251010_120000.PNG").exists()
    assert (archive / "2025" / "2025-10" / "Downloads_Other" / "VID-20251010-WA0001.MP4").exists()

    resort_res = resort_existing_archive(archive)
    assert resort_res["checked"] == len(items)
