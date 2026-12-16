"""USB iPhone hardware diagnostics, ImageCaptureCore bridge client, and simulator source."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import os
import plistlib
import socket
import struct
import subprocess
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from PIL import Image

from locallens.drives import get_macbook_disk_usage
from locallens.media_utils import (
    base_media_kind,
    classify_media_category,
    extract_local_photo_info,
    is_ignored_filename,
    parse_filename_date,
    parse_timestamp,
)
from locallens.models import IPhoneHealth, MediaCategory, SourceKind, SourceMediaItem

BRIDGE_DIR = Path(__file__).parent / "bridge"
BRIDGE_SWIFT = BRIDGE_DIR / "ios_bridge.swift"
BRIDGE_BIN = BRIDGE_DIR / "locallens-ios-bridge"
USBMUXD_SOCKET = Path("/var/run/usbmuxd")

# 15% free storage threshold below which iOS swap/cache contention causes noticeable lag
IOS_HEALTHY_FREE_PCT = 15.0


class MediaSourceProvider(Protocol):
    """Uniform interface for reading/cleaning media from a USB iPhone or local folder."""

    source_kind: SourceKind
    label: str

    def list_media(self) -> list[SourceMediaItem]:
        """Return all photos, videos, and Live Photos on the source."""

    def fetch_to_temp(
        self,
        item: SourceMediaItem,
        temp_dest: Path,
        *,
        on_chunk: Callable[[int], None] | None = None,
    ) -> str | None:
        """Stream ``item`` into ``temp_dest``, invoking ``on_chunk`` per chunk.

        May return the single-pass SHA-256 hex digest computed during streaming.
        """

    def move_to_recently_deleted(self, item_ids: list[str]) -> tuple[int, int]:
        """Request moving verified ``item_ids`` to Recently Deleted. Returns ``(moved, failed)``."""


def ensure_swift_bridge_compiled() -> Path | None:
    """Compile ``ios_bridge.swift`` with ``/usr/bin/swiftc`` if missing or outdated."""
    if BRIDGE_BIN.exists() and (
        not BRIDGE_SWIFT.exists() or BRIDGE_BIN.stat().st_mtime >= BRIDGE_SWIFT.stat().st_mtime
    ):
        return BRIDGE_BIN

    swiftc = Path("/usr/bin/swiftc")
    if not swiftc.exists() or not BRIDGE_SWIFT.exists():
        return None

    try:
        proc = subprocess.run(
            [
                str(swiftc),
                "-O",
                "-framework",
                "Foundation",
                "-framework",
                "ImageCaptureCore",
                str(BRIDGE_SWIFT),
                "-o",
                str(BRIDGE_BIN),
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=60.0,
        )
        return BRIDGE_BIN if proc.returncode == 0 and BRIDGE_BIN.exists() else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def check_usbmuxd_devices(sock_path: Path = USBMUXD_SOCKET) -> list[dict[str, Any]]:
    """Query Apple's native ``/var/run/usbmuxd`` socket for USB-connected iOS devices."""
    if not sock_path.exists():
        return []
    payload = plistlib.dumps(
        {
            "MessageType": "ListDevices",
            "ClientVersionString": "locallens-2.0",
            "ProgName": "LocalLens",
        },
        fmt=plistlib.FMT_XML,
    )
    header = struct.pack("<IIII", 16 + len(payload), 1, 8, 1)
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(1.0)
            client.connect(str(sock_path))
            client.sendall(header + payload)
            resp_header = client.recv(16)
            if len(resp_header) < 16:
                return []
            total_len, _, _, _ = struct.unpack("<IIII", resp_header)
            body = b""
            remaining = total_len - 16
            while len(body) < remaining:
                chunk = client.recv(min(65536, remaining - len(body)))
                if not chunk:
                    break
                body += chunk
            parsed = plistlib.loads(body)
    except OSError:
        return []

    raw_list = parsed.get("DeviceList", [])
    usb_devices: list[dict[str, Any]] = []
    for entry in raw_list:
        props = entry.get("Properties", {})
        if props.get("ConnectionType") == "USB":
            usb_devices.append(props)
    return usb_devices


