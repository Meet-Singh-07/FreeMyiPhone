# Changelog

## [2.0.0] - 2026-12-15

### Added
- **PRD & User Manual**: Complete product spec ([PRD.md](PRD.md)) and visual step-by-step guide ([USER_MANUAL.md](USER_MANUAL.md)).
- **Apple Native USB Bridge**: Swift 6 `ImageCaptureCore` helper (`ios_bridge.swift`) + `usbmuxd` USB detector (`ios_device.py`).
- **Pen Drive Manager**: `/Volumes` auto-discovery, `FAT32` >4 GB video warning, and write-speed benchmark (`drives.py`).
- **Storage X-Ray & Fit-to-128GB Planner**: Photos vs. Videos vs. Live Photos classifier, yearly timeline, and `Auto-Fit` budget planner (`xray.py`).
- **Precision Daily Vault & Safe Cleanup**: `YYYY/YYYY-MM/YYYY-MM-DD/{Photos,Videos,LivePhotos}` organizer, SHA-256 ledger (`vault.db`), cable-bump resume, and triple-verified cleanup to iPhone *Recently Deleted* (`vault.py`, `db.py`).
- **Apple Liquid Glass Dashboard**: Translucent frosted UI with animated rings, `ⓘ` glass popovers, and `Auto | Light | Dark` corner switcher (`static/index.html`, `web.py`).
