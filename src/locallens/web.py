"""FastAPI local backend powering the Apple Liquid Glass LocalLens Dashboard."""

from __future__ import annotations

import shutil
import tempfile
import threading
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from locallens import __version__
from locallens.db import VaultDB, vault_db_path
from locallens.drives import (
    ARCHIVE_FOLDER_NAME,
    benchmark_drive_speed,
    build_macbook_destination,
    list_external_drives,
)
from locallens.ios_device import (
    LocalFolderProvider,
    MediaSourceProvider,
    USBIPhoneProvider,
    create_demo_iphone_sandbox,
    probe_iphone_health,
)
from locallens.models import (
    DestinationKind,
    DriveInfo,
    FilterMode,
    SourceMediaItem,
    TransferProgress,
)
from locallens.vault import (
    cleanup_verified_on_source,
    run_verified_offload,
    verify_vault_integrity,
)
from locallens.xray import analyze_source, compute_fit_plan

STATIC_DIR = Path(__file__).parent / "static"


class SourceConfigRequest(BaseModel):
    """Switch active media source between USB iPhone, Demo Simulator, or Mac Folder."""

    mode: str  # "iphone_usb" | "demo" | "local_folder"
    folder_path: str | None = None
    assumed_capacity_gb: int = 256


class SpeedTestRequest(BaseModel):
    """Request a non-destructive write-speed benchmark on a destination path."""

    archive_path: str


class PlanRequest(BaseModel):
    """Compute a Fit-to-Drive plan against destination free space."""

    filter_mode: FilterMode = FilterMode.AUTO_FIT
    dest_free_bytes: int
    selected_years: list[int] = []
    min_video_mb: int = 50
    write_speed_mbps: float | None = None


class OffloadRequest(BaseModel):
    """Start a direct streaming offload + SHA-256 verification job."""

    archive_path: str
    dest_free_bytes: int
    filter_mode: FilterMode = FilterMode.AUTO_FIT
    selected_years: list[int] = []
    min_video_mb: int = 50
    sync: bool = False


class VaultActionRequest(BaseModel):
    """Inspect, verify, or clean up from a destination vault."""

    archive_path: str
    confirm_icloud: bool = False


class _RuntimeState:
    """In-memory session state for the local single-user dashboard."""

    def __init__(self, volumes_root: Path = Path("/Volumes")) -> None:
        self.volumes_root = volumes_root
        self.source_mode: str = "iphone_usb"
        self.custom_folder: Path | None = None
        self.demo_root: Path | None = None
        self.demo_pendrive_dir: Path | None = None
        self.assumed_capacity_gb: int = 256
        self.cached_items: list[SourceMediaItem] = []
        self.speed_cache: dict[str, float] = {}
        self.current_job: TransferProgress = TransferProgress(job_id="none")
        self.lock = threading.Lock()

    def ensure_demo_ready(self) -> tuple[Path, Path]:
        if self.demo_root is None or not self.demo_root.exists():
            base = Path(tempfile.mkdtemp(prefix="locallens_iphone16_demo_"))
            self.demo_root = create_demo_iphone_sandbox(base / "iPhone16_DCIM")
            self.demo_pendrive_dir = base / "SanDisk_128GB_Demo"
            self.demo_pendrive_dir.mkdir(parents=True, exist_ok=True)
        assert self.demo_pendrive_dir is not None
        return self.demo_root, self.demo_pendrive_dir

    def get_provider(self) -> MediaSourceProvider:
        if self.source_mode == "demo":
            demo_src, _ = self.ensure_demo_ready()
            return LocalFolderProvider(demo_src, allow_demo_recently_deleted=True)
        if self.source_mode == "local_folder" and self.custom_folder is not None:
            return LocalFolderProvider(self.custom_folder, allow_demo_recently_deleted=False)
        return USBIPhoneProvider()


def _serialize_drive(d: DriveInfo, speed_cache: dict[str, float]) -> dict[str, Any]:
    return {
        "name": d.name,
        "mount_path": str(d.mount_path),
        "archive_path": str(d.archive_path),
        "kind": d.kind.value,
        "filesystem": d.filesystem,
        "total_bytes": d.total_bytes,
        "free_bytes": d.free_bytes,
        "used_bytes": d.used_bytes,
        "fat32_warning": d.fat32_warning,
        "write_speed_mbps": speed_cache.get(str(d.archive_path), d.write_speed_mbps),
    }


