# LANPulse Cyber Café & Print Shop Edition

A dedicated, **100% local, zero-cloud** counter system built specifically for **Cyber Cafés, Xerox Centres, Print Shops & Small Offices**.

Customers scan a **permanent Counter QR code** on their phone, upload documents (or **scan pages with their camera → PDF**), see their exact **auto-calculated price**, and receive **live order status updates & printable receipts** — while staying **strictly isolated** from your PC desktop, files, and other customers' orders.

## Quick Start (Desktop GUI — No Black Terminal Window!)

1. Double-click **`start_cafe.bat`** *(or run `python cafe_desktop_app.py`)*.
2. On first launch, a clean **Setup Credentials** popup asks you to choose your **Shop Name**, **Owner PIN**, and **Staff PIN** — no hunting in a terminal window!
3. *(One time)* Click **`⚙ Firewall Setup`** right inside the app to allow port `8444` on Private Wi-Fi.
4. Click **`▶ Start Café Server (HTTPS :8444)`**.
   - The **Customer Counter QR Code** appears **immediately inside the window** (with **Copy Link**, **Print Counter Poster**, **Preview Customer Kiosk**, and **Rotate QR** buttons!).
   - Click **`🚀 Open Owner Dashboard`** to open the full Silver-Grey Neumorphic Admin Dashboard **already signed in as Owner** (one-time loopback-only SSO!).

*(Optional headless terminal mode: `start_cafe_cli.bat`.)*

## Roles & Isolation

| Role | URL | What They Can Access |
| :--- | :--- | :--- |
| **Customer (Guest)** | `/k/<qr-secret>` → `/kiosk` | Upload files, Camera-to-PDF scan, live price hint, **own** order status, browser alerts, **own** receipt. Zero admin or PC access. |
| **Staff** | `/` or `/staff` (Staff PIN) | Order Approval Queue, multi-page previews, Approve & Print, Batch Print, Mark Paid, Reject, Shred, Spooler Queue, Counter Poster. **Blocked (403)** from Revenue, Pricing, PINs, and Audit Logs. |
| **Owner** | `/` (Owner PIN) | Full control: everything above + Revenue Charts, Daily/Monthly CSV & Printable PDF Reports, Multi-Printer Routing Roles, Pricing Table, Retention Hours, PIN Rotation, QR Secret Rotation & Security Audit Log. |

## Implemented Checklist Features (Features #29–#45 + #63, #67, #84)

- **#29** Permanent Counter QR Kiosk + printable Counter Poster with rate card
- **#30** Completely isolated Customer Guest UI
- **#31** Automatic Print Pricing (Color/B&W × A4/A3/Letter/Legal × Copies × N-Up − Duplex Discount)
- **#32** Print Approval Dashboard with multi-page PDF/image preview & Approve/Reject
- **#33** Separate Customer Print Tickets (`#101`, `#102`, ... resetting daily)
- **#34** Real-time Print Job Tracking over WebSocket
- **#35** Printable/downloadable Customer Receipts
- **#36–#37** Multi-Printer Management & Smart Print Routing (auto-picks Color/B&W, healthy, lowest-queue printer)
- **#38** Batch Printing (print multiple selected orders in one click)
- **#39** Real **2-up & 4-up N-Up sheet imposition** + Duplex driver hint + Collation
- **#40** Persistent SQLite Print Cost & Revenue Tracker (Today / 7-Day / Month + 7-day chart)
- **#41** Live Windows Printer Health & Spooler Queue Viewer + Cancel
- **#42** Privacy Auto-Delete + Configurable Retention Auto-Shred (zero-fill overwrite)
- **#43** Customer Browser Notifications when jobs complete or get rejected
- **#44** Separate Staff PIN with strict server-side `403` enforcement
- **#45** Daily/Monthly CSV Export & Printable PDF Revenue Report
- **#67** Persistent Security & Operations Audit Log
- **#84** Camera-to-PDF Document Scanner directly from customer's phone browser
