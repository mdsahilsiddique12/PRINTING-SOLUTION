"""
LANPulse Cyber Café & Print Shop Edition — Native Embedded Desktop App (Edge WebView2)
- Renders the full Counter Control Studio directly INSIDE the EXE window — NO external browser!
- Proper multi-resolution LANPulse logo icon on EXE, window titlebar, and Windows taskbar.
- Built-in First-Time Setup screen (Shop Name, Owner PIN, Staff PIN) right inside the window.
- Auto-starts HTTPS (:8444 Admin/Wi-Fi LAN) + isolated Kiosk (:8445) + Cloudflare 5G Drop tunnel.
- Cleanly accepts self-signed localhost TLS inside WebView2 via pywebview ssl=True.
- Zero PyQt5 dependency => lean single-file EXE & zero msvcp140.dll conflict.
"""

from __future__ import annotations

import ctypes
import html
import os
import sys
import threading
import time
import urllib.request
import ssl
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


def _wait_server_ready(port: int, https: bool = True, timeout: float = 10.0) -> bool:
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
        # 1) WinForms Form.Icon (pywebview edgechromium uses System.Windows.Forms.Form)
        native = getattr(window, "native", None)
        if native is not None:
            try:
                from System.Drawing import Icon as WinIcon
                native.Icon = WinIcon(str(ico_path))
                return
            except Exception:
                pass
        # 2) Fallback: Win32 WM_SETICON by window title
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


def _setup_html(default_shop: str) -> str:
    safe_shop = html.escape(default_shop or "LANPulse Print & Cyber Cafe")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width,initial-scale=1.0" />
