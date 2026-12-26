# LANPulse — 100% Local Wi-Fi Print, Dropzone, Clipboard & Remote PC Hub

Zero internet. Zero cloud. Zero third-party apps. Runs directly on your Windows laptop over your home Wi-Fi or mobile hotspot.

## Quick Start (Desktop GUI `.exe` — Easiest!)

1. Double-click **`dist\LANPulse.exe`** *(or run `python desktop_app.py`)*.
2. *(One time)* Click **`⚙ Initial Setup`** inside the app — it automatically configures Windows Firewall & switches Public Wi-Fi to Private with a single UAC prompt.
3. Click **`▶ Start Sharing`** (keep **HTTPS :8443** selected for phones).
4. **Scan the QR code** with your phone camera → **auto-logs in with zero typing!**
   - The QR code **automatically hides** as soon as a device connects (and **reappears** with a fresh dynamic code when all devices disconnect).
   - Check **System Health** right inside the app for direct one-click fix buttons (Wi-Fi Settings, Switch to Private, Firewall, Printers).

*(Classic terminal scripts `start.bat` and `start_https.bat` still work too!)*

### Build the `.exe` Yourself
```bash
python build_exe.py
```
Outputs standalone `dist\LANPulse.exe`.

## What's Included

- **Dynamic QR Login & Smart Auto-Hide Pairing**:
  - Generates a fresh **dynamic 6-digit PIN** and **one-time QR auto-login token** every time you start sharing.
  - Optional custom static PIN mode in **Settings** for permanent print-shop counters.

- **Split-Screen Mobile Remote & Reverse Cross-Connection** (`Remote`):
  - **Split Mode (Default)**: Portrait shows **Live PC Screen on top + Trackpad right below**; Landscape (auto on rotate OR tap **`⛶ Landscape`**) shows **Live Screen on the left + Trackpad right beside it**.
  - **Laptop-to-Laptop Native Feel**: mouse hover, drag-and-drop, right-click, double-click, scroll wheel, plus **`⌨ Keys: Live`** physical keyboard forwarding.
  - **Reverse / Cross-Connection (`⇄ Reverse Link`)**: auto-discovers other LANPulse PCs on Wi-Fi via local UDP beacon and lets you swap who controls whom in one click.

- **Silent Print Studio** (`Print`):
  - Built-in **Native Win32 GDI + PyMuPDF** print engine — works immediately with zero extra downloads.
  - Auto-uses **SumatraPDF** if installed for ultra-fast native PDF spooling.
  - Live document preview (with multi-page PDF pager), Color vs B&W, Copies (1–50), Page Range (`1-3, 5`), Orientation (`Auto`/`Portrait`/`Landscape`), Fit-to-Page.
  - **Ephemeral Auto-Delete**: overwrites temporary print files with zeros and wipes them right after printing.
  - Live Windows Print Spooler queue viewer + Cancel button + printer health/error detection.
  - Safe formats only: `.pdf`, `.docx`, `.jpg`, `.jpeg`, `.png`, `.bmp`, `.webp`, `.txt`.

- **Remote PC Control (Mobile-to-Laptop & Laptop-to-Laptop, 100% Free)** (`Remote`):
  - **Live Screen Viewer**: real-time desktop stream over binary WebSocket with adjustable speed/quality (`Fast`/`Balanced`/`Sharp`), fullscreen, and snapshot download.
  - **Laptop-to-Laptop Native Feel**: move mouse hover, drag-and-drop windows/selection, native right-click & double-click, mouse wheel scrolling directly over the Live Screen, plus the **⌨ Keys: Live** toggle to forward your physical laptop keyboard & shortcuts (`Ctrl+C/V/Z/A/S`, `Alt+Tab`, `F1–F12`, arrows, etc.) straight to the host PC!
  - **Mobile-to-Laptop Controls**: tap/double-tap, right-click toggle, smooth Precision Trackpad with two-finger scroll + side scroll strip, Left/Right/Drag-Lock buttons, Unicode text bar, and one-tap hotkey grid.
  - **Media & Power Controls**: Play/Pause, Next, Prev, Mute, exact Master Volume slider, Lock PC, Screen Off, Sleep, Restart, Shutdown (with confirmation modal), and Quick App Launchers.

- **Bidirectional File Dropzone** (`Files`):
  - Full Wi-Fi speed, zero compression, drag-and-drop multiple files with live progress bar.
  - Anything placed into `data/dropzone/` on your laptop instantly appears on your phone.
  - One-tap Download, Preview, **Send to Printer**, or Delete.

- **Instant Two-Way Clipboard Sync** (`Clip`):
  - Push text/links from phone directly into your PC clipboard, and pull/auto-sync PC clipboard updates back to your phone over WebSocket.
  - Session history stays in RAM only (never saved to disk) with one-tap Clear & Wipe.

- **Security & Privacy** (`Settings`):
  - PBKDF2-SHA256 hashed 4–8 digit PIN login with brute-force lockout protection.
  - **Strict Device IP Allowlist** (one-tap **"Lock to My IP"** button).
  - Self-signed **local HTTPS** certificate auto-generated with your LAN IP SAN (`cryptography`).
  - Strict file extension allowlist + magic-byte inspection + filename sanitization (blocks `.exe`, `.bat`, `.ps1`, scripts, and disguised files).
  - Active session list with one-tap **"Log Out Others"**.

## Optional Command-Line Flags

```bash
python server.py --port 5050            # Default local HTTP
python server.py --https --port 8443    # Encrypted local HTTPS
python server.py --pin 482910           # Set a custom 4-8 digit PIN on startup
```

## Note on Virtual Printers
Windows virtual printers like `Microsoft Print to PDF` or `OneNote` always pop up a Save dialog on the laptop screen. Connect a USB or Wi-Fi printer (HP, Canon, Epson, Brother, etc.) for 100% silent background printing — LANPulse marks virtual vs physical printers clearly in the picker.
