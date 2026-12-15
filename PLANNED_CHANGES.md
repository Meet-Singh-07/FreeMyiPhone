# Planned Changes & Next-Phase Roadmap — LocalLens (`v2.1`)

> **Status**: Planned & approved for discussion — **not yet implemented** (current 2025 Pen Drive transfer remains completely undisturbed).

---

## 1. 5-Bucket Smart Media Separation (Per Day)

Instead of grouping everything non-video into `Photos/`, each day folder will automatically separate media into **5 clean buckets** (creating only the subfolders that actually have files on that day):

```text
<Dest>/LocalLens_Archive/
└── YYYY/
    └── YYYY-MM/
        └── YYYY-MM-DD/
            ├── Photos/           # Real camera photos (.HEIC, .JPG, .DNG with camera EXIF)
            ├── Screenshots/      # iPhone screenshots (.PNG)
            ├── Videos/           # Real 4K/HD camera videos (.MOV)
            ├── LivePhotos/       # 2-second Live Photo companion .MOV clips
            └── Downloads_Other/  # WhatsApp, Safari, Instagram saves (.MP4, .WEBP, .GIF, non-EXIF .JPG/.PNG)
```

- **Storage X-Ray Bar**: Upgraded to a 5-segment color bar showing exact counts & GB for each bucket.
- **Zero-Loss Live Photos**: Clarifies in the UI that every Live Photo already has its 100% full-resolution `.HEIC` still inside `Photos/`—no lossy conversion needed.

---

## 2. Exclude / Skip Toggles (Before Offloading)

Add clean Apple Glass toggle chips on **Card 3 (Storage X-Ray & Fit-to-Drive)** so you can exclude clutter before copying:

- **`Skip Screenshots`** — Leave receipts, memes, and chat screenshots out of the backup.
- **`Skip Live Photo Clips`** — Keep every 100% full-quality `.HEIC` photo while skipping the 2-second `.MOV` motion clips (saves ~11.1 GB on your iPhone).
- **`Skip Downloads/Other`** — Skip WhatsApp/Safari/social-media forwards and only back up original camera memories.
- *(Optional)* **Export `.HEIC → .JPG` Compatibility Toggle** — Uses macOS `sips` if you ever want Windows-friendly copies alongside or instead of `.HEIC`.

*(Toggling any skip chip updates the selected item count, GB, Fit-to-Drive status, and Folder Preview live.)*

---

## 3. Day-Wise Checkboxes & Selectable Folder Depth

- **Checkboxes in `📁 Folder Preview`**:
  - Check or uncheck any **Year**, **Month**, or **Individual Day** (for example, selecting just a 4-day trip).
  - Card 3's selected count, GB, ETA, and **`Offload & Verify`** button immediately target only the checked days.
- **Folder Depth Selector**:
  - **`Year / Month / Day`** *(default)*: `2025/2025-10/2025-10-09/Photos/`
  - **`Year / Month`**: `2025/2025-10/Photos/`
  - **`Day Only`**: `2025-10-09/Photos/`

---

## 4. 1-Click In-Place Drive Re-Sort (For Your Already-Copied 2025 Archive)

- A new **"Re-Sort Existing Archive"** action in Card 4:
  - Scans files already verified on `HP USB20FD/LocalLens_Archive` (such as your completed 2025 backup).
  - Moves `.PNG` screenshots from `Photos/` → `Screenshots/` and non-EXIF downloads → `Downloads_Other/` directly on the Pen Drive, updating `vault.db` paths atomically.
  - **Zero re-downloading from your iPhone** and **zero loss of SHA-256 verification**.

---

## 5. Reliable `Recently Deleted` USB Cleanup Bridge

- Update `ios_bridge.swift` + `ios_device.py` so items scanned over Apple AFC (`afc:/DCIM/...`) match `ImageCaptureCore` by **`filename + fileSize`** when running **`Move Verified to Recently Deleted`**.
- Ensures all verified 2025 files move cleanly into your iPhone's **Photos → Recently Deleted** album in ~10–30 seconds.

---

## 6. UI Polish & Progress Accuracy Fixes (Found During Live Run)

1. **Lock `Offload & Verify` While Running**: Disable the blue **`Offload & Verify`** button whenever `running === true` so only **`■ Stop`** is active during a transfer.
2. **Dual Progress Display (Files + Bytes % & Live Speed/ETA)**:
   - Show both **file progress** (`3,066 / 3,310`) and **byte progress** (`18.5 GB / 22.2 GB • 83%`) so large 4K `.MOV` videos never make the ring look stuck at 90%.
   - Show live `MB/s` throughput and remaining time estimate.

---

## 7. Automated Tests & Documentation

- Add `pytest` unit and FastAPI `TestClient` tests covering:
  - 5-bucket classification (`Photos`, `Screenshots`, `Videos`, `LivePhotos`, `Downloads_Other`)
  - Skip toggles (`Skip Screenshots`, `Skip Live Photo Clips`, `Skip Downloads/Other`)
  - Day-wise checkbox selection & folder depth options
  - In-place drive re-sort + `vault.db` path consistency
  - `Offload & Verify` button lock state during active transfers
- Update `PRD.md`, `USER_MANUAL.md`, `ARCHITECTURE.md`, and `CHANGELOG.md` for `v2.1.0`.
