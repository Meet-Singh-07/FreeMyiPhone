"""Comprehensive test suite for LocalLens v2.0 (iPhone -> Pen Drive / MacBook Rescue)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from locallens.cli import app as cli_app
from locallens.drives import _is_fat32, benchmark_drive_speed, list_external_drives
from locallens.ios_device import (
    LocalFolderProvider,
    create_demo_iphone_sandbox,
    probe_iphone_health,
)
from locallens.models import FilterMode, MediaCategory
from locallens.vault import (
    cleanup_verified_on_source,
    run_verified_offload,
    verify_vault_integrity,
)
from locallens.web import create_app
from locallens.xray import analyze_source, compute_fit_plan

runner = CliRunner()


def test_fat32_detection_and_pendrive_discovery(tmp_path: Path) -> None:
    """FAT32 is flagged while ExFAT/APFS are clean; mock /Volumes discovers writable drives."""
    assert _is_fat32("MS-DOS FAT32") is True
    assert _is_fat32("ExFAT") is False
    assert _is_fat32("APFS") is False

    fake_volumes = tmp_path / "Volumes"
    (fake_volumes / "SanDisk_128GB").mkdir(parents=True)
    drives = list_external_drives(fake_volumes)
    assert len(drives) == 1
    assert drives[0].name == "SanDisk_128GB"
    assert drives[0].fat32_warning is False

    mbps = benchmark_drive_speed(fake_volumes / "SanDisk_128GB", payload_mb=1)
    assert mbps > 0.0


def test_iphone_health_choke_threshold() -> None:
    """256 GB iPhone with <15% free space triggers storage choke slowdown alert."""
    health = probe_iphone_health(assumed_capacity_gb=256, demo_active=True)
    assert health.connected is True
    assert health.is_storage_choked is True
    assert health.free_pct is not None and health.free_pct < 15.0
    assert any("15%" in tip for tip in health.speed_tips)


def test_xray_live_photos_and_fit_to_128gb_planner(tmp_path: Path) -> None:
    """Live Photo .MOV pairs separate cleanly from real Videos, and Auto-Fit prevents overflow."""
    sandbox = create_demo_iphone_sandbox(tmp_path / "iphone16")
    provider = LocalFolderProvider(sandbox, allow_demo_recently_deleted=True)

    report, items = analyze_source(provider)
    assert report.photos_count == 4
    assert report.live_photos_count == 2
    assert report.videos_count == 2
    assert [y.year for y in report.years] == [2023, 2024, 2025, 2026]

    categories = {i.name: i.category for i in items}
    assert categories["IMG_2105.JPG"] is MediaCategory.PHOTOS
    assert categories["IMG_2105.MOV"] is MediaCategory.LIVE_PHOTOS
    assert categories["IMG_20251225_201500.MOV"] is MediaCategory.VIDEOS

    # Tight destination budget (15 KB) -> Everything overflows, Auto-Fit fits cleanly!
    tiny_budget = 15_000
    all_plan = compute_fit_plan(items, mode=FilterMode.EVERYTHING, dest_free_bytes=tiny_budget)
    assert all_plan.fits_destination is False

    fit_plan = compute_fit_plan(items, mode=FilterMode.AUTO_FIT, dest_free_bytes=tiny_budget)
    assert fit_plan.fits_destination is True
    assert 0 < len(fit_plan.selected_items) < len(items)


def test_daily_folder_layout_sha256_resume_and_safe_cleanup_gate(tmp_path: Path) -> None:
    """Verify YYYY/YYYY-MM/YYYY-MM-DD/{Photos,Videos,LivePhotos}, resume, and cleanup gate."""
    sandbox = create_demo_iphone_sandbox(tmp_path / "iphone_src")
    archive = tmp_path / "PenDrive" / "LocalLens_Archive"
    provider = LocalFolderProvider(sandbox, allow_demo_recently_deleted=True)

    _, items = analyze_source(provider)
    prog1 = run_verified_offload(provider=provider, items=items, archive_root=archive)
    assert prog1.verified_files == 8
    assert prog1.failed_files == 0

    # Precision daily subfolders created only where needed (no empty Videos/ on photo-only days!)
    day_2024_05_12 = archive / "2024" / "2024-05" / "2024-05-12"
    assert (day_2024_05_12 / "Photos" / "IMG_2105.JPG").exists()
    assert (day_2024_05_12 / "LivePhotos" / "IMG_2105.MOV").exists()
    assert not (day_2024_05_12 / "Videos").exists()

    day_2025_12_25 = archive / "2025" / "2025-12" / "2025-12-25"
    assert (day_2025_12_25 / "Videos" / "IMG_20251225_201500.MOV").exists()
    assert not (day_2025_12_25 / "Photos").exists()

    # Cable-bump resume: second run skips all 8 already-verified files
    prog2 = run_verified_offload(provider=provider, items=items, archive_root=archive)
    assert prog2.skipped_already_verified == 8

    # Corrupting 1 backup file on Pen Drive blocks deleting that corrupted item from source!
    corrupted_target = day_2024_05_12 / "Photos" / "IMG_2105.JPG"
    corrupted_target.write_bytes(b"bit-rot-corruption")

    integrity = verify_vault_integrity(archive)
    assert integrity["healthy"] is False
    assert len(integrity["mismatched"]) == 1  # type: ignore[arg-type]

    cleanup = cleanup_verified_on_source(provider=provider, archive_root=archive)
    assert cleanup.eligible_verified_count == 7  # Corrupted file excluded from deletion!
    assert cleanup.moved_to_recently_deleted == 7
    # Unverified/corrupted item remained untouched on source iPhone!
    assert (sandbox / "100APPLE" / "IMG_2105.JPG").exists()
    assert len(list((sandbox / ".RecentlyDeleted").iterdir())) == 7


def test_apple_glass_web_api_and_cli_end_to_end(tmp_path: Path) -> None:
    """Exercise Apple Glass HTML (zero external CDNs), Demo 16 API workflow, and CLI commands."""
    client = TestClient(create_app(volumes_root=tmp_path / "Volumes"))

    home = client.get("/")
    assert home.status_code == 200
    assert "FreeMyiPhone" in home.text
    assert 'data-mode="auto"' in home.text
    assert "https://" not in home.text  # 100% offline, zero external CDNs

    # Activate Demo iPhone 16 Simulator
    ov = client.post("/api/source", json={"mode": "demo"}).json()
    assert ov["source_mode"] == "demo"
    assert len(ov["pendrives"]) >= 1
    demo_archive = ov["pendrives"][0]["archive_path"]
    demo_free = ov["pendrives"][0]["free_bytes"]

    xr = client.post("/api/xray").json()
    assert xr["total_items"] == 8

    plan = client.post(
        "/api/plan",
        json={"filter_mode": "auto_fit", "dest_free_bytes": demo_free},
    ).json()
    assert plan["fits_destination"] is True
    assert plan["selected_count"] == 8

    prev = client.post(
        "/api/preview",
        json={"filter_mode": "auto_fit", "dest_free_bytes": demo_free},
    ).json()
    assert prev["total_selected"] == 8
    assert len(prev["folder_tree"]) == 4
    assert len(prev["items"]) == 8
    first_thumb = client.get(prev["items"][0]["thumb_url"])
    assert first_thumb.status_code == 200

    off = client.post(
        "/api/offload/start",
        json={
            "archive_path": demo_archive,
            "dest_free_bytes": demo_free,
            "filter_mode": "auto_fit",
            "sync": True,
        },
    ).json()
    assert off["verified_files"] == 8

    ver = client.post("/api/verify", json={"archive_path": demo_archive}).json()
    assert ver["healthy"] is True

    clean = client.post("/api/cleanup", json={"archive_path": demo_archive}).json()
    assert clean["moved_to_recently_deleted"] == 8

    # CLI commands check
    cli_src = create_demo_iphone_sandbox(tmp_path / "cli_iphone")
    cli_dst = tmp_path / "cli_usb"
    assert runner.invoke(cli_app, ["xray", "--source", str(cli_src)]).exit_code == 0
    assert (
        runner.invoke(
            cli_app,
            ["offload", "--source", str(cli_src), "--dest", str(cli_dst)],
        ).exit_code
        == 0
    )
    assert runner.invoke(cli_app, ["verify", str(cli_dst / "FreeMyiPhone_Archive")]).exit_code == 0
