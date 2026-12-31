"""
TrayBeam Cyber Café & Print Shop Edition — Dual-Window Native Desktop App (Edge WebView2)
- Opens BOTH windows together inside the single EXE (NO external browser!):
  1) Counter Control Studio (manage customers, orders, printers, revenue, dropzone, files)
  2) Server & QR Launcher Window (Start/Stop Café, 5G/Wi-Fi/Staff QRs, Copy Links, PIN Reset)
- Closing the QR Launcher window hides it while keeping the entire system running!
- Re-open the QR Launcher window anytime from the Management window (top bar, TrayBeam banner
  Profile modal, or near Updates under Audit Log) via loopback POST /api/launcher/show-window.
- Closing the main Counter Control Studio window cleanly stops the tunnel & server and exits.
"""

from __future__ import annotations

import ctypes
import html
import os
import ssl
import sys
import threading
import time
import urllib.request
from pathlib import Path

# Safe stdout/stderr for --windowed / pythonw.exe
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

# Set stable Windows AppUserModelID so the taskbar displays TrayBeam's own logo icon
if os.name == "nt":
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "TrayBeam.CyberCafe.CounterStudio"
        )
    except Exception:
        pass

from security import BASE_DIR, RESOURCE_DIR
import server as cafe_server
import tunnel_manager

MAIN_TITLE = "TrayBeam Cyber Café — Counter Control Studio"
QR_TITLE = "TrayBeam Cyber Café — Server & QR Window"
ADMIN_PORT = 8444
KIOSK_PORT = 8445


