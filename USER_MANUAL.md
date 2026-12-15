# LocalLens User Manual — iPhone → Pen Drive / MacBook Rescue

Welcome to **LocalLens**! This manual walks you through connecting your **iPhone**, **MacBook**, and **Pen Drive**, understanding every screen you will see, offloading your photos/videos into clean daily folders, and safely freeing gigabytes of space so your iPhone runs fast again.

---

## 1. Before You Start (30-Second Checklist)

1. **Format Check for Your 128 GB Pen Drive**:
   - Plug your Pen Drive into your MacBook.
   - If it is brand new, make sure it is formatted as **`ExFAT`** (works on both Mac & Windows and supports large 4K iPhone videos > 4 GB) or **`APFS` / `Mac OS Extended`** (Mac only).
   - *Don't worry—LocalLens checks this automatically and warns you with a yellow badge if your Pen Drive is `FAT32`!*
2. **Connect Your iPhone via USB Cable**:
   - Plug your iPhone 16 into your MacBook using a good USB-C data cable.
   - **Unlock your iPhone** and tap **"Trust"** if a *"Trust This Computer?"* prompt appears, then enter your iPhone passcode.
   - Keep **Photos.app / Image Capture** closed on your Mac so they don't compete for the USB connection.

---

## 2. How to Launch LocalLens

Open **Terminal** on your MacBook and run:

```bash
cd "/Users/meet/Downloads/Meet Documents /FinallySorted"
~/.local/bin/uv run locallens serve --open
```

Your browser will automatically open **`http://127.0.0.1:8420`** (100% offline—works even with Wi-Fi turned completely off).

---

## 3. What You Will See (Screen-by-Screen Tour)

The dashboard uses a clean **Apple Liquid Glass** interface with minimal text:
- **Top-Right Theme Pill (`Auto | Light | Dark`)**: Matches your Mac's appearance automatically, or switch between frosted Light Glass and Dark Glass in one click.
- **`ⓘ` Info Buttons**: Click any **`ⓘ`** icon next to a number or control to open a floating glass card explaining what that metric means and how it helps your iPhone.

### Step 1 — Devices & Health Overview (Top Cards)
- **iPhone Card (Left)**:
  - Shows your connected iPhone name & model (e.g. *iPhone 16 • iOS*), **Storage Ring** (Used vs. Free GB out of 256 GB), **Speed Headroom Status** (*Healthy >15% free* vs. *Slowdown Risk <15% free*), and **Battery Health** (Cycle count & Max Capacity % when readable over USB).
  - *No iPhone plugged in yet?* You can toggle **"Local Folder / Demo Mode"** right on this card to test the entire app using any folder on your Mac!
- **Destination Card (Right)**:
  - Toggle between **USB Pen Drive** (auto-detects every external drive in `/Volumes`, e.g., your 128 GB drive) and **MacBook Folder** (`~/Pictures/LocalLens_Archive` or any path).
  - Click **"Test Speed"** to run a 2-second benchmark showing your Pen Drive's real write speed (e.g. `65 MB/s`) and filesystem badge (`ExFAT ✓`).

### Step 2 — Storage X-Ray & "Fit-to-Drive" Planner
Click **"Scan iPhone Media"** to see your full photo/video history before copying a single file:
- **Media Split Bar**: Visual breakdown of **Photos** vs. **4K/HD Videos** vs. **Live Photo Clips** (count + GB).
- **Year-by-Year Timeline**: Interactive pills showing how many items and gigabytes you shot in `2022`, `2023`, `2024`, `2025`, `2026`, etc.
- **Top Space Hoggers**: Shows the exact giant `.MOV` videos taking up gigabytes of room.
- **Smart Fit-to-Drive Filter** *(solves 256 GB iPhone → 128 GB Pen Drive)*:
  - Choose **Auto-Fit to Drive**, **Everything**, **Big Videos Only (>50 MB)**, or click specific **Years**.
  - A live **Capacity Meter** turns green when your selection fits comfortably inside your 128 GB Pen Drive's free space!

