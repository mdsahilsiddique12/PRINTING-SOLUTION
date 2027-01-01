# TrayBeam 6-Digit Café PIN Registry (Cloudflare Worker)

**LIVE URL:** `https://traybeam-pin-registry.mdsahilsiddique12.workers.dev`
- Register (desktop app): `POST https://traybeam-pin-registry.mdsahilsiddique12.workers.dev/api/register-pin`
- Resolve (PWA): `GET https://traybeam-pin-registry.mdsahilsiddique12.workers.dev/api/resolve-pin?pin=XXXXXX`
- KV Namespace Binding: `TRAYBEAM_PINS` → `TRAYBEAM_PINS`
- Free tier: 100,000 requests/day ($0 cost). Customer files never touch this Worker.

Customers only ever see **`https://traybeam.in/app/`** and the café's **6-digit PIN**.