def _sample_archive_tree(archive_root: Path, limit: int = 12) -> list[str]:
    """Return a concise sample of organized daily relative paths inside ``archive_root``."""
    if not archive_root.exists():
        return []
    found: list[str] = []
    for p in sorted(archive_root.rglob("*")):
        if ".locallens" in p.parts or not p.is_file():
            continue
        found.append(str(p.relative_to(archive_root)))
        if len(found) >= limit:
            break
    return found


def create_app(*, volumes_root: Path = Path("/Volumes")) -> FastAPI:
    """Create the LocalLens v2.0 FastAPI application."""
    state = _RuntimeState(volumes_root=volumes_root)

    app = FastAPI(
        title="LocalLens",
        version=__version__,
        description="Offline iPhone -> Pen Drive / MacBook Rescue & Storage X-Ray.",
    )

    @app.get("/", response_class=HTMLResponse)
    def serve_dashboard() -> HTMLResponse:
        html_file = STATIC_DIR / "index.html"
        return HTMLResponse(content=html_file.read_text(encoding="utf-8"))

    @app.get("/api/overview")
    def api_overview() -> dict[str, Any]:
        demo_active = state.source_mode == "demo"
        sim_used = sum(i.size_bytes for i in state.cached_items) if state.cached_items else None
        health = probe_iphone_health(
            assumed_capacity_gb=state.assumed_capacity_gb,
            simulated_used_bytes=sim_used if not demo_active else None,
            demo_active=demo_active,
        )

        pendrives = list_external_drives(state.volumes_root)
        if demo_active:
            _, demo_usb = state.ensure_demo_ready()
            usage = shutil.disk_usage(demo_usb)
            # Simulate a 128 GB ExFAT Pen Drive (~118 GB usable)
            sim_total = 128 * (1024**3)
            sim_free = min(usage.free, 118 * (1024**3))
            pendrives.insert(
                0,
                DriveInfo(
                    name="SanDisk 128GB (Demo USB)",
                    mount_path=demo_usb,
                    archive_path=demo_usb / ARCHIVE_FOLDER_NAME,
                    kind=DestinationKind.PENDRIVE,
                    filesystem="ExFAT",
                    total_bytes=sim_total,
                    free_bytes=sim_free,
                    used_bytes=sim_total - sim_free,
                    fat32_warning=False,
                ),
            )

        mac_dest = build_macbook_destination()
        return {
            "version": __version__,
            "source_mode": state.source_mode,
            "custom_folder": str(state.custom_folder) if state.custom_folder else "",
            "iphone": asdict(health),
            "pendrives": [_serialize_drive(d, state.speed_cache) for d in pendrives],
            "macbook": _serialize_drive(mac_dest, state.speed_cache),
        }

    @app.post("/api/source")
    def api_set_source(req: SourceConfigRequest) -> dict[str, Any]:
        if req.mode not in {"iphone_usb", "demo", "local_folder"}:
            raise HTTPException(status_code=400, detail="Unsupported source mode")
        if req.mode == "local_folder":
            if not req.folder_path:
                raise HTTPException(status_code=400, detail="Folder path is required")
            folder = Path(req.folder_path).expanduser().resolve()
            if not folder.exists() or not folder.is_dir():
                raise HTTPException(status_code=400, detail=f"Directory not found: {folder}")
            state.custom_folder = folder
        elif req.mode == "demo":
            state.ensure_demo_ready()

        state.source_mode = req.mode
        state.assumed_capacity_gb = max(32, min(2048, req.assumed_capacity_gb))
        state.cached_items = []
        return api_overview()

    @app.post("/api/speedtest")
    def api_speedtest(req: SpeedTestRequest) -> dict[str, Any]:
        target = Path(req.archive_path).expanduser().resolve()
        try:
            mbps = benchmark_drive_speed(target, payload_mb=4)
        except OSError as exc:
            raise HTTPException(status_code=400, detail=f"Speed test failed: {exc}") from exc
        state.speed_cache[str(target)] = mbps
        return {"archive_path": str(target), "write_speed_mbps": mbps}

    @app.post("/api/xray")
    def api_xray() -> dict[str, Any]:
        provider = state.get_provider()
        try:
            report, items = analyze_source(provider)
        except (FileNotFoundError, OSError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        state.cached_items = items
        return {
            "source_kind": report.source_kind.value,
            "source_label": report.source_label,
            "total_items": report.total_items,
            "total_bytes": report.total_bytes,
            "photos_count": report.photos_count,
            "photos_bytes": report.photos_bytes,
            "videos_count": report.videos_count,
            "videos_bytes": report.videos_bytes,
            "live_photos_count": report.live_photos_count,
            "live_photos_bytes": report.live_photos_bytes,
            "icloud_placeholder_suspects": report.icloud_placeholder_suspects,
            "years": [asdict(y) for y in report.years],
            "top_videos": [
                {
                    "item_id": v.item_id,
                    "name": v.name,
                    "size_bytes": v.size_bytes,
                    "captured_at": v.captured_at.strftime("%Y-%m-%d"),
                }
                for v in report.top_videos[:10]
            ],
        }

    @app.post("/api/plan")
    def api_plan(req: PlanRequest) -> dict[str, Any]:
        if not state.cached_items:
            provider = state.get_provider()
            _, state.cached_items = analyze_source(provider)

        plan = compute_fit_plan(
            state.cached_items,
            mode=req.filter_mode,
            dest_free_bytes=req.dest_free_bytes,
            selected_years=set(req.selected_years),
            min_video_mb=req.min_video_mb,
            write_speed_mbps=req.write_speed_mbps,
        )
        return {
            "mode": plan.mode.value,
            "selected_count": len(plan.selected_items),
            "selected_bytes": plan.selected_bytes,
            "dest_free_bytes": plan.dest_free_bytes,
            "fits_destination": plan.fits_destination,
            "headroom_bytes": plan.headroom_bytes,
            "estimated_seconds": plan.estimated_seconds,
        }

    @app.post("/api/offload/start")
    def api_offload_start(req: OffloadRequest) -> dict[str, Any]:
        with state.lock:
            if state.current_job.running:
                raise HTTPException(status_code=409, detail="An offload job is already running")

            provider = state.get_provider()
            if not state.cached_items:
                _, state.cached_items = analyze_source(provider)

            plan = compute_fit_plan(
                state.cached_items,
                mode=req.filter_mode,
                dest_free_bytes=req.dest_free_bytes,
                selected_years=set(req.selected_years),
                min_video_mb=req.min_video_mb,
            )
            if not plan.fits_destination:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "Selected media exceeds destination free space. "
                        "Use Auto-Fit or filter by year."
                    ),
                )

            archive_root = Path(req.archive_path).expanduser().resolve()
            job = TransferProgress(
                job_id="starting",
                running=True,
                phase="starting",
                total_files=len(plan.selected_items),
                total_bytes=plan.selected_bytes,
                dest_archive_path=str(archive_root),
            )
            state.current_job = job
            chosen_items = list(plan.selected_items)

        def _worker() -> None:
            run_verified_offload(
                provider=provider,
                items=chosen_items,
                archive_root=archive_root,
                filter_mode=req.filter_mode.value,
                progress=job,
            )

        if req.sync:
            _worker()
        else:
            thread = threading.Thread(target=_worker, daemon=True)
            thread.start()

        return asdict(state.current_job)

    @app.get("/api/offload/status")
    def api_offload_status(archive_path: str | None = None) -> dict[str, Any]:
        data = asdict(state.current_job)
        target_str = archive_path or state.current_job.dest_archive_path
        if target_str:
            target = Path(target_str).expanduser().resolve()
            if vault_db_path(target).exists():
                with VaultDB(target) as vdb:
                    data["vault"] = vdb.get_vault_summary()
                data["sample_tree"] = _sample_archive_tree(target)
        return data

    @app.post("/api/verify")
    def api_verify(req: VaultActionRequest) -> dict[str, Any]:
        target = Path(req.archive_path).expanduser().resolve()
        return verify_vault_integrity(target)

    @app.post("/api/cleanup")
    def api_cleanup(req: VaultActionRequest) -> dict[str, Any]:
        health = probe_iphone_health(demo_active=(state.source_mode == "demo"))
        if health.icloud_photos_enabled and not req.confirm_icloud:
            raise HTTPException(
                status_code=400,
                detail="iCloud Photos is enabled on this iPhone. Confirm iCloud deletion first.",
            )
        provider = state.get_provider()
        target = Path(req.archive_path).expanduser().resolve()
        result = cleanup_verified_on_source(provider=provider, archive_root=target)
        # Refresh cached items after cleanup
        state.cached_items = []
        return asdict(result)

    return app
