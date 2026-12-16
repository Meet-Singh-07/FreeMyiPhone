# FreeMyiPhone — Complete Project Documentation (`v3.0.0`)

**Repository**: https://github.com/Meet-Singh-07/FreeMyiPhone  
**License**: MIT  
**Platform**: macOS (Apple Silicon & Intel) + iPhone (USB-C / Lightning)  
**Privacy**: 100% Offline, Local-Only (`127.0.0.1`), Zero Cloud Uploads, Zero External CDNs  

---

## 1. Overview & Problem Solved

When an iPhone (e.g., **iPhone 16 256 GB**) drops below **15% free storage**, iOS runs out of swap/cache headroom and lags heavily. **FreeMyiPhone** turns your MacBook into a fast, offline USB bridge between your **iPhone** and a **USB 3.2 Pen Drive** (or a **MacBook folder**):

- **Streams directly** from iPhone `/DCIM` → USB Pen Drive without copying onto your MacBook SSD first.
- **Organizes cleanly** into `YYYY / YYYY-MM / YYYY-MM-DD / {Photos | Screenshots | Videos | LivePhotos | Downloads_Other}` (zero empty folders).
- **Verifies every file** with **single-pass streaming SHA-256** and records it in a persistent SQLite ledger (`vault.db`) on the drive for instant **cable-bump resume** and **incremental sync**.
- **Protects your memories** with a triple-verified cleanup gate before moving verified items to your iPhone's **Photos → Recently Deleted** album.

---

## 2. Repository & Module Structure

```text
FreeMyiPhone/
├── .github/workflows/ci.yml            # GitHub Actions: ruff, mypy --strict, pytest (Python 3.11–3.13)
├── src/locallens/
│   ├── __init__.py                     # Package version (2.2.0)
│   ├── models.py                       # Core dataclasses & StrEnums (MediaCategory, FolderDepth, FitPlan, etc.)
│   ├── media_utils.py                  # 5-bucket classifier, Live Photo pairing, 4-tier date parser, Pillow EXIF
│   ├── drives.py                       # /Volumes USB auto-detector, FAT32 >4GB warning, write-speed benchmark
│   ├── ios_device.py                   # usbmuxd socket probe, thread-local AFC streaming (30s timeout), Swift bridge client, Demo 16 simulator
│   ├── bridge/ios_bridge.swift         # Native Apple Swift 6 ImageCaptureCore bridge (PTP + requestDeleteFiles)
│   ├── xray.py                         # Storage X-Ray analyzer & Fit-to-Drive capacity planner
│   ├── db.py                           # SQLite verification ledger (<Archive>/.locallens/vault.db)
│   ├── vault.py                        # Daily path builder, single-pass SHA-256 offload, caffeinate keep-awake, in-place re-sort, cleanup gate
│   ├── web.py                          # FastAPI local REST API (127.0.0.1) with mutual-exclusion drive lock & HEIC sips thumbnails
│   ├── static/index.html               # 100% offline Apple Liquid Glass SPA (Auto/Light/Dark, (i) popovers, Folder & Photo Preview)
│   └── cli.py                          # Typer + Rich CLI (`freemyiphone` / `locallens`)
├── tests/
│   ├── test_v2_suite.py                # Core, X-Ray, Fit-to-Drive, SHA-256 vault, cleanup gate, Web API, and CLI tests
│   └── test_v21_upgrades.py            # 5-bucket separation, skip toggles, day selection, folder depth, and drive re-sort tests
├── PRD.md                              # Product Requirements Document
├── USER_MANUAL.md                      # End-user step-by-step manual
├── ARCHITECTURE.md                     # Architecture diagram & safety invariants
├── DOCUMENTATION.md                    # Complete technical reference (this file)
├── PLANNED_CHANGES.md                  # v2.1 design checklist
├── CHANGELOG.md                        # Keep a Changelog release history
├── LICENSE                             # MIT License
└── pyproject.toml                      # uv-managed project, ruff, mypy, pytest configs
```

