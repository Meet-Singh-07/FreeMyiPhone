# Product Requirements Document (PRD) — LocalLens iPhone Rescue (`v2.0`)

**Product Name**: LocalLens — Offline iPhone → Pen Drive / MacBook Rescue & Health Suite  
**Platform**: macOS (Apple Silicon & Intel) + iOS (iPhone via USB-C / Lightning)  
**Privacy Guarantee**: 100% Offline, Local-Only (`127.0.0.1`), Zero Cloud Uploads, Zero External CDNs  

---

## 1. Problem Statement & Core Goal

Modern iPhones (such as a **256 GB iPhone 16**) rapidly fill up with 4K `.MOV` videos, `.HEIC` photos, and 2-second Live Photo video clips. When free storage drops below **10–15% (~25–38 GB on a 256 GB phone)**, iOS becomes noticeably sluggish because it lacks headroom for virtual memory swap, system caches, and app updates.

Existing tools force users into painful trade-offs:
- **Cloud lock-in**: Paying monthly fees to upload private memories to remote servers.
- **Double-copy bottleneck**: Dumping 100+ GB onto the MacBook SSD first (choking the laptop too) before dragging scattered files onto a Pen Drive.
- **Capacity mismatch**: Trying to offload a **256 GB iPhone** onto a **128 GB Pen Drive** fails mid-copy without smart slicing.
- **Messy USB folders**: Raw `100APPLE/` dumps mix thousands of photos, real videos, and 2-second Live Photo `.MOV` clips together.
- **Fear of data loss**: Users are terrified to delete photos from their iPhone unless they have cryptographic proof that every single byte is safely stored on their Pen Drive.

### Primary Goal
Allow a user to **plug their iPhone and USB Pen Drive into their MacBook**, instantly inspect **iPhone Health + Storage X-Ray**, stream a **100% SHA-256 verified, neatly organized archive directly onto the Pen Drive (or MacBook)** without wasting MacBook storage, and **safely move verified items into the iPhone's "Recently Deleted" album** so the iPhone runs fast again.

---

## 2. Aligned Product Decisions (Questions & Answers)

| # | Product Question | Approved Decision |
| --- | --- | --- |
| **Q1** | **Destination Folder Hierarchy** | `<Dest>/LocalLens_Archive/YYYY/YYYY-MM/YYYY-MM-DD/{Photos \| Videos \| LivePhotos}/<filename>` — only non-empty subfolders are created per day so there is zero folder clutter, and 2-second Live Photo `.MOV` companions never pollute real `Videos/`. |
| **Q2** | **Visual Theme & Aesthetics** | **Apple Liquid Glass aesthetic** (frosted translucent cards, specular borders, SF Pro system typography, spring animations, minimal text with **`ⓘ` micro-popovers** on every metric/control) + **Auto / Light / Dark** toggle pill in the top-right corner. |
| **Q3** | **Destination Flexibility & Scope** | Fresh ground-up rebuild supporting **both** direct `iPhone → USB Pen Drive` (`/Volumes/...`) **and** `iPhone → MacBook Folder` (plus local/demo source mode for offline testing when no iPhone is plugged in). |
| **Q4** | **Post-Backup Cleanup Safety** | Strict **Triple-Verified Cleanup Gate**: only files proven to exist on the destination with matching size + verified **SHA-256** digest can be requested for deletion via Apple's native `ImageCaptureCore`, which sends them to iPhone **Recently Deleted** (30-day safety net) rather than permanently wiping without review. Includes an explicit **iCloud Photos** confirmation guard. |

---

## 3. Core Feature Specifications

### 3.1 Plug-and-Play USB Device & Drive Manager
- **iPhone USB Detection**:
  - Uses Apple's native macOS **`ImageCaptureCore.framework`** (compiled Swift helper `locallens-ios-bridge`) + Apple **`usbmuxd`** (`pymobiledevice3` / `system_profiler` diagnostics) to detect a USB-connected iPhone automatically once unlocked and trusted (*"Trust This Computer"*).
  - Also supports a **Local Folder / Simulator Source** so users can organize any folder on their Mac or preview the entire experience before plugging in their iPhone.
