# LANPulse Cyber Café & Print Shop Edition

A dedicated, **100% local, zero-cloud** counter system built specifically for **Cyber Cafés, Xerox Centres, Print Shops & Small Offices**.

Customers scan a **permanent Counter QR code** on their phone, upload documents (or **scan pages with their camera → PDF**), see their exact **auto-calculated price**, and receive **live order status updates & printable receipts** — while staying **strictly isolated** from your PC desktop, files, and other customers' orders.

## Quick Start

1. *(One time)* Right-click **`setup_firewall.bat`** → **Run as administrator** (allows port `8444` on Private Wi-Fi only).
2. Double-click **`start_cafe.bat`** (starts **encrypted HTTPS** on port `8444` — won't conflict with personal LANPulse on `8443`).
3. Note the **First Owner PIN** and **First Staff PIN** printed in the console.
4. Open the **Counter Dashboard** (`https://YOUR_IP:8444/`), sign in with the **Owner PIN**, go to **Counter QR Poster**, and click **Print Counter Poster** to place it on your shop desk!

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