<title>{APP_TITLE}</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; min-height: 100vh; display: grid; place-items: center; padding: 24px;
    background: #252932; color: #eef0f4;
    font-family: "Segoe UI", system-ui, Arial, sans-serif;
  }}
  .card {{
    width: 100%; max-width: 440px; padding: 30px 28px; border-radius: 4px;
    background: #2c313c; border: 1px solid #3e4554; border-top: 4px solid #ff4a1c;
    box-shadow: 10px 10px 24px rgba(13,16,22,.58), -6px -6px 16px rgba(64,72,88,.25);
  }}
  .brand {{ display: flex; align-items: center; gap: 10px; margin-bottom: 14px; }}
  .dot {{ width: 14px; height: 14px; border-radius: 3px; background: #ff4a1c; box-shadow: 0 0 10px rgba(255,74,28,.55); }}
  .tag {{ font-family: Consolas, monospace; font-size: 11px; font-weight: 700; letter-spacing: .12em; color: #ff4a1c; }}
  h1 {{ margin: 0 0 6px; font-size: 22px; letter-spacing: -.02em; }}
  p {{ margin: 0 0 18px; font-size: 13px; color: #9ea7b5; line-height: 1.5; }}
  label {{ display: block; font-family: Consolas, monospace; font-size: 11px; font-weight: 700; color: #9ea7b5; letter-spacing: .06em; text-transform: uppercase; margin: 12px 0 5px; }}
  input {{
    width: 100%; padding: 10px 12px; border-radius: 3px; border: 1px solid #3e4554;
    background: #1f232b; color: #eef0f4; font-size: 14px; font-weight: 600; outline: none;
  }}
  input:focus {{ border-color: #ff4a1c; }}
  .err {{ color: #ff6b81; font-family: Consolas, monospace; font-size: 12px; min-height: 18px; margin-top: 10px; }}
  button {{
    width: 100%; margin-top: 12px; padding: 12px 16px; border: none; border-radius: 3px;
    background: linear-gradient(135deg, #ff5d30, #d93810); color: #fff;
    font-family: Consolas, monospace; font-size: 13px; font-weight: 700; letter-spacing: .06em;
    text-transform: uppercase; cursor: pointer;
  }}
  button:hover {{ filter: brightness(1.06); }}
  button:disabled {{ opacity: .55; cursor: wait; }}
  .foot {{ margin-top: 14px; text-align: center; font-family: Consolas, monospace; font-size: 10px; color: #828b99; }}
</style>
</head>
<body>
  <div class="card">
    <div class="brand"><span class="dot"></span><span class="tag">LANPULSE.CAFE // FIRST-TIME SETUP</span></div>
    <h1>Configure Your Counter</h1>
    <p>Choose your own Owner PIN (full control) and Staff PIN (print &amp; dropzone only). No black CMD window or random PINs.</p>
    <label for="shop">Shop Name</label>
    <input id="shop" value="{safe_shop}" maxlength="60" />
    <label for="opin">Owner PIN (4–8 digits)</label>
    <input id="opin" type="password" inputmode="numeric" maxlength="8" placeholder="e.g. 246810" />
    <label for="spin">Staff PIN (4–8 digits)</label>
    <input id="spin" type="password" inputmode="numeric" maxlength="8" placeholder="e.g. 1234" />
    <div id="err" class="err"></div>
    <button id="go">Save PINs &amp; Launch Counter →</button>
    <div class="foot">RUNS LOCALLY IN THIS WINDOW · ZERO BROWSER REQUIRED</div>
  </div>
<script>
  const btn = document.getElementById("go");
  const err = document.getElementById("err");
  btn.addEventListener("click", async () => {{
    err.textContent = "";
    btn.disabled = true;
    btn.textContent = "Starting Counter Server...";
    try {{
      const res = await window.pywebview.api.complete_setup(
        document.getElementById("shop").value.trim(),
        document.getElementById("opin").value.trim(),
        document.getElementById("spin").value.trim()
      );
      if (!res.ok) {{
        err.textContent = res.message || "Please check your PINs.";
        btn.disabled = false;
        btn.textContent = "Save PINs & Launch Counter →";
      }}
    }} catch (e) {{
      err.textContent = String(e);
      btn.disabled = false;
      btn.textContent = "Save PINs & Launch Counter →";
    }}
  }});
</script>
</body>
</html>"""


class CafeAppBridge:
    def __init__(self, controller: cafe_server.EmbeddedCafeController, tunnel: tunnel_manager.QuickTunnelManager) -> None:
        self.controller = controller
        self.tunnel = tunnel
        self.window = None

    def complete_setup(self, shop_name: str, owner_pin: str, staff_pin: str) -> dict:
        if shop_name:
            cafe_server.db.update_settings({"shop_name": shop_name})
        ok, msg = cafe_server.auth.complete_initial_setup(owner_pin, staff_pin)
        if not ok:
            return {"ok": False, "message": msg}
        sso_url = self.controller.admin_sso_url()
        if self.window is not None:
            threading.Thread(
                target=lambda: (time.sleep(0.15), self.window.load_url(sso_url)),
                daemon=True,
            ).start()
        return {"ok": True}

    def run_firewall_setup(self) -> dict:
        ok, msg = tunnel_manager.apply_cafe_firewall_uac(admin_port=ADMIN_PORT, kiosk_port=KIOSK_PORT)
        return {"ok": ok, "message": msg}


def _start_backend(controller: cafe_server.EmbeddedCafeController, tunnel: tunnel_manager.QuickTunnelManager) -> tuple[bool, str]:
    ok, info = controller.start(https=True, port=ADMIN_PORT, kiosk_port=KIOSK_PORT)
    if not ok:
        return False, info
    _wait_server_ready(ADMIN_PORT, https=True, timeout=10.0)
    # Auto-start Cloudflare 5G Drop Quick Tunnel alongside Café Wi-Fi LAN (dual-mode!)
    try:
        tunnel.start(
            on_url=lambda u: controller.set_tunnel_url(u),
            on_status=lambda st, m: controller.set_tunnel_url(m if st == "live" else ""),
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
    bridge = CafeAppBridge(controller, tunnel)

    ok, err_info = _start_backend(controller, tunnel)
    needs_setup = cafe_server.auth.needs_setup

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

    if needs_setup:
        shop = cafe_server.db.get_settings().get("shop_name", "LANPulse Print & Cyber Cafe")
        win = webview.create_window(
            APP_TITLE,
            html=_setup_html(shop),
            js_api=bridge,
            width=1280,
            height=820,
            min_size=(900, 620),
            background_color="#252932",
        )
    else:
        win = webview.create_window(
            APP_TITLE,
            url=controller.admin_sso_url(),
            js_api=bridge,
            width=1360,
            height=840,
            min_size=(920, 620),
            background_color="#252932",
        )

    bridge.window = win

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

    def _on_started() -> None:
        _apply_win_icon(win, ico_path)

    webview.start(_on_started, ssl=True, private_mode=False)


if __name__ == "__main__":
    main()
