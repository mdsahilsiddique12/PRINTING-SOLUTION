# LANPulse — 100% Local Wi-Fi Print, Dropzone, Clipboard & Remote PC Hub

Zero internet. Zero cloud. Zero third-party apps. Runs directly on your Windows laptop over your home Wi-Fi or mobile hotspot.

## Quick Start (30 Seconds)

1. **Allow Local Wi-Fi Access (one time):**
   Right-click `setup_firewall.bat` → **Run as administrator**.
   *(Adds rules for Private Wi-Fi networks only — Public Wi-Fi stays blocked.)*

2. **Start the Hub:**
   - **Fast mode:** Double-click **`start.bat`** (`http://YOUR_IP:5050`)
   - **Encrypted HTTPS mode:** Double-click **`start_https.bat`** (`https://YOUR_IP:8443`)

3. **Connect Your Phone (or another laptop):**
   - Connect to the same Wi-Fi router (or your phone's hotspot).
   - Open the URL shown in the terminal (e.g., `http://192.168.1.4:5050`).
   - Enter the **6-digit PIN** shown in the terminal window.
   - *(Tip)* In your mobile browser menu, tap **Add to Home Screen** to install LANPulse as a native-feeling app!

## What's Included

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
