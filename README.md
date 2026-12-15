# FreeMyiPhone

[![CI](https://github.com/Meet-Singh-07/FreeMyiPhone/actions/workflows/ci.yml/badge.svg)](https://github.com/Meet-Singh-07/FreeMyiPhone/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![macOS Native](https://img.shields.io/badge/macOS-Apple%20USB%20%2B%20ImageCaptureCore-black.svg)](PRD.md)

**FreeMyiPhone** is a 100% offline, privacy-first **iPhone → USB 3.2 Pen Drive / MacBook Rescue Suite**. Plug in your iPhone and USB Pen Drive (or pick a MacBook folder), inspect your **iPhone Storage & Speed X-Ray**, stream a **single-pass SHA-256 verified archive** directly into clean `Year / Year-Month / Year-Month-Day / {Photos, Screenshots, Videos, LivePhotos, Downloads_Other}` folders, and safely move verified items to your iPhone's **Recently Deleted** album.

- **Product Spec**: [PRD.md](PRD.md)
- **Step-by-Step User Manual**: [USER_MANUAL.md](USER_MANUAL.md)
- **Architecture**: [ARCHITECTURE.md](ARCHITECTURE.md)

---

## Key Features (`v2.2.0`)

- **Direct USB Streaming (Zero MacBook SSD Middleman)**: Streams 4 MiB chunks directly from iPhone `/DCIM` → USB Pen Drive (`ExFAT` recommended) with **30-second per-chunk USB timeout + auto-reconnect** and automatic macOS **`caffeinate`** keep-awake.
- **Single-Pass SHA-256 + Live Chunk Progress**: Hashes files on the fly during transfer (2x faster on Pen Drives!) with live `MB/s` and ETA ticking smoothly even inside multi-GB 4K `.MOV` videos.
- **5-Bucket Smart Separation**: Automatically splits each day into `Photos/`, `Screenshots/`, `Videos/`, `LivePhotos/`, and `Downloads_Other/` (zero empty folders), with 1-click **Skip Toggles** and **Day-Wise Checkboxes**.
- **Fit-to-Drive Capacity Planner**: Offload a 256 GB iPhone cleanly onto a 128 GB or 256 GB USB drive using `Auto-Fit`, `Big Videos`, `Photos`, `By Year`, or `By Day`.
- **Apple Liquid Glass Dashboard (`127.0.0.1`)**: 100% offline frosted-glass UI with **`Auto | Light | Dark`** toggle, `ⓘ` info popovers, live Folder Tree & `.HEIC` Photo Preview, mutual-exclusion drive lock, and 1-click **In-Place Drive Re-Sort**.
- **Safe Cleanup to *Recently Deleted***: Re-verifies SHA-256 on the mounted drive right before moving verified items to your iPhone's **Photos → Recently Deleted** album.

---

## Quick Start

```bash
git clone https://github.com/Meet-Singh-07/FreeMyiPhone.git
cd FreeMyiPhone
uv sync

# Launch the Apple Liquid Glass Dashboard (http://127.0.0.1:8420)
uv run freemyiphone serve --open
```

### CLI Commands

```bash
uv run freemyiphone devices                          # Detect USB iPhone & Pen Drives
uv run freemyiphone xray                             # iPhone Storage & Media X-Ray
uv run freemyiphone offload --dest /Volumes/MyDrive  # Direct SHA-256 verified offload
uv run freemyiphone verify /Volumes/MyDrive/LocalLens_Archive
```

---

## License

MIT — see [LICENSE](LICENSE).
