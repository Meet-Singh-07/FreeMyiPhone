# Product Requirements Document (PRD) — FreeMyiPhone (`v3.0.0` As-Built)

**Product Name**: FreeMyiPhone — Offline iPhone → USB 3.2 Pen Drive / MacBook Storage Rescue  
**Repository**: https://github.com/Meet-Singh-07/FreeMyiPhone  
**License**: MIT  
**Platforms**: macOS (Apple Silicon & Intel) + iOS (iPhone via USB-C / Lightning) + Static Cloud Demo (Vercel)  
**Privacy Guarantee**: 100% Offline locally (`127.0.0.1`), Zero Cloud Uploads, Zero External CDNs  

---

## 1. Problem Statement & Core Goal

When an iPhone (e.g., **256 GB iPhone 16**) drops below **15% free storage (~38 GB)**, iOS lacks headroom for virtual memory swap and system caches, causing noticeable UI lag, app reloads, and camera stutter. Existing solutions force users to either pay for cloud storage, dump 100+ GB onto their MacBook SSD first (choking the laptop too), or manage messy folders where camera photos, screenshots, 4K videos, and 2-second Live Photo `.MOV` clips are mixed together.

### Product Goal
Provide a 1-click, 100% offline **iPhone + MacBook + USB Pen Drive** rescue suite that:
1. Diagnoses iPhone storage pressure, battery, and USB Pen Drive readiness (`ExFAT` vs `FAT32`).
2. Analyzes and previews the iPhone media library across **5 clean daily buckets**.
3. Streams files in **4 MiB chunks** directly onto a USB Pen Drive (or MacBook folder) with **single-pass SHA-256 verification** and **crash-safe resume**.
4. Protects originals strictly and guides safe post-backup cleanup via iPhone **Recently Deleted**.

---

## 2. Implemented Features & Requirements

### 2.1 Plug-and-Play Device Detection & Health Diagnostics
- **iPhone USB Discovery (`src/locallens/ios_device.py`)**:
  - Queries Apple's native `/var/run/usbmuxd` socket (`check_usbmuxd_devices()`).
  - Connects via `pymobiledevice3` (`_probe_pymobiledevice3()`) to read live `DeviceName`, `ProductType`, iOS `ProductVersion`, `UniqueDeviceID`, real `com.apple.disk_usage` (`TotalDataCapacity`, `AmountDataAvailable`), and `com.apple.mobile.battery` (`BatteryCurrentCapacity`).
  - **Storage-Choke Diagnosis**: Flags `is_storage_choked = True` when free storage is `< 15.0%` (`IOS_HEALTHY_FREE_PCT`) and surfaces MacBook free SSD space (`get_macbook_disk_usage()`).
  - **3 Source Modes**: `USB iPhone`, `Demo 16` (built-in synthetic iPhone 16 DCIM sandbox), and `Folder` (`LocalFolderProvider` for any local directory).
- **Pen Drive & Destination Manager (`src/locallens/drives.py`)**:
  - Auto-detects mounted external drives under `/Volumes` (`list_external_drives()`), inspecting filesystem type via `/usr/sbin/diskutil info -plist`.
  - **`FAT32` >4 GB Guard**: Flags `fat32_warning = True` when a Pen Drive is `FAT32`/`MS-DOS` so users know single 4K videos >4 GB require `ExFAT`.
  - **Write-Speed Benchmark**: Runs a non-destructive 4 MiB random-byte write + `os.fsync()` benchmark (`benchmark_drive_speed()`) to report real `MB/s` and calculate ETAs.
  - **MacBook Folder Option**: 1-click switch to `~/Pictures/FreeMyiPhone_Archive` (or any custom path).