def _find_icon_path() -> Path | None:
    for candidate in (
        RESOURCE_DIR / "assets" / "traybeam.ico",
        BASE_DIR / "assets" / "traybeam.ico",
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


def _apply_win_icon(window, ico_path: Path | None, title_hint: str = "") -> None:
    """Attach the crisp multi-res .ico to a native WebView2 WinForms window."""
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
        if title_hint:
            hwnd = ctypes.windll.user32.FindWindowW(None, title_hint)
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
        s = cafe_server.db.get_settings()
        named_tok = str(s.get("cf_tunnel_token") or "").strip()
        perm_base = str(s.get("permanent_base_url") or "").strip().rstrip("/")
        cafe_server.set_tunnel_status(perm_base if (named_tok and perm_base) else "", "Connecting permanent domain..." if named_tok else "Starting 5G Drop tunnel...")
        tunnel.start(
            on_url=lambda u: cafe_server.set_tunnel_status(u, "LIVE PERMANENT HTTPS" if named_tok else "LIVE HTTPS"),
            on_status=lambda st, m: cafe_server.set_tunnel_status(m if st == "live" else "", ("LIVE PERMANENT HTTPS" if named_tok else "LIVE HTTPS") if st == "live" else m),
            auto_download=True,
            named_token=named_tok,
            public_url=perm_base,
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
        <p style="font-size:12px;color:#9ea7b5">Close any other running TrayBeam Cafe window on port {ADMIN_PORT} and relaunch.</p>
        </div></body></html>"""
        win = webview.create_window(MAIN_TITLE, html=err_html, width=560, height=340, resizable=False)
        webview.start(lambda: _apply_win_icon(win, ico_path, MAIN_TITLE), ssl=True)
        return

    exiting = {"flag": False}
    cleanup_started = threading.Event()

    def _begin_async_shutdown() -> None:
        """Stop tunnel & embedded servers OFF the WinForms UI thread so close is instant and never hangs."""
        exiting["flag"] = True
        if cleanup_started.is_set():
            return
        cleanup_started.set()

        def _cleanup_worker() -> None:
            try:
                controller.set_tunnel_url("")
            except Exception:
                pass
            try:
                tunnel.stop(timeout=1.0)
            except Exception:
                pass
            try:
                if controller.running:
                    controller.stop()
            except Exception:
                pass

        threading.Thread(target=_cleanup_worker, daemon=True, name="traybeam-shutdown").start()

        # Hard watchdog: never leave WebView2 or a dangling server stuck in "Not Responding" / holding :8444
        def _force_exit_watchdog() -> None:
            time.sleep(1.5)
            os._exit(0)

        threading.Thread(target=_force_exit_watchdog, daemon=True, name="traybeam-exit-watchdog").start()

    # Window 1: Main Counter Control Studio (Customer Management)
    main_url = (
        f"https://127.0.0.1:{ADMIN_PORT}/setup"
        if cafe_server.auth.needs_setup
        else controller.admin_sso_url()
    )
    main_win = webview.create_window(
        MAIN_TITLE,
        url=main_url,
        width=1320,
        height=820,
        min_size=(920, 600),
        background_color="#252932",
        x=40,
        y=30,
    )

    # Window 2: Server & QR Launcher Window (Start/Stop Café, QRs, Links, PIN Reset)
    qr_win = webview.create_window(
        QR_TITLE,
        url=f"https://127.0.0.1:{ADMIN_PORT}/launcher",
        width=920,
        height=660,
        min_size=(680, 520),
        background_color="#252932",
        x=110,
        y=80,
    )

    qr_hwnd_box = {"hwnd": 0}

    def _get_qr_hwnd() -> int:
        if qr_hwnd_box["hwnd"]:
            return int(qr_hwnd_box["hwnd"])
        if os.name == "nt":
            try:
                native = getattr(qr_win, "native", None)
                if native is not None and getattr(native, "Handle", None) is not None:
                    h = int(native.Handle.ToInt64())
                    if h:
                        qr_hwnd_box["hwnd"] = h
                        return h
            except Exception:
                pass
            try:
                h = int(ctypes.windll.user32.FindWindowW(None, QR_TITLE) or 0)
                if h:
                    qr_hwnd_box["hwnd"] = h
                    return h
            except Exception:
                pass
        return 0

    def _hide_qr_async() -> None:
        """Strictly non-blocking Win32 SW_HIDE — NEVER deadlocks inside FormClosing / WM_CLOSE."""
        if os.name == "nt":
            hwnd = _get_qr_hwnd()
            if hwnd:
                try:
                    ctypes.windll.user32.ShowWindowAsync(hwnd, 0)  # SW_HIDE
                    return
                except Exception:
                    pass
        try:
            qr_win.hide()
        except Exception:
            pass

    def _show_qr_window() -> None:
        """Re-open Server & QR Window from main dashboard cleanly without blocking HTTP or UI thread."""
        if exiting["flag"]:
            return

        def _do_show() -> None:
            if exiting["flag"]:
                return
            if os.name == "nt":
                hwnd = _get_qr_hwnd()
                if hwnd:
                    try:
                        user32 = ctypes.windll.user32
                        user32.ShowWindowAsync(hwnd, 5)  # SW_SHOW
                        user32.ShowWindowAsync(hwnd, 9)  # SW_RESTORE
                        user32.SetForegroundWindow(hwnd)
                        return
                    except Exception:
                        pass
            try:
                qr_win.show()
                qr_win.restore()
            except Exception:
                pass

        threading.Thread(target=_do_show, daemon=True, name="traybeam-show-qr").start()

    cafe_server.set_show_launcher_callback(_show_qr_window)

    # Closing the QR window ONLY hides it asynchronously — NEVER call qr_win.hide() synchronously inside closing event!
    def _on_qr_closing() -> bool:
        if exiting["flag"]:
            return True
        threading.Timer(0.02, _hide_qr_async).start()
        return False

    qr_win.events.closing += _on_qr_closing

    # Closing the main Management window initiates instant non-blocking shutdown (zero UI freeze!).
    def _on_main_closing() -> bool:
        exiting["flag"] = True
        _begin_async_shutdown()
        return True

    def _on_main_closed() -> None:
        _begin_async_shutdown()
        # Only hide/signal qr_win asynchronously; never call qr_win.destroy() synchronously inside closed handler!
        def _hide_qr() -> None:
            try:
                qr_win.hide()
            except Exception:
                pass
        threading.Thread(target=_hide_qr, daemon=True).start()

    main_win.events.closing += _on_main_closing
    main_win.events.closed += _on_main_closed

    def _on_started() -> None:
        _apply_win_icon(main_win, ico_path, MAIN_TITLE)
        _apply_win_icon(qr_win, ico_path, QR_TITLE)

    webview.start(_on_started, ssl=True, private_mode=False)


if __name__ == "__main__":
    main()