- **Pen Drive (`/Volumes`) & MacBook Destination Selector**:
  - Auto-lists removable/external volumes mounted under `/Volumes` with total GB, free GB, and filesystem format (`ExFAT`, `APFS`, `FAT32`, etc.).
  - **FAT32 4 GB Guard**: Warns immediately if a Pen Drive is formatted as `FAT32` (which cannot store 4K iPhone videos > 4 GB) and recommends `ExFAT`.
  - **Pen Drive Speed Benchmark**: Runs a non-destructive 16 MB write/read test to measure real `MB/s` throughput and compute accurate transfer ETAs.
  - **MacBook Folder Option**: 1-click toggle to archive directly to `~/Pictures/LocalLens_Archive` (or any custom MacBook path) when no Pen Drive is used.

### 3.2 iPhone Health, Battery & Performance X-Ray
- **Storage Pressure & Speed Score**:
  - Reads total capacity (e.g., 256 GB), used GB, and free GB.
  - Calculates the **15% Free-Space Performance Threshold**: explains clearly via animated ring + `ⓘ` popover why <15% free space causes iOS app reloads, keyboard lag, and camera stutter.
- **Battery Diagnostics** (via USB `usbmuxd` lockdown diagnostics when available):
  - Cycle count, maximum capacity %, charging state, and thermal status—highlighting if battery aging is causing iOS peak-performance throttling.
- **MacBook Health Pill**:
  - Shows MacBook SSD free GB and percentage so both devices stay healthy.
- **Complete Media History & Breakdown**:
  - Exact counts and GB split across **Photos**, **Videos**, and **Live Photo Clips**.
  - **Year-by-Year & Month Breakdown** bars (e.g., `2022`, `2023`, `2024`, `2025`, `2026`).
  - **Top Space Hoggers**: Lists the largest 4K `.MOV`/`.MP4` videos eating the most gigabytes.
  - **iCloud "Optimize iPhone Storage" & `iCloudPhotosEnabled` Detection**: Flags whether iCloud Photos is active on the connected iPhone.

### 3.3 Smart "Fit-to-128GB" Capacity Planner
Because a 256 GB iPhone can hold more media than a 128 GB Pen Drive (~115–119 GB usable), users can filter what to offload in one click while watching a live **"Selected GB vs. Pen Drive Free GB"** bar:
1. **Everything** *(auto-checked against free space)*
2. **Smart Auto-Fit** *(packs oldest-first or biggest-first up to 95% of Pen Drive free space so the drive never overflows)*
3. **Big Videos Only (> 50 MB / > 100 MB)** *(fastest way to free massive iPhone storage)*
4. **Filter by Year(s)** *(e.g., offload `2022` + `2023` + `2024` onto this Pen Drive)*

### 3.4 Direct Streaming Offload, Precision Folders & Triple Verification
- **Zero MacBook Middleman**: Streams each file directly from the iPhone over USB into a hidden temp file right on the Pen Drive (or chosen MacBook folder).
- **Precision Day & Media Folder Tree**:
  ```text
  <Destination>/LocalLens_Archive/
  ├── 2024/
  │   └── 2024-12/
  │       └── 2024-12-15/
  │           ├── Photos/
  │           ├── Videos/
  │           └── LivePhotos/
  └── .locallens/
      └── vault.db
  ```
  - **Live Photo Pairing Logic**: Detects `.MOV` clips that share the same base filename/capture timestamp as a companion `.HEIC`/`.JPG` photo and are short/small Live Photo clips (< 15 MB), routing them cleanly to `LivePhotos/` while real videos go to `Videos/`.
  - **No Empty Folders**: Subfolders (`Photos`, `Videos`, `LivePhotos`) are created on demand only when a file lands in them.
  - **Collision & Duplicate Safety**: Never overwrites. Identical SHA-256 files already in `vault.db` are skipped (instant **Incremental Sync** & **Cable-Bump Resume**); distinct files with the same name get `_1`, `_2` suffixes.