def _run_bridge_json(args: list[str], timeout: float = 15.0) -> Any | None:
    """Invoke ``locallens-ios-bridge`` and decode its JSON stdout."""
    binary = ensure_swift_bridge_compiled()
    if binary is None:
        return None
    try:
        proc = subprocess.run(
            [str(binary), *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return None
        return json.loads(proc.stdout)
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return None


def _build_speed_diagnosis(
    connected: bool,
    locked: bool,
    free_pct: float | None,
    battery_health_pct: int | None,
) -> tuple[bool, str, tuple[str, ...]]:
    """Compute iPhone slowdown diagnosis and actionable optimization tips."""
    if not connected:
        return (
            False,
            "Waiting for USB iPhone (or use Local/Demo Mode)",
            (
                "Connect your iPhone via USB-C cable, unlock it, and tap 'Trust This Computer'.",
                "Keeping at least 15% (~38 GB on a 256 GB iPhone) free prevents iOS swap lag.",
            ),
        )
    if locked:
        return (
            False,
            "iPhone Locked / Trust Required",
            ("Unlock your iPhone screen and tap 'Trust' on the prompt, then click Refresh.",),
        )

    tips: list[str] = []
    choked = False
    if free_pct is not None and free_pct < IOS_HEALTHY_FREE_PCT:
        choked = True
        tips.append(
            f"Only {free_pct:.1f}% storage is free — below 15%, iOS runs out of fast swap/cache "
            "headroom, causing app reloads, camera lag, and keyboard stutter."
        )
    else:
        tips.append(
            "Offload large 4K videos and older years to your Pen Drive to keep >15% free headroom."
        )

    if battery_health_pct is not None and battery_health_pct < 80:
        tips.append(
            f"Battery maximum capacity is {battery_health_pct}% (<80%), which can trigger iOS "
            "peak CPU throttling."
        )
    tips.append(
        "After moving verified photos to 'Recently Deleted', tap Delete All in iPhone Photos "
        "-> Recently Deleted and restart once to rebuild Spotlight cache."
    )
    status = "Storage Choked — Slowdown Active" if choked else "Ready for USB Rescue"
    return choked, status, tuple(tips)


def _probe_pymobiledevice3() -> dict[str, Any]:
    """Query live iPhone name, iOS version, real disk capacity, and battery via usbmuxd."""

    async def _run() -> dict[str, Any]:
        from pymobiledevice3.lockdown import create_using_usbmux

        ld: Any = await create_using_usbmux(autopair=True, pair_timeout=2.5)
        try:
            name = await ld.get_value(key="DeviceName")
            product_type = await ld.get_value(key="ProductType")
            ios_ver = await ld.get_value(key="ProductVersion")
            serial = await ld.get_value(key="UniqueDeviceID")
            disk = await ld.get_value(domain="com.apple.disk_usage")
            batt = await ld.get_value(domain="com.apple.mobile.battery")
        finally:
            await ld.close()

        disk_dict = disk if isinstance(disk, dict) else {}
        batt_dict = batt if isinstance(batt, dict) else {}

        total_bytes = disk_dict.get("TotalDataCapacity") or disk_dict.get("TotalDiskCapacity")
        free_bytes = disk_dict.get("AmountDataAvailable") or disk_dict.get("TotalDataAvailable")
        batt_level = batt_dict.get("BatteryCurrentCapacity")

        return {
            "paired": True,
            "name": str(name) if name else None,
            "model": f"{product_type} • iOS {ios_ver}" if product_type and ios_ver else None,
            "serial": str(serial) if serial else None,
            "total_bytes": int(total_bytes) if isinstance(total_bytes, int) else None,
            "free_bytes": int(free_bytes) if isinstance(free_bytes, int) else None,
            "battery_level": int(batt_level) if isinstance(batt_level, int) else None,
        }

    try:
        return asyncio.run(_run())
    except Exception as exc:
        return {"paired": False, "error": f"{type(exc).__name__}: {exc}"}


def _list_dcim_via_afc() -> list[SourceMediaItem]:
    """Fallback: list /DCIM photos & videos directly over Apple usbmuxd AFC."""

    async def _run() -> list[tuple[str, str, int, datetime]]:
        from pymobiledevice3.lockdown import create_using_usbmux
        from pymobiledevice3.services.afc import AfcService

        ld: Any = await create_using_usbmux(autopair=True, pair_timeout=3.0)
        afc = AfcService(ld)
        found: list[tuple[str, str, int, datetime]] = []
        try:
            await afc.connect()
            if not await afc.exists("/DCIM"):
                return []
            subfolders = await afc.listdir("/DCIM")
            for sub in sorted(subfolders):
                if sub.startswith("."):
                    continue
                sub_path = f"/DCIM/{sub}"
                if not await afc.isdir(sub_path):
                    continue
                for fname in sorted(await afc.listdir(sub_path)):
                    if fname.startswith(".") or is_ignored_filename(fname):
                        continue
                    if base_media_kind(fname) is None:
                        continue
                    full_afc = f"{sub_path}/{fname}"
                    st = await afc.stat(full_afc)
                    size_b = int(st.get("st_size", 0))
                    mtime_raw = st.get("st_mtime")
                    if isinstance(mtime_raw, datetime):
                        dt = (
                            mtime_raw.replace(tzinfo=UTC)
                            if mtime_raw.tzinfo is None
                            else mtime_raw.astimezone(UTC)
                        )
                    else:
                        dt = datetime.now(tz=UTC)
                    found.append((full_afc, fname, size_b, dt))
        finally:
            await afc.close()
            await ld.close()
        return found

    try:
        raw_rows = asyncio.run(_run())
    except Exception:
        return []

    photo_stems = {
        Path(fname).stem.upper() for _, fname, _, _ in raw_rows if base_media_kind(fname) == "photo"
    }
    items: list[SourceMediaItem] = []
    for afc_path, fname, size_b, dt in raw_rows:
        cat = classify_media_category(fname, size_b, None, photo_stems)
        if cat is None:
            continue
        fn_dt = parse_filename_date(fname)
        captured = fn_dt if fn_dt is not None else dt
        items.append(
            SourceMediaItem(
                item_id=f"afc:{afc_path}",
                name=fname,
                size_bytes=size_b,
                captured_at=captured,
                date_source="filename" if fn_dt is not None else "iphone_afc",
                category=cat,
            )
        )
    return items


AFC_STREAM_CHUNK_BYTES = 4 * 1024 * 1024  # 4 MiB streaming chunks (low RAM for 4K .MOVs)
AFC_IO_TIMEOUT_SECONDS = 30.0


class _PersistentAfcClient:
    """Thread-local USB lockdown + AFC client with 30s timeouts and single-pass SHA-256."""

    def __init__(self) -> None:
        self._tls = threading.local()

    def _ensure_loop(self) -> asyncio.AbstractEventLoop:
        loop: asyncio.AbstractEventLoop | None = getattr(self._tls, "loop", None)
        if loop is None or loop.is_closed():
            loop = asyncio.new_event_loop()
            self._tls.loop = loop
        return loop

    async def _connect(self) -> Any:
        from pymobiledevice3.lockdown import create_using_usbmux
        from pymobiledevice3.services.afc import AfcService

        afc = getattr(self._tls, "afc", None)
        ld = getattr(self._tls, "ld", None)
        if afc is not None and ld is not None:
            return afc
        new_ld: Any = await asyncio.wait_for(
            create_using_usbmux(autopair=True, pair_timeout=5.0),
            timeout=AFC_IO_TIMEOUT_SECONDS,
        )
        new_afc: Any = AfcService(new_ld)
        await asyncio.wait_for(new_afc.connect(), timeout=AFC_IO_TIMEOUT_SECONDS)
        self._tls.ld = new_ld
        self._tls.afc = new_afc
        return new_afc

    async def _reset(self) -> None:
        afc = getattr(self._tls, "afc", None)
        if afc is not None:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(afc.close(), timeout=3.0)
            self._tls.afc = None
        ld = getattr(self._tls, "ld", None)
        if ld is not None:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(ld.close(), timeout=3.0)
            self._tls.ld = None

    async def _stream_once(
        self,
        afc_path: str,
        temp_dest: Path,
        on_chunk: Callable[[int], None] | None = None,
    ) -> str:
        afc = await self._connect()
        resolved = await asyncio.wait_for(
            afc.resolve_path(afc_path), timeout=AFC_IO_TIMEOUT_SECONDS
        )
        info = await asyncio.wait_for(afc.stat(resolved), timeout=AFC_IO_TIMEOUT_SECONDS)
        remaining = int(info["st_size"])
        temp_dest.parent.mkdir(parents=True, exist_ok=True)
        handle = await asyncio.wait_for(afc.fopen(resolved, "r"), timeout=AFC_IO_TIMEOUT_SECONDS)
        if not handle:
            raise OSError(f"Failed to open iPhone file: {afc_path}")
        digest = hashlib.sha256()
        try:
            with temp_dest.open("wb") as out:
                while remaining > 0:
                    to_read = min(AFC_STREAM_CHUNK_BYTES, remaining)
                    chunk: bytes = await asyncio.wait_for(
                        afc.fread(handle, to_read),
                        timeout=AFC_IO_TIMEOUT_SECONDS,
                    )
                    if not chunk:
                        break
                    out.write(chunk)
                    digest.update(chunk)
                    remaining -= len(chunk)
                    if on_chunk is not None:
                        on_chunk(len(chunk))
                out.flush()
        finally:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(afc.fclose(handle), timeout=5.0)
        return digest.hexdigest()

    def pull_streaming(
        self,
        afc_path: str,
        temp_dest: Path,
        on_chunk: Callable[[int], None] | None = None,
    ) -> str:
        """Stream ``afc_path`` in 4 MiB chunks with 30s timeout, single-pass SHA-256, and retry."""
        loop = self._ensure_loop()
        try:
            return loop.run_until_complete(self._stream_once(afc_path, temp_dest, on_chunk))
        except Exception:
            with contextlib.suppress(Exception):
                loop.run_until_complete(self._reset())
            temp_dest.unlink(missing_ok=True)
            return loop.run_until_complete(self._stream_once(afc_path, temp_dest, on_chunk))


_SHARED_AFC = _PersistentAfcClient()


def _pull_afc_file(
    afc_path: str,
    temp_dest: Path,
    on_chunk: Callable[[int], None] | None = None,
) -> str:
    """Stream a single file from iPhone /DCIM via persistent AFC directly into ``temp_dest``."""
    return _SHARED_AFC.pull_streaming(afc_path, temp_dest, on_chunk=on_chunk)


def probe_iphone_health(
    *,
    assumed_capacity_gb: int = 256,
    simulated_used_bytes: int | None = None,
    demo_active: bool = False,
) -> IPhoneHealth:
    """Read live USB iPhone health & storage telemetry (or demo telemetry when enabled)."""
    mac_total, mac_free = get_macbook_disk_usage()

    if demo_active:
        total_b = assumed_capacity_gb * (1024**3)
        used_b = simulated_used_bytes if simulated_used_bytes is not None else int(total_b * 0.93)
        free_b = max(0, total_b - used_b)
        free_pct = round((free_b / total_b) * 100, 1)
        choked, status, tips = _build_speed_diagnosis(True, False, free_pct, 96)
        return IPhoneHealth(
            connected=True,
            usb_mux_detected=True,
            name="iPhone 16 (Demo Simulator)",
            model=f"iPhone 16 • {assumed_capacity_gb} GB",
            serial="DEMO-IPHONE16-256",
            locked_or_untrusted=False,
            icloud_photos_enabled=False,
            battery_level=84,
            battery_cycle_count=142,
            battery_health_pct=96,
            total_bytes=total_b,
            free_bytes=free_b,
            used_bytes=used_b,
            free_pct=free_pct,
            is_storage_choked=choked,
            speed_status=status,
            speed_tips=tips,
            macbook_total_bytes=mac_total,
            macbook_free_bytes=mac_free,
        )

    mux_devices = check_usbmuxd_devices()
    status_json = _run_bridge_json(["status"], timeout=3.5) or {}
    bridge_connected = bool(status_json.get("connected"))
    usb_present = bridge_connected or len(mux_devices) > 0

    if not usb_present:
        choked, status, tips = _build_speed_diagnosis(False, False, None, None)
        return IPhoneHealth(
            connected=False,
            usb_mux_detected=False,
            name="No iPhone Connected",
            model="Connect via USB-C",
            serial=None,
            locked_or_untrusted=False,
            icloud_photos_enabled=False,
            battery_level=None,
            battery_cycle_count=None,
            battery_health_pct=None,
            total_bytes=None,
            free_bytes=None,
            used_bytes=None,
            free_pct=None,
            is_storage_choked=choked,
            speed_status=status,
            speed_tips=tips,
            macbook_total_bytes=mac_total,
            macbook_free_bytes=mac_free,
        )

    pmd = _probe_pymobiledevice3() if mux_devices else {"paired": False}
    pmd_paired = bool(pmd.get("paired"))
    is_connected = bridge_connected or pmd_paired
    locked = (bool(status_json.get("lockedOrUntrusted")) and not pmd_paired) or not is_connected

    name = str(pmd.get("name") or status_json.get("name") or "USB iPhone")
    kind = str(
        pmd.get("model")
        or f"{status_json.get('productKind') or 'iPhone'} • {assumed_capacity_gb} GB"
    )
    serial = (
        pmd.get("serial")
        or status_json.get("serialNumber")
        or (mux_devices[0].get("SerialNumber") if mux_devices else None)
    )
    batt_val = pmd.get("battery_level")
    if batt_val is None:
        batt_val = status_json.get("batteryLevel")
    battery_level = int(batt_val) if isinstance(batt_val, int) else None
    icloud_on = bool(status_json.get("iCloudPhotosEnabled"))

    pmd_total = pmd.get("total_bytes")
    pmd_free = pmd.get("free_bytes")
    total_b = int(pmd_total) if isinstance(pmd_total, int) else assumed_capacity_gb * (1024**3)
    real_free_b: int | None = int(pmd_free) if isinstance(pmd_free, int) else None
    if real_free_b is None and simulated_used_bytes is not None and simulated_used_bytes <= total_b:
        real_free_b = total_b - simulated_used_bytes
    real_used_b: int | None = (
        (total_b - real_free_b) if real_free_b is not None else simulated_used_bytes
    )
    real_free_pct: float | None = (
        round((real_free_b / total_b) * 100, 1) if real_free_b is not None and total_b > 0 else None
    )
    choked, status, tips = _build_speed_diagnosis(True, locked, real_free_pct, None)
    pmd_err = pmd.get("error")
    if locked and isinstance(pmd_err, str) and "UserDeniedPairingError" in pmd_err:
        status = "Tap 'Trust This Computer' on your iPhone (unplug & replug USB)"

    return IPhoneHealth(
        connected=is_connected,
        usb_mux_detected=len(mux_devices) > 0,
        name=name,
        model=kind,
        serial=str(serial) if serial else None,
        locked_or_untrusted=locked,
        icloud_photos_enabled=icloud_on,
        battery_level=battery_level,
        battery_cycle_count=None,
        battery_health_pct=None,
        total_bytes=total_b,
        free_bytes=real_free_b,
        used_bytes=real_used_b,
        free_pct=real_free_pct,
        is_storage_choked=choked,
        speed_status=status,
        speed_tips=tips,
        macbook_total_bytes=mac_total,
        macbook_free_bytes=mac_free,
    )


class USBIPhoneProvider:
    """Streams media from and requests cleanup on a physical USB-connected iPhone."""

    source_kind = SourceKind.IPHONE_USB

    def __init__(self, label: str = "USB iPhone") -> None:
        self.label = label

    def list_media(self) -> list[SourceMediaItem]:
        raw_items = _run_bridge_json(["list"], timeout=12.0)
        if not isinstance(raw_items, list) or len(raw_items) == 0:
            return _list_dcim_via_afc()

        photo_stems: set[str] = {
            Path(str(entry.get("name", ""))).stem.upper()
            for entry in raw_items
            if isinstance(entry, dict) and base_media_kind(str(entry.get("name", ""))) == "photo"
        }

        items: list[SourceMediaItem] = []
        for entry in raw_items:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name") or "")
            size_bytes = int(entry.get("sizeBytes") or 0)
            duration = float(entry.get("durationSeconds") or 0.0) or None
            category = classify_media_category(name, size_bytes, duration, photo_stems)
            if category is None:
                continue

            iso_dt = parse_timestamp(entry.get("createdAtISO"))
            if iso_dt is not None:
                captured_at = iso_dt
                date_source = "iphone_metadata"
            else:
                fn_dt = parse_filename_date(name)
                captured_at = fn_dt if fn_dt is not None else datetime.now(tz=UTC)
                date_source = "filename" if fn_dt is not None else "fallback"

            raw_w = int(entry.get("width") or 0)
            raw_h = int(entry.get("height") or 0)
            width: int | None = raw_w if raw_w > 0 else None
            height: int | None = raw_h if raw_h > 0 else None
            items.append(
                SourceMediaItem(
                    item_id=str(entry["itemId"]),
                    name=name,
                    size_bytes=size_bytes,
                    captured_at=captured_at,
                    date_source=date_source,
                    category=category,
                    width=width,
                    height=height,
                    duration_seconds=duration,
                    local_path=None,
                )
            )
        return items

    def fetch_to_temp(
        self,
        item: SourceMediaItem,
        temp_dest: Path,
        *,
        on_chunk: Callable[[int], None] | None = None,
    ) -> str | None:
        if item.item_id.startswith("afc:"):
            return _pull_afc_file(item.item_id[4:], temp_dest, on_chunk=on_chunk)
        binary = ensure_swift_bridge_compiled()
        if binary is None:
            raise RuntimeError("Apple ImageCaptureCore Swift bridge is unavailable")
        temp_dest.parent.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(
            [str(binary), "download", item.item_id, str(temp_dest.parent), temp_dest.name],
            capture_output=True,
            text=True,
            check=False,
            timeout=360.0,
        )
        if proc.returncode != 0 or not temp_dest.exists():
            msg = proc.stderr.strip() or "USB download failed"
            raise OSError(f"Failed downloading {item.name} from iPhone: {msg}")
        if on_chunk is not None:
            on_chunk(temp_dest.stat().st_size)
        return None

    def move_to_recently_deleted(self, item_ids: list[str]) -> tuple[int, int]:
        if not item_ids:
            return 0, 0
        binary = ensure_swift_bridge_compiled()
        if binary is None:
            raise RuntimeError("Apple ImageCaptureCore Swift bridge is unavailable")

        total_deleted = 0
        total_failed = 0
        # Normalize AFC item IDs ("afc:/DCIM/100APPLE/IMG_0565.JPG") -> bare filename for bridge
        normalized: list[str] = [Path(i[4:]).name if i.startswith("afc:") else i for i in item_ids]
        # Batch in chunks of 100 to avoid long CLI arg vectors
        for idx in range(0, len(normalized), 100):
            batch = normalized[idx : idx + 100]
            proc = subprocess.run(
                [str(binary), "delete", *batch],
                capture_output=True,
                text=True,
                check=False,
                timeout=150.0,
            )
            if proc.returncode != 0:
                total_failed += len(batch)
                continue
            try:
                res = json.loads(proc.stdout)
                total_deleted += int(res.get("deleted", 0))
                total_failed += int(res.get("failed", 0))
            except json.JSONDecodeError:
                total_failed += len(batch)
        return total_deleted, total_failed


class LocalFolderProvider:
    """Reads media from any Mac folder (or synthetic iPhone 16 demo sandbox)."""

    source_kind = SourceKind.LOCAL_FOLDER

    def __init__(self, root_dir: Path, *, allow_demo_recently_deleted: bool = False) -> None:
        self.root_dir = root_dir.expanduser().resolve()
        self.allow_demo_recently_deleted = allow_demo_recently_deleted
        self.label = f"Folder: {self.root_dir.name}"

    def list_media(self) -> list[SourceMediaItem]:
        if not self.root_dir.exists() or not self.root_dir.is_dir():
            raise FileNotFoundError(f"Source directory not found: {self.root_dir}")

        discovered_paths: list[Path] = []
        for cur_root, dirs, files in os.walk(self.root_dir, followlinks=False):
            dirs[:] = sorted(
                d
                for d in dirs
                if d
                not in {
                    ".locallens",
                    ".RecentlyDeleted",
                    "LocalLens_Archive",
                    "FreeMyiPhone_Archive",
                }
            )
            root_p = Path(cur_root)
            for fname in sorted(files):
                if is_ignored_filename(fname):
                    continue
                fp = root_p / fname
                if fp.is_symlink() or not fp.is_file():
                    continue
                if base_media_kind(fname) is not None:
                    discovered_paths.append(fp)

        photo_stems: set[str] = {
            p.stem.upper() for p in discovered_paths if base_media_kind(p.name) == "photo"
        }

        raw_built: list[SourceMediaItem] = []
        photo_dates_by_stem: dict[str, datetime] = {}

        for fp in discovered_paths:
            size_b = fp.stat().st_size
            category = classify_media_category(fp.name, size_b, None, photo_stems)
            if category is None:
                continue

            captured_at: datetime | None = None
            date_source = "filesystem"
            width: int | None = None
            height: int | None = None

            if category is MediaCategory.PHOTOS:
                exif_dt, width, height = extract_local_photo_info(fp)
                if exif_dt is not None:
                    captured_at = exif_dt
                    date_source = "exif_original"

            if captured_at is None:
                fn_dt = parse_filename_date(fp.name)
                if fn_dt is not None:
                    captured_at = fn_dt
                    date_source = "filename"
                else:
                    st = fp.stat()
                    birth = getattr(st, "st_birthtime", None)
                    ts = (
                        birth
                        if isinstance(birth, int | float) and 0 < birth < st.st_mtime
                        else st.st_mtime
                    )
                    captured_at = datetime.fromtimestamp(ts, tz=UTC)
                    date_source = "filesystem"

            if category is MediaCategory.PHOTOS:
                photo_dates_by_stem[fp.stem.upper()] = captured_at

            rel_id = str(fp.relative_to(self.root_dir))
            raw_built.append(
                SourceMediaItem(
                    item_id=rel_id,
                    name=fp.name,
                    size_bytes=size_b,
                    captured_at=captured_at,
                    date_source=date_source,
                    category=category,
                    width=width,
                    height=height,
                    local_path=fp,
                )
            )

        # Keep Live Photo .MOV companions paired on the exact same capture day as their photo
        items: list[SourceMediaItem] = []
        for item in raw_built:
            stem_key = Path(item.name).stem.upper()
            if (
                item.category is MediaCategory.LIVE_PHOTOS
                and item.date_source == "filesystem"
                and stem_key in photo_dates_by_stem
            ):
                items.append(
                    SourceMediaItem(
                        item_id=item.item_id,
                        name=item.name,
                        size_bytes=item.size_bytes,
                        captured_at=photo_dates_by_stem[stem_key],
                        date_source="paired_live_photo",
                        category=item.category,
                        width=item.width,
                        height=item.height,
                        local_path=item.local_path,
                    )
                )
            else:
                items.append(item)
        return items

    def fetch_to_temp(
        self,
        item: SourceMediaItem,
        temp_dest: Path,
        *,
        on_chunk: Callable[[int], None] | None = None,
    ) -> str | None:
        src = item.local_path if item.local_path is not None else (self.root_dir / item.item_id)
        temp_dest.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        with src.open("rb") as inp, temp_dest.open("wb") as out:
            while chunk := inp.read(AFC_STREAM_CHUNK_BYTES):
                out.write(chunk)
                digest.update(chunk)
                if on_chunk is not None:
                    on_chunk(len(chunk))
            out.flush()
        return digest.hexdigest()

    def move_to_recently_deleted(self, item_ids: list[str]) -> tuple[int, int]:
        if not self.allow_demo_recently_deleted:
            return 0, len(item_ids)
        trash_dir = self.root_dir / ".RecentlyDeleted"
        trash_dir.mkdir(parents=True, exist_ok=True)
        moved = 0
        failed = 0
        for rel_id in item_ids:
            src = (self.root_dir / rel_id).resolve()
            if self.root_dir not in src.parents or not src.exists():
                failed += 1
                continue
            target = trash_dir / src.name
            idx = 1
            while target.exists():
                target = trash_dir / f"{src.stem}_{idx}{src.suffix}"
                idx += 1
            src.rename(target)
            moved += 1
        return moved, failed


def create_demo_iphone_sandbox(sandbox_dir: Path) -> Path:
    """Create a realistic miniature iPhone 16 DCIM sandbox (Photos, 4K Videos, Live Photos)."""
    dcim = sandbox_dir / "100APPLE"
    dcim.mkdir(parents=True, exist_ok=True)

    def write_exif_jpg(path: Path, rgb: tuple[int, int, int], exif_dt: str) -> None:
        img = Image.new("RGB", (96, 72), color=rgb)
        exif = Image.Exif()
        exif[271] = "Apple"
        exif[272] = "iPhone 16"
        exif[36867] = exif_dt
        img.save(path, format="JPEG", quality=82, exif=exif.tobytes())

    # 2023 & 2024 & 2025 & 2026 photos + Live Photo pairs + large MOV clips
    write_exif_jpg(dcim / "IMG_1042.JPG", (56, 189, 248), "2023:08:19 16:20:00")
    write_exif_jpg(dcim / "IMG_2105.JPG", (52, 211, 153), "2024:05:12 10:15:30")
    # Live Photo pair: IMG_2105.JPG + short IMG_2105.MOV
    (dcim / "IMG_2105.MOV").write_bytes(
        b"\x00\x00\x00\x14ftypqt  \x00\x00\x02\x00qt  liveclip-2105"
    )

    write_exif_jpg(dcim / "IMG_3310.JPG", (167, 139, 250), "2025:11:03 19:45:10")
    (dcim / "IMG_3310.MOV").write_bytes(
        b"\x00\x00\x00\x14ftypqt  \x00\x00\x02\x00qt  liveclip-3310"
    )

    write_exif_jpg(dcim / "IMG_4012.JPG", (251, 146, 60), "2026:02:14 13:05:00")

    # Standalone 4K-style MOV videos (not paired with any photo stem -> routed to Videos/)
    (dcim / "IMG_20240921_183000.MOV").write_bytes(
        b"\x00\x00\x00\x14ftypqt  \x00\x00\x02\x00qt  " + (b"4K-VIDEO-2024-" * 800)
    )
    (dcim / "IMG_20251225_201500.MOV").write_bytes(
        b"\x00\x00\x00\x14ftypqt  \x00\x00\x02\x00qt  " + (b"4K-VIDEO-2025-" * 1200)
    )
    return sandbox_dir
