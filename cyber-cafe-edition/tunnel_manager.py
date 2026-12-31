"""
TrayBeam Cyber Cafe Edition — 2-Mode Connectivity Controller
Mode 1: '5g_drop' — Cloudflare Quick Tunnel (zero account, zero domain, valid green-lock HTTPS)
        pointing STRICTLY to the isolated Kiosk-Only local port (127.0.0.1:8445).
Mode 2: 'wifi'    — Local Café Wi-Fi / Windows Mobile Hotspot (full LAN speed for 100 MB+ files)
        with optional Windows Firewall subnet lock blocking 192.168.137.0/24 from jumping to the café LAN.
"""

from __future__ import annotations

import ctypes
import os
import re
import shutil
import ssl
import subprocess
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

CLOUDFLARED_URL = (
    "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe"
)
TRYCLOUDFLARE_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


def find_cloudflared(base_dir: Path) -> Path | None:
    local_bin = base_dir / "bin" / "cloudflared.exe"
    if local_bin.is_file() and local_bin.stat().st_size > 1_000_000:
        return local_bin
    sys_bin = shutil.which("cloudflared")
    if sys_bin:
        return Path(sys_bin)
    return None


def _build_ssl_context() -> ssl.SSLContext:
    """Use certifi's Mozilla CA bundle when available so Windows Python verifies GitHub TLS cleanly."""
    try:
        import certifi  # type: ignore

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def download_cloudflared(
    base_dir: Path,
    on_progress: Callable[[str], None] | None = None,
) -> Path:
    """Download official cloudflared.exe (no account/login needed for Quick Tunnels).
    Always keeps TLS certificate verification ENABLED (certifi -> Windows curl.exe Schannel fallback)."""
    bin_dir = base_dir / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    target = bin_dir / "cloudflared.exe"
    part = bin_dir / "cloudflared.exe.part"
    if on_progress:
        on_progress("Downloading official cloudflared helper (one-time)...")

    def _download_with_urllib() -> None:
        req = urllib.request.Request(CLOUDFLARED_URL, headers={"User-Agent": "TrayBeam-Cafe/2.0"})
        ctx = _build_ssl_context()
        with urllib.request.urlopen(req, timeout=120, context=ctx) as resp, open(part, "wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if on_progress and total > 0:
                    pct = min(100, int(done * 100 / total))
                    on_progress(f"Downloading cloudflared... {pct}% ({done // (1024 * 1024)} MB)")

    def _download_with_curl() -> None:
        curl_exe = shutil.which("curl.exe") or shutil.which("curl")
        if not curl_exe:
            raise RuntimeError("curl.exe not found on system.")
        if on_progress:
            on_progress("Downloading cloudflared using Windows TLS store...")
        flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
        res = subprocess.run(
            [curl_exe, "-fsSL", "--retry", "2", "-o", str(part), CLOUDFLARED_URL],
            capture_output=True,
            text=True,
            timeout=180,
            creationflags=flags,
        )
        if res.returncode != 0:
            raise RuntimeError((res.stderr or res.stdout or "curl download failed").strip()[:220])

    try:
        try:
            _download_with_urllib()
        except (ssl.SSLError, urllib.error.URLError) as first_err:
            # Windows Python's OpenSSL store sometimes lacks an issuer CA present in Windows Schannel
            # (e.g. antivirus/ISP inspection or fresh Python install). Fall back to native curl.exe (verified TLS).
            if "CERTIFICATE_VERIFY_FAILED" in str(first_err) or isinstance(first_err, ssl.SSLError):
                _download_with_curl()
            else:
                raise
        if not part.exists() or part.stat().st_size < 1_000_000:
            raise RuntimeError("Downloaded cloudflared binary was incomplete.")
        if target.exists():
            target.unlink()
        part.rename(target)
        return target
    except Exception:
        try:
            part.unlink(missing_ok=True)
        except Exception:
            pass
        raise


class QuickTunnelManager:
    """Manages a single Cloudflare Quick Tunnel targeting ONLY the local kiosk-only port."""

    def __init__(self, base_dir: Path, local_kiosk_port: int = 8445) -> None:
        self.base_dir = base_dir
        self.local_kiosk_port = int(local_kiosk_port)
        self._proc: subprocess.Popen | None = None
        self._stop_evt = threading.Event()
        self.public_url: str = ""
        self.status: str = "stopped"  # stopped | downloading | starting | live | error
        self.last_error: str = ""

    def is_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def start(
        self,
        on_url: Callable[[str], None] | None = None,
        on_status: Callable[[str, str], None] | None = None,
        auto_download: bool = True,
        named_token: str = "",
        public_url: str = "",
    ) -> None:
        if self.is_running() and self.public_url:
            if on_url:
                on_url(self.public_url)
            return
        self.stop()
        self._stop_evt.clear()
        self.last_error = ""
        self.public_url = ""
        token_clean = (named_token or "").strip()
        fixed_url = (public_url or "").strip().rstrip("/")

        def _worker() -> None:
            def _set(st: str, msg: str = "") -> None:
                self.status = st
                if st == "error":
                    self.last_error = msg
                if on_status:
                    on_status(st, msg)

            exe = find_cloudflared(self.base_dir)
            if exe is None:
                if not auto_download:
                    _set("error", "cloudflared helper not installed yet.")
                    return
                try:
                    _set("downloading", "Downloading official cloudflared helper (one-time)...")
                    exe = download_cloudflared(
                        self.base_dir,
                        on_progress=lambda m: _set("downloading", m),
                    )
                except Exception as e:
                    _set("error", f"Could not download cloudflared: {e}")
                    return

            if self._stop_evt.is_set():
                _set("stopped", "")
                return

            if token_clean:
                _set("starting", "Connecting permanent domain tunnel...")
                cmd = [str(exe), "tunnel", "--no-autoupdate", "run", "--token", token_clean]
            else:
                _set("starting", "Starting encrypted 5G Drop HTTPS tunnel...")
                cmd = [
                    str(exe),
                    "tunnel",
                    "--no-autoupdate",
                    "--url",
                    f"http://127.0.0.1:{self.local_kiosk_port}",
                ]
            creationflags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
            try:
                self._proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=creationflags,
                )
            except Exception as e:
                _set("error", f"Could not start cloudflared: {e}")
                return

            assert self._proc.stdout is not None
            live_marked = False
            last_lines: list[str] = []
            for line in self._proc.stdout:
                if self._stop_evt.is_set():
                    break
                ln = line.strip()
                if ln:
                    last_lines.append(ln)
                    if len(last_lines) > 8:
                        last_lines.pop(0)
                if token_clean:
                    if not live_marked and (
                        "Registered tunnel connection" in ln
                        or ("registered" in ln.lower() and "connection" in ln.lower())
                    ):
                        live_marked = True
                        target_u = fixed_url if fixed_url.startswith("https://") else "https://custom-tunnel"
                        self.public_url = target_u
                        _set("live", target_u)
                        if on_url:
                            on_url(target_u)
                    continue
                m = TRYCLOUDFLARE_RE.search(line)
                if m and not self.public_url:
                    self.public_url = m.group(0)
                    _set("live", self.public_url)
                    if on_url:
                        on_url(self.public_url)

            if not self._stop_evt.is_set():
                if not self.public_url:
                    err_msg = last_lines[-1] if last_lines else "Tunnel closed before connecting. Check internet/token."
                    _set("error", err_msg[:220])
                else:
                    _set("stopped", "")

        threading.Thread(target=_worker, daemon=True).start()

    def stop(self, timeout: float = 1.0) -> None:
        self._stop_evt.set()
        proc = self._proc
        self._proc = None
        if proc is not None:
            pid = getattr(proc, "pid", None)
            try:
                proc.terminate()
                proc.wait(timeout=timeout)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
                if os.name == "nt" and pid:
                    try:
                        subprocess.run(
                            ["taskkill", "/F", "/T", "/PID", str(int(pid))],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            timeout=2.0,
                            creationflags=0x08000000,  # CREATE_NO_WINDOW
                        )
                    except Exception:
                        pass
        self.public_url = ""
        self.status = "stopped"


