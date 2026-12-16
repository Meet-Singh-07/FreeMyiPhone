# Changelog

## [3.0.0] - 2026-12-16

### Added & Redesigned
- **Apple Titanium Bento UI Redesign**: Complete visual overhaul inspired by Apple.com & macOS Sequoia Bento grids (pure `#F5F5F7` Light / `#000000` OLED Dark + `Auto` corner toggle, `tabular-nums`, spring animations, Apple-style rotating loaders on Check Drive / Re-Sort / Cleanup).
- **Custom iPhone-Themed `FreeMyiPhone` SVG App Icon**: Squircle icon in Apple Ultramarine / Indigo (`#0A84FF → #0071E3 → #5E5CE6`) matching iPhone 16 design language.
- **Renamed Pen Drive Folder**: Archives are now created cleanly under `FreeMyiPhone_Archive/` instead of `LocalLens_Archive/`.
- **Smart Cleanup Date-Range Guide**: Card 5 displays the exact verified date range (`YYYY-MM-DD → YYYY-MM-DD`) stored in `vault.db`.
- **1-Click Vercel Deployment (`vercel.json`) + Interactive Cloud Demo Mode**: Seamless static resume preview mode when deployed to Vercel, while preserving 100% real USB hardware functionality locally on macOS.

## [2.2.0] - 2026-12-16

### Added & Improved
- **Rebranded to FreeMyiPhone** (`freemyiphone` CLI entry point, Apple Liquid Glass UI, GitHub badges pointing to `Meet-Singh-07/FreeMyiPhone`).
- **Live Chunk-by-Chunk Progress**: Updates `verified_bytes`, `%`, `MB/s`, and ETA after every 4 MiB chunk—smooth real-time progress even inside multi-GB 4K `.MOV` videos.
- **30-Second USB Timeout + Auto-Reconnect**: Wraps every iPhone USB `afc` read/connect in `asyncio.wait_for(..., timeout=30.0)` so locked screens or USB hiccups never hang the app.
- **Single-Pass Streaming SHA-256**: Computes SHA-256 on the fly during 4 MiB chunk streaming (cutting USB I/O in half!), while `✓ Check Drive` still runs full read-back disk audits anytime.
- **Mutual-Exclusion Drive Lock**: Automatically prevents running `Check Drive`, `Re-Sort Drive`, `Speed Test`, or `Cleanup` concurrently with an active offload.
- **Auto-Keep MacBook Awake**: Automatically spawns macOS `caffeinate -i` during active transfers so your MacBook never sleeps mid-copy.

## [2.1.0] - 2026-12-15
- 5-bucket separation (`Photos`, `Screenshots`, `Videos`, `LivePhotos`, `Downloads_Other`), skip toggles, day checkboxes, folder depth (`Y/M/D`, `Y/M`, `Day`), thread-local USB AFC streaming, zero-lag polling, and in-place Drive Re-Sort.

## [2.0.0] - 2026-12-15
- Initial USB iPhone → Pen Drive / MacBook Rescue Suite with Apple `ImageCaptureCore` Swift bridge, Storage X-Ray, Fit-to-Drive planner, and Apple Liquid Glass UI.