- **Triple Verification**:
  1. Destination file exists at final path.
  2. File byte size matches expected size.
  3. Full **SHA-256 hash** is computed by reading back from the Pen Drive and stored in `vault.db` with `status = 'verified'`.

### 3.5 Safe iPhone Cleanup (Move to "Recently Deleted")
- **Hard Safety Lock**: The cleanup action queries `vault.db` and **re-verifies on the spot** that every candidate file still exists on the mounted Pen Drive with matching byte size before sending a delete request to the iPhone.
- **Native Apple Deletion Protocol**: Invokes `ICCameraDevice.requestDeleteFiles` through `locallens-ios-bridge`, moving those exact verified assets into the iPhone's **Photos → Recently Deleted** album.
- **User Review & Final Reclaim**: Reminds the user to open **Photos → Utilities → Recently Deleted** on their iPhone, glance over the items for peace of mind, and tap **Delete All** whenever they want the storage freed immediately.

### 3.6 Apple Liquid Glass Web Dashboard
- **Aesthetic**: Translucent frosted-glass panels (`backdrop-filter: blur(28px) saturate(180%)`), soft ambient Apple mesh background, crisp SF Pro typography, segmented controls, animated SVG circular gauges, and smooth micro-interactions.
- **Minimalist Text + `ⓘ` Info Popovers**: Clean, breathable cards with zero clutter. Every section and metric features an **`ⓘ`** button revealing a glass popover with plain-English explanations.
- **Theme Switcher (Top-Right Corner)**: Segmented **`Auto` | `Light` | `Dark`** pill synced with `prefers-color-scheme` and persisted in `localStorage`.

---

## 4. Technical Architecture

| Component | Module / File | Technology |
| --- | --- | --- |
| **Apple USB Camera Bridge** | `src/locallens/bridge/ios_bridge.swift` → compiled binary | Swift 6 + macOS `ImageCaptureCore.framework` (PTP enumerate, stream download, `requestDeleteFiles`, `iCloudPhotosEnabled`) |
| **iPhone Health & USB Telemetry** | `src/locallens/ios_device.py` | `pymobiledevice3` (over `/var/run/usbmuxd`) + Swift bridge + local folder simulator adapter |
| **Pen Drive & Volume Inspector** | `src/locallens/drives.py` | `/Volumes` discovery, `os.statvfs`, `diskutil info -plist`, 16 MB write/read speed benchmark, `FAT32` detector |
| **X-Ray & Fit-to-Drive Planner** | `src/locallens/xray.py` | Storage breakdown, Live Photo pairing detector, year histogram, top space hogs, Fit-to-128GB slice calculator |
| **Vault Transfer & Verification** | `src/locallens/vault.py` & `src/locallens/db.py` | `YYYY/YYYY-MM/YYYY-MM-DD/{Photos,Videos,LivePhotos}` builder, temp-file stream, SHA-256 verification, SQLite `vault.db`, resume & cleanup gate |
| **Web API & Background Jobs** | `src/locallens/web.py` | FastAPI + Uvicorn (`127.0.0.1` only), live transfer progress endpoint, integrity check, cleanup endpoint |
| **Apple Glass Frontend** | `src/locallens/static/index.html` | Zero-CDN offline HTML5/CSS3/JS with Apple Liquid Glass design, SVG rings, `ⓘ` popovers, Auto/Light/Dark toggle |
| **CLI** | `src/locallens/cli.py` | Typer + Rich (`locallens serve`, `locallens devices`, `locallens xray`, `locallens offload`, `locallens verify`) |

---

## 5. Quality, Safety & Testing Standards

1. **Zero destructive defaults**: Transfers are copy-and-verify only; iPhone deletion is a separate, user-confirmed step strictly gated on verified `vault.db` records + live destination presence check.
2. **100% Offline**: No internet calls, no telemetry, no external fonts or scripts.
3. **Code Quality**: Full Python type annotations (`mypy --strict`), `ruff` linting & formatting, and comprehensive `pytest` unit/API/CLI tests using mock USB iPhone + mock Pen Drive fixtures so every edge case (128 GB overflow, FAT32 warning, Live Photo separation, cable-bump resume, verification failure blocking delete) is tested automatically.