def apply_cafe_firewall_uac(admin_port: int = 8444, kiosk_port: int = 8445) -> tuple[bool, str]:
    """
    One-click UAC Firewall setup:
    1. Allows Private LAN access to Cyber Cafe port (8444) for Staff/Owner & fast Wi-Fi uploads.
    2. Allows Windows Hotspot clients (192.168.137.0/24) to reach ONLY the kiosk ports (8444/8445).
    3. Adds Windows Firewall rules preventing hotspot subnet clients from jumping to private LAN subnets.
    """
    if os.name != "nt":
        return False, "Firewall setup is Windows-only."
    cmds = [
        'netsh advfirewall firewall delete rule name="TrayBeam Cyber Cafe (8444)" >nul 2>&1',
        f'netsh advfirewall firewall add rule name="TrayBeam Cyber Cafe (8444)" dir=in action=allow protocol=TCP localport={int(admin_port)} profile=private',
        'netsh advfirewall firewall delete rule name="TrayBeam Hotspot Kiosk (8444)" >nul 2>&1',
        f'netsh advfirewall firewall add rule name="TrayBeam Hotspot Kiosk (8444)" dir=in action=allow protocol=TCP localport={int(admin_port)} remoteip=192.168.137.0/24 localip=192.168.137.1',
        'netsh advfirewall firewall delete rule name="TrayBeam Hotspot Kiosk (8445)" >nul 2>&1',
        f'netsh advfirewall firewall add rule name="TrayBeam Hotspot Kiosk (8445)" dir=in action=allow protocol=TCP localport={int(kiosk_port)} remoteip=192.168.137.0/24 localip=192.168.137.1',
        'netsh advfirewall firewall delete rule name="TrayBeam Block Hotspot to Cafe LAN" >nul 2>&1',
        # Exclude 192.168.137.0/24 so Hotspot clients can still reach the host gateway/kiosk (192.168.137.1)
        # while remaining strictly blocked from every other private LAN subnet (192.168.1.x, 192.168.29.x, 10.x, 172.16.x).
        'netsh advfirewall firewall add rule name="TrayBeam Block Hotspot to Cafe LAN" dir=in action=block remoteip=192.168.137.0/24 localip=192.168.0.0-192.168.136.255,192.168.138.0-192.168.255.255,10.0.0.0/8,172.16.0.0/12',
    ]
    joined = " & ".join(cmds)
    try:
        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", "cmd.exe", f"/c {joined}", None, 1)
        if rc > 32:
            return (
                True,
                "Firewall & Hotspot Isolation setup launched!\n"
                "Approve the Windows UAC prompt to allow Wi-Fi printing and block hotspot guests from your main café LAN.",
            )
        return False, "Administrator prompt was cancelled."
    except Exception as e:
        return False, str(e)


def open_windows_hotspot_settings() -> bool:
    if os.name != "nt":
        return False
    try:
        os.startfile("ms-settings:network-mobilehotspot")  # type: ignore[attr-defined]
        return True
    except Exception:
        return False
