# LocalLens — iPhone → Pen Drive / MacBook Rescue (`v2.0`)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![macOS Native](https://img.shields.io/badge/macOS-ImageCaptureCore%20%2B%20USB-black.svg)](PRD.md)

**LocalLens** is a 100% offline, privacy-first **iPhone + MacBook + Pen Drive rescue suite**. Plug in your iPhone and USB Pen Drive (or choose any MacBook folder), inspect your **iPhone Health, Battery & Storage X-Ray**, stream a **SHA-256 verified archive** directly into clean `Year / Year-Month / Year-Month-Day / {Photos, Videos, LivePhotos}` folders, and safely move verified items into your iPhone's **Recently Deleted** album.

- **Product Spec**: [PRD.md](PRD.md)
- **Step-by-Step User Guide**: [USER_MANUAL.md](USER_MANUAL.md)

---

## Quick Start

```bash
# 1. Install dependencies
uv sync

# 2. Launch the Apple Liquid Glass Web Dashboard (http://127.0.0.1:8420)
uv run locallens serve --open
```

### CLI Commands

```bash
uv run locallens devices                         # Detect USB iPhone & Pen Drives
uv run locallens xray                            # iPhone Health & Storage X-Ray
uv run locallens offload --dest /Volumes/MyDrive # Direct SHA-256 verified offload
uv run locallens verify /Volumes/MyDrive/LocalLens_Archive
```

---

## License

MIT — see [LICENSE](LICENSE).