### 2.2 5-Bucket Storage X-Ray, Live Preview & Fit-to-Drive Planner
- **5-Bucket Smart Classifier (`src/locallens/media_utils.py`)**:
  - `Photos` — Camera photos (`.HEIC`, `.JPG`, `.DNG`, RAW with camera EXIF).
  - `Screenshots` — iPhone screenshots (`.PNG` or `SCREENSHOT` in filename).
  - `Videos` — Real 4K/HD camera videos (`.MOV`).
  - `LivePhotos` — Short 2–3s `.MOV` companion clips paired with a same-stem photo (`<= 18 MB` or `<= 4.0s`).
  - `Downloads_Other` — WhatsApp, Safari, and social saves (`.MP4`, `.WEBP`, `.GIF`, `-WA` files, or non-EXIF `.JPG`/`.JPEG`).
- **4-Tier Capture Date Resolution**:
  1. EXIF `DateTimeOriginal` (Pillow EXIF reader on local photos)
  2. Filename date regex (`IMG_20240615_120000`, `YYYY-MM-DD`, `YYYYMMDD`)
  3. iPhone AFC / filesystem timestamp
  4. Paired Live Photo companion date alignment
- **Fit-to-Drive Capacity Planner (`src/locallens/xray.py`)**:
  - Reserves a 4% safety buffer (`DRIVE_SAFETY_RATIO = 0.96`) for filesystem overhead and `vault.db`.
  - Selection modes: `Auto-Fit` (oldest-first within budget), `All`, `Big Videos` (`>= 50 MB`), `Photos`, `Screenshots`, `Videos`, `Downloads`, `By Year`, and `By Day` (individual day checkboxes).
  - **Skip Toggles**: `Skip Screenshots`, `Skip Live Photo Clips`, `Skip Downloads/Other`.
- **Interactive Folder & Thumbnail Preview (`src/locallens/web.py`)**:
  - Expandable `Year → Month → Day → Category` tree with item counts, byte totals, and day checkboxes.
  - Paginated photo/video grid (`/api/preview/thumb`) using Pillow for JPEG/PNG, macOS `/usr/bin/sips` for `.HEIC` conversion, and offline SVG cards for videos/Live Photos, plus a click-to-zoom Lightbox.

### 2.3 High-Reliability USB Streaming, Daily Vault & Resume
- **Thread-Local Persistent USB Streaming (`_PersistentAfcClient`)**:
  - Uses `threading.local()` so background worker threads keep an isolated `asyncio` event loop and persistent `AfcService` session.
  - Streams in **4 MiB chunks** (`AFC_STREAM_CHUNK_BYTES`) with a **30-second `asyncio.wait_for` timeout** per connect/read and automatic session reset + retry on lock/drop.
  - Automatically spawns macOS `/usr/bin/caffeinate -i -w <pid>` during active transfers so the MacBook never sleeps mid-copy.
- **Precision Folder Hierarchy (`build_daily_media_path()`)**:
  - Supports 3 user-selectable folder depths inside `<Dest>/FreeMyiPhone_Archive/`:
    - `Y/M/D` *(default)*: `YYYY/YYYY-MM/YYYY-MM-DD/{Category}/<filename>`
    - `Y/M`: `YYYY/YYYY-MM/{Category}/<filename>`
    - `Day`: `YYYY-MM-DD/{Category}/<filename>`
  - Creates category subfolders lazily (zero empty directories).
- **Single-Pass SHA-256, Deduplication & Atomic Publish (`src/locallens/vault.py`)**:
  - Computes SHA-256 in memory on the fly as 4 MiB chunks stream into `.locallens/staging/.part.<uuid>_<name>`.
  - Deduplicates identical SHA-256 digests (`find_existing_by_sha256()`) and resolves name collisions deterministically (`_1`, `_2`, …).
  - Publishes via `os.link` + `unlink` on POSIX with a guarded `rename()` fallback for `ExFAT`/`FAT32`.
