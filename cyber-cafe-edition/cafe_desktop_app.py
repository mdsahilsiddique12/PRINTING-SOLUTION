"""
LANPulse Cyber Café & Print Shop Edition — Native Embedded Desktop App (Edge WebView2)
- Renders the full Counter Control Studio directly INSIDE the EXE window — NO external browser!
- Proper multi-resolution LANPulse logo icon on EXE, window titlebar, and Windows taskbar.
- First-Time Setup served natively over loopback HTTPS (/setup -> POST /api/setup/complete)
  so zero fragile pywebview js_api reflection is ever required.
- Auto-starts HTTPS (:8444 Admin/Wi-Fi LAN) + isolated Kiosk (:8445) + Cloudflare 5G Drop tunnel.
"""

from __future__ import annotations

import ctypes
import html
import os
import ssl
import sys
import time
import urllib.request
from pathlib import Path

# Safe stdout/stderr for --windowed / pythonw.exe
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

# Set stable Windows AppUserModelID so the taskbar displays LANPulse's own logo icon
if os.name == "nt":
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "LANPulse.CyberCafe.CounterStudio"
        )
    except Exception:
        pass

from security import BASE_DIR, RESOURCE_DIR
import server as cafe_server
import tunnel_manager

APP_TITLE = "LANPulse Cyber Café — Counter Control Studio"
ADMIN_PORT = 8444
KIOSK_PORT = 8445


def _find_icon_path() -> Path | None:
    for candidate in (
        RESOURCE_DIR / "assets" / "lanpulse.ico",
        BASE_DIR / "assets" / "lanpulse.ico",
    ):
        if candidate.is_file():
            return candidate
    return None


def _wait_server_ready(port: int, https: bool = True, timeout: float = 12.0) -> bool:
    scheme = "https" if https else "http"
    url = f"{scheme}://127.0.0.1:{port}/api/auth/me"
    ctx = ssl._create_unverified_context() if https else None
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.0, context=ctx) as resp:
                if resp.status < 500:
                    return True
        except Exception:
            time.sleep(0.15)
    return False


def _apply_win_icon(window, ico_path: Path | None) -> None:
    """Attach the crisp multi-res .ico to the native WebView2 WinForms window."""
    if os.name != "nt" or not ico_path or not ico_path.is_file():
        return
    try:
        native = getattr(window, "native", None)
        if native is not None:
            try:
                from System.Drawing import Icon as WinIcon
                native.Icon = WinIcon(str(ico_path))
                return
            except Exception:
                pass
        hwnd = ctypes.windll.user32.FindWindowW(None, APP_TITLE)
        if hwnd:
            hicon_sm = ctypes.windll.user32.LoadImageW(None, str(ico_path), 1, 16, 16, 0x0010)
            hicon_lg = ctypes.windll.user32.LoadImageW(None, str(ico_path), 1, 48, 48, 0x0010)
            if hicon_sm:
                ctypes.windll.user32.SendMessageW(hwnd, 0x0080, 0, hicon_sm)
            if hicon_lg:
                ctypes.windll.user32.SendMessageW(hwnd, 0x0080, 1, hicon_lg)
    except Exception:
        pass


def _start_backend(
    controller: cafe_server.EmbeddedCafeController,
    tunnel: tunnel_manager.QuickTunnelManager,
) -> tuple[bool, str]:
    ok, info = controller.start(https=True, port=ADMIN_PORT, kiosk_port=KIOSK_PORT)
    if not ok:
        return False, info
    cafe_server.set_tunnel_manager(tunnel)
    _wait_server_ready(ADMIN_PORT, https=True, timeout=12.0)
    try:
        cafe_server.set_tunnel_status("", "Starting 5G Drop tunnel...")
        tunnel.start(
            on_url=lambda u: cafe_server.set_tunnel_status(u, "LIVE HTTPS"),
            on_status=lambda st, m: cafe_server.set_tunnel_status(m if st == "live" else "", "LIVE HTTPS" if st == "live" else m),
            auto_download=True,
        )
    except Exception:
        pass
    return True, info


def main() -> None:
    if "--smoke" in sys.argv:
        ico = _find_icon_path()
        print("SMOKE_OK", "icon=", ico, "exists=", bool(ico and ico.is_file()))
        return

    import webview

    webview.settings["ALLOW_DOWNLOADS"] = True
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True

    ico_path = _find_icon_path()
    controller = cafe_server.EmbeddedCafeController()
    tunnel = tunnel_manager.QuickTunnelManager(BASE_DIR, local_kiosk_port=KIOSK_PORT)

    ok, err_info = _start_backend(controller, tunnel)

    if not ok:
        err_html = f"""<!DOCTYPE html><html><body style="margin:0;background:#252932;color:#eef0f4;font-family:Segoe UI,sans-serif;display:grid;place-items:center;min-height:100vh;padding:24px">
        <div style="max-width:460px;background:#2c313c;border:1px solid #ff5c72;padding:24px;border-radius:4px">
        <h2 style="margin-top:0;color:#ff5c72">Could Not Start Counter Server</h2>
        <p style="font-size:13px;line-height:1.5">{html.escape(str(err_info))}</p>
        <p style="font-size:12px;color:#9ea7b5">Close any other running LANPulse Cafe window on port {ADMIN_PORT} and relaunch.</p>
        </div></body></html>"""
        win = webview.create_window(APP_TITLE, html=err_html, width=560, height=340, resizable=False)
        webview.start(lambda: _apply_win_icon(win, ico_path), ssl=True)
        return

    # Open the all-in-one Host PC Control Launcher (Start/Stop Cafe, QR codes,
    # Links, PIN Setup / Forgot-PIN Reset, and one-click Open Counter Studio!)
    start_url = f"https://127.0.0.1:{ADMIN_PORT}/launcher"

    win = webview.create_window(
        APP_TITLE,
        url=start_url,
        width=1360,
        height=840,
        min_size=(920, 620),
        background_color="#252932",
    )

    def _on_closed() -> None:
        try:
            tunnel.stop()
        except Exception:
            pass
        try:
            controller.set_tunnel_url("")
            if controller.running:
                controller.stop()
        except Exception:
            pass

    win.events.closed += _on_closed
    webview.start(lambda: _apply_win_icon(win, ico_path), ssl=True, private_mode=False)


if __name__ == "__main__":
    main()