---

## 3. End-to-End Architecture & Data Flow

```text
  [iPhone via USB-C]                                  [USB 3.2 Pen Drive / MacBook]
          │                                                         ▲
          ▼                                                         │
  /var/run/usbmuxd + pymobiledevice3 (AFC)                          │
  + Native Swift ImageCaptureCore Bridge                            │
          │                                                         │
          ├─► [ios_device.py]  4 MiB chunks + 30s timeout + retry   │
          │         │                                               │
          │         ▼                                               │
          ├─► [xray.py]        5-bucket X-Ray + Fit-to-Drive plan   │
          │         │                                               │
          │         ▼                                               │
          └─► [vault.py]       Single-pass SHA-256 + caffeinate ────┘
                    │                                         (staging -> atomic publish)
                    ▼
              [vault.db]       SQLite ledger: sessions + verified_files
                    │
                    ▼
              [web.py + index.html]  Apple Liquid Glass UI at http://127.0.0.1:8420
```

### 5-Bucket Daily Folder Hierarchy
```text
<PenDrive>/FreeMyiPhone_Archive/
├── 2025/
│   └── 2025-10/
│       └── 2025-10-09/
│           ├── Photos/           # Real camera photos (.HEIC, .JPG, .DNG with camera EXIF)
│           ├── Screenshots/      # iPhone screenshots (.PNG)
│           ├── Videos/           # Real 4K/HD camera videos (.MOV)
│           ├── LivePhotos/       # Paired 2-sec Live Photo .MOV clips (same day as photo)
│           └── Downloads_Other/  # WhatsApp, Safari, Instagram saves (.MP4, .WEBP, .GIF, non-EXIF .JPG)
└── .locallens/
    └── vault.db                  # Persistent SHA-256 verification & resume database
```
*(Folder depth is also configurable to `Y/M/D`, `Y/M`, or `Day Only`; empty subfolders are never created.)*

---

## 4. Safety, Integrity & Privacy Guarantees

1. **100% Offline**: Binds strictly to `127.0.0.1`; `index.html` contains zero external URLs, CDNs, or fonts.
2. **Never Overwrite**: Collisions receive `_1`, `_2`, … suffixes; byte-identical SHA-256 files are deduplicated and skipped.
3. **Single-Pass SHA-256 + Full Audit**: Computes SHA-256 on the fly during 4 MiB chunk streaming (eliminating 2x USB read-back overhead), while **`✓ Check Drive`** (`verify_vault_integrity`) re-hashes every file from disk anytime to detect bit-rot.
4. **30-Second USB Timeout + Auto-Reconnect**: Every AFC USB call is wrapped in `asyncio.wait_for(..., timeout=30.0)` inside a thread-local event loop (`threading.local()`), preventing indefinite hangs if the iPhone locks.
5. **Mutual-Exclusion Drive Lock**: Prevents `Offload`, `Check Drive`, `Re-Sort Drive`, `Speed Test`, and `Cleanup` from running simultaneously on the same USB drive.
6. **Auto-Keep MacBook Awake**: Spawns `/usr/bin/caffeinate -i -w <pid>` during active transfers and terminates it automatically on completion.
7. **Triple-Verified Cleanup Gate**: Before calling Apple's `ICCameraDevice.requestDeleteFiles` (which moves items into iPhone **Recently Deleted**), `cleanup_verified_on_source()` re-verifies that every candidate file exists on the mounted drive AND matches its stored SHA-256 digest in `vault.db`.

---

## 5. REST API Reference (`src/locallens/web.py`)