- **Portable SQLite Ledger (`<Archive>/.locallens/vault.db`, `src/locallens/db.py`)**:
  - `sessions` table tracks `session_id`, `started_at`, `finished_at`, `source_label`, `filter_mode`, `total_files`, `verified_files`, `status`.
  - `verified_files` table tracks `item_id` (PK), `session_id`, `source_name`, `category`, `captured_at`, `size_bytes`, `sha256`, `rel_dest_path`, `status`, `verified_at`, `cleaned_at`.
  - **Cable-Bump Resume**: `is_already_verified_on_disk()` checks both `vault.db` and physical file existence + byte size on disk, skipping completed files instantly.
  - **In-Place Drive Re-Sort (`resort_existing_archive()`)**: Moves existing files into `Screenshots/` or `Downloads_Other/` on the drive and updates `vault.db` without re-downloading.
  - **Full Disk Integrity Audit (`verify_vault_integrity()`)**: Re-reads and re-hashes every recorded file on disk to detect missing files or bit-rot.

### 2.4 Triple-Verified Safe Cleanup & Apple `ImageCaptureCore` Bridge
- **Swift 6 Native Bridge (`src/locallens/bridge/ios_bridge.swift`)**:
  - Compiled with `/usr/bin/swiftc` against `Foundation` and `ImageCaptureCore` (`status`, `list`, `download`, `delete`).
  - Matches AFC IDs (`afc:/DCIM/...`) by full ID, `name:size`, or bare filename when invoking `ICCameraDevice.requestDeleteFiles`.
- **Cleanup Safety Gate (`cleanup_verified_on_source()`)**:
  - Queries `vault.db` for `status = 'verified'`, verifies every file still exists on the mounted Pen Drive, re-computes its SHA-256 digest on disk, and only then requests moving those items to iPhone **Recently Deleted**.
  - Detects `iCloudPhotosEnabled` and requires explicit user confirmation (`confirm_icloud`) before proceeding.
  - Surfaces `verified_min_date` and `verified_max_date` in Card 5 so users can also clear verified ranges directly in iPhone Photos when iOS blocks USB deletion under iCloud Photos.

### 2.5 Apple Titanium Bento UI, Mutual-Exclusion Lock & Vercel Demo
- **Backend Concurrency & Performance (`src/locallens/web.py`)**:
  - FastAPI bound strictly to `127.0.0.1`.
  - `threading.Lock()` + `drive_busy_reason` returns `409 Conflict` to prevent overlapping `Offload`, `Check Drive`, `Re-Sort`, `Speed Test`, and `Cleanup` operations.
  - `/api/offload/status` serves purely from in-memory `TransferProgress` (`verified_bytes`, `speed_mbps`, `eta_seconds`, `recent_files`) while `running=True`, avoiding disk/SQLite polling lag.
- **Frontend (`src/locallens/static/index.html`)**:
  - Zero-CDN Apple Titanium Bento UI (`#F5F5F7` Light / `#000000` OLED Dark + `Auto` corner toggle), custom Ultramarine/Indigo `FreeMyiPhone` SVG squircle logo, spring animations, concentric rings, rotating spinners, and `(i)` floating popovers.
  - **Vercel Static Demo (`vercel.json`)**: Auto-detects static hosting when `/api/overview` is unavailable and runs an Interactive Cloud Demo simulating an iPhone 16 (256 GB) → SanDisk 128 GB USB 3.2 workflow.
- **CLI (`src/locallens/cli.py`)**:
  - Exposes `freemyiphone` (and `locallens`) with `serve`, `devices`, `xray`, `offload`, and `verify` commands via Typer + Rich.

---

## 3. Quality & Verification Standards

- **Static Analysis & Typing**: `ruff check .`, `ruff format --check .`, and `mypy src tests` (`strict = true`).
- **Automated Tests**: `tests/test_v2_suite.py` and `tests/test_v21_upgrades.py` covering FAT32/ExFAT detection, storage-choke thresholds, 5-bucket classification, Live Photo pairing, Fit-to-128GB slicing, skip toggles, day selection, daily folder layout, resume, bit-rot blocking cleanup, in-place re-sort, FastAPI `TestClient` routes, and Typer CLI commands.
- **CI/CD**: GitHub Actions (`.github/workflows/ci.yml`) running `ruff`, `mypy`, and `pytest` across Python 3.11, 3.12, and 3.13 on every push and PR.