### Step 3 — 1-Click Verified Offload
Click **"Start Verified Offload"**:
- Watch the animated **Progress Ring** as LocalLens streams files directly from your iPhone over USB onto your Pen Drive (skipping your MacBook's internal SSD!).
- Each file is placed neatly into its exact day and type folder:
  ```text
  <YourPenDrive>/LocalLens_Archive/
  └── 2025/
      └── 2025-08/
          └── 2025-08-14/
              ├── Photos/       (JPG, HEIC, PNG, RAW)
              ├── Videos/       (Real MOV / MP4 videos)
              └── LivePhotos/   (Short 2-sec Live Photo .MOV clips)
  ```
- **SHA-256 Verification Badge**: As each file lands on the Pen Drive, LocalLens reads it back, computes its cryptographic **SHA-256 fingerprint**, and logs `VERIFIED` inside `<YourPenDrive>/LocalLens_Archive/.locallens/vault.db`.
- **Cable Unplugged Accidentally?** Just plug it back in and click **Start Verified Offload** again—LocalLens automatically skips every already-verified file and resumes right where it stopped!

### Step 4 — Safe iPhone Cleanup (to "Recently Deleted")
Once your offload finishes with **100% SHA-256 Verified**:
1. The **Safe Cleanup Card** unlocks, showing the exact number of verified files and **exact GB you will free on your iPhone**.
2. *(If iCloud Photos is ON on your iPhone)*: LocalLens displays an explicit checkbox warning you that deleting photos on an iCloud-synced iPhone also removes them from iCloud across your Apple devices (your Pen Drive copy remains safe).
3. Click **"Move Verified Files to iPhone Recently Deleted"**.
   - LocalLens first double-checks that your Pen Drive is still plugged in and every single backup file is physically intact on the drive.
   - It then asks iOS (via Apple's official `ImageCaptureCore` protocol) to move **only those verified items** into your iPhone's **Recently Deleted** album.
4. **Final Sanity Check on Your iPhone**:
   - Open the **Photos** app on your iPhone → scroll down to **Utilities → Recently Deleted**.
   - Glance through to confirm everything looks right (your organized folders are safe on your Pen Drive!).
   - Tap **Select → Delete All** on your iPhone to **instantly reclaim those gigabytes**!

---

## 4. How to Make Your iPhone Run Noticeably Faster After Offloading

1. **Keep at least 15% (~38–40 GB) Free Storage**: iOS uses free flash storage as high-speed virtual memory swap and app cache. Crossing back above 15% free space eliminates most freezing and app reloads.
2. **Empty "Recently Deleted"**: Photos sitting in *Recently Deleted* still count toward your 256 GB until you tap *Delete All* (or wait 30 days).
3. **Restart Your iPhone Once After Big Cleanups**: A quick reboot after freeing 30–80 GB lets iOS rebuild Spotlight and Photos indexes cleanly.
4. **Check Battery Health in LocalLens**: If your battery maximum capacity is below **80%**, iOS automatically throttles CPU peaks to prevent unexpected shutdowns.

---

## 5. Command-Line Power Tools (Optional)

Prefer Terminal over the browser? Every capability works from the CLI too:

```bash
# List connected iPhones and USB Pen Drives
~/.local/bin/uv run locallens devices

# Run Storage X-Ray on your connected iPhone (or --source <folder>)
~/.local/bin/uv run locallens xray

# Direct verified offload from iPhone (or --source <folder>) to Pen Drive / MacBook
~/.local/bin/uv run locallens offload --dest /Volumes/YOUR_PENDRIVE

# Re-verify every SHA-256 hash on your Pen Drive anytime in the future
~/.local/bin/uv run locallens verify /Volumes/YOUR_PENDRIVE/LocalLens_Archive
```

---

## 6. Troubleshooting FAQ

- **My iPhone doesn't show up when plugged in**:
  1. Make sure you are using a **data-capable USB-C cable** (some cheap charging cables have no data wires).
  2. Unlock your iPhone while plugged in, tap **"Trust"**, and enter your passcode.
  3. Click the **Refresh Devices** button in the top bar.
- **Some photos on my iPhone weren't downloaded full-size ("Optimize iPhone Storage")**:
  - If **Settings → Photos → Optimize iPhone Storage** is turned on, iOS replaces older full-res photos on the phone with smaller previews stored in iCloud. Switch temporarily to *Download and Keep Originals* (or download the albums you want offline) if you want full originals over USB.
- **Delete button says some items couldn't be removed over USB**:
  - If your iPhone screen locks mid-cleanup or iOS restricts USB deletion under certain iCloud/MDM settings, unlock the iPhone and retry—or use the **Cleanup Summary List** shown in LocalLens (exact date range & top largest videos) to select and delete them in seconds directly inside the iPhone Photos app.