| Method & Endpoint | Purpose |
| --- | --- |
| `GET /` | Serves the offline Apple Liquid Glass SPA (`static/index.html`). |
| `GET /api/overview` | Returns iPhone USB health/storage/battery, detected `/Volumes` Pen Drives, and MacBook target. |
| `POST /api/source` | Switches source between `iphone_usb`, `demo` (iPhone 16 simulator), or `local_folder`. |
| `POST /api/speedtest` | Runs a 4 MiB non-destructive write+fsync speed benchmark (`MB/s`). |
| `POST /api/xray` | Scans source media and returns 5-bucket X-Ray counts/bytes, yearly timeline, and top videos. |
| `POST /api/plan` | Computes `FitPlan` (`auto_fit`, `everything`, `big_videos`, `photos_only`, `screenshots_only`, `videos_only`, `downloads_only`, `years`, `days`) with skip toggles & ETA. |
| `POST /api/preview` | Returns expandable `Year → Month → Day → Category` folder tree + paginated photo/video list. |
| `GET /api/preview/thumb?item_id=...` | Serves cached 320px JPEG thumbnail (Pillow for JPG/PNG, macOS `/usr/bin/sips` for `.HEIC`) or offline SVG card for videos. |
| `POST /api/offload/start` | Starts background verified streaming offload (409 if drive is busy). |
| `GET /api/offload/status` | Returns live chunk-level progress (`verified_bytes`, `speed_mbps`, `eta_seconds`, `recent_files`) without polling disk while active. |
| `POST /api/offload/stop` | Gracefully pauses offload after the current file finishes. |
| `POST /api/resort` | In-place re-sorts already-copied archive files into the 5 buckets and updates `vault.db`. |
| `POST /api/verify` | Full disk read-back SHA-256 audit of every record in `vault.db`. |
| `POST /api/cleanup` | Re-verifies SHA-256 on drive and requests moving verified items to iPhone **Recently Deleted**. |

---

## 6. CLI Commands Reference (`src/locallens/cli.py`)

```bash
# Launch Apple Liquid Glass Web Dashboard
uv run freemyiphone serve --port 8421 --open

# Detect USB iPhone & mounted Pen Drives
uv run freemyiphone devices

# Run Storage X-Ray on USB iPhone (or --source <folder>)
uv run freemyiphone xray

# Direct SHA-256 verified offload to Pen Drive or MacBook folder
uv run freemyiphone offload --dest /Volumes/YOUR_USB --mode auto_fit

# Full disk SHA-256 integrity audit
uv run freemyiphone verify /Volumes/YOUR_USB/FreeMyiPhone_Archive
```

---

## 7. Deploying the Interactive Resume Demo on Vercel

`vercel.json` is pre-configured for zero-build static deployment of the Apple Titanium Bento UI (`src/locallens/static/index.html`):

1. Go to [vercel.com/new](https://vercel.com/new) and import **`Meet-Singh-07/FreeMyiPhone`**.
2. Leave all settings as detected (reads `vercel.json` automatically: `outputDirectory: src/locallens/static`, `buildCommand: ""`).
3. Click **Deploy** — live in ~10 seconds!
4. When opened on Vercel, the app automatically detects static cloud hosting and launches **Interactive Cloud Demo Mode** (simulated iPhone 16 256 GB → SanDisk 128 GB USB 3.2) so recruiters can interact with every filter, folder tree, photo preview, animated SHA-256 offload ring, and cleanup flow directly from your resume link.

---

## 8. Developer & GitHub Workflow

### Quality Checks (Run Before Every Commit)
```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests
uv run pytest -v
```

### Standard Branch, Commit & Push Flow
```bash
# 1. Create a branch for your task
git checkout -b feat/my-feature

# 2. Verify code quality
uv run ruff check . && uv run ruff format --check . && uv run mypy src tests && uv run pytest

# 3. Stage and commit using Conventional Commits
git add .
git commit -m "feat(scope): short description of change"

# 4. Merge to main and push to GitHub
git checkout main
git merge --no-ff feat/my-feature
git push origin main

# 5. (Optional) Tag a release and push tags
git tag -a v2.3.0 -m "Release v2.3.0"
git push origin --tags
```
