# Architecture — LocalLens `v2.0`

See [PRD.md](PRD.md) for the full product requirements and [USER_MANUAL.md](USER_MANUAL.md) for the step-by-step user guide.

```text
   [iPhone 16 via USB-C]                         [128 GB Pen Drive (/Volumes) or MacBook]
            │                                                       ▲
            ▼                                                       │
[ios_bridge.swift / ImageCaptureCore] ──► [vault.py Streaming + SHA-256] ──► [vault.db]
[usbmuxd Socket Diagnostics]                    │
            │                                   ▼
            └──────────► [xray.py + Fit-to-Drive] ──► [web.py + Apple Liquid Glass UI]
```

## Core Invariants
1. **Direct USB Stream**: Files stream straight into `<Dest>/LocalLens_Archive/.locallens/staging/` on the destination drive—never filling the MacBook SSD when offloading to a Pen Drive.
2. **Precision Daily Layout**: `YYYY / YYYY-MM / YYYY-MM-DD / {Photos | Videos | LivePhotos} / <filename>`, creating only non-empty subfolders.
3. **Triple-Verified Cleanup Gate**: iPhone cleanup (`ICCameraDevice.requestDeleteFiles` → iPhone **Recently Deleted**) only targets files whose SHA-256 hash matches `vault.db` on the currently mounted drive right before deletion.
