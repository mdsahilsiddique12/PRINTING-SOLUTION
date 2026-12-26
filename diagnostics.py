"""
LANPulse System Diagnostics, Direct Windows Fix Helpers & Offline QR Generator
- Checks Wi-Fi Network Profile (Private vs Public), Firewall Rules, Printers, Local IP & SSL Cert.
- Provides one-click elevated UAC fixes (no manual right-click .bat required!) and direct Windows Settings links.
- Generates crisp offline QR codes using `qrcode`.
"""

from __future__ import annotations

import ctypes
import io
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from PIL import Image

import print_engine
from security import CERT_FILE, KEY_FILE, get_local_ips


def _run_hidden(cmd: list[str], timeout: int = 8) -> tuple[int, str, str]:
    flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=flags,
        )
        return res.returncode, res.stdout or "", res.stderr or ""
    except Exception as e:
        return -1, "", str(e)


def is_admin() -> bool:
    if os.name != "nt":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _run_elevated(exe: str, params: str) -> tuple[bool, str]:
    """Launch a Windows command with UAC administrator prompt."""
    if os.name != "nt":
        return False, "Elevation is only supported on Windows."
    try:
        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
        if rc > 32:
            return True, "Administrator action launched. Approve the UAC prompt if shown."
        return False, "Elevation cancelled or denied."
    except Exception as e:
        return False, f"Could not elevate: {e}"


def get_wifi_profiles() -> list[dict[str, str]]:
    """Inspect Windows network connection profiles (Private vs Public)."""
    rc, out, _ = _run_hidden(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            "Get-NetConnectionProfile | Select-Object Name,InterfaceAlias,NetworkCategory | ConvertTo-Json -Compress",
        ],
        timeout=10,
    )
    if rc != 0 or not out.strip():
        return []
    try:
        parsed = json.loads(out)
        if isinstance(parsed, dict):
            parsed = [parsed]
        return [
            {
                "name": str(p.get("Name", "")),
                "interface": str(p.get("InterfaceAlias", "")),
                "category": str(p.get("NetworkCategory", "")),
            }
            for p in parsed
        ]
    except Exception:
        return []


def check_firewall_rules(http_port: int = 5050, https_port: int = 8443) -> dict[str, Any]:
    """Check whether LANPulse inbound rules exist in Windows Firewall."""
    rc_h, out_h, _ = _run_hidden(
        ["netsh", "advfirewall", "firewall", "show", "rule", "name=LANPulse HTTP (5050)"]
    )
    rc_s, out_s, _ = _run_hidden(
        ["netsh", "advfirewall", "firewall", "show", "rule", "name=LANPulse HTTPS (8443)"]
    )
    http_ok = rc_h == 0 and f"LocalPort" in out_h or str(http_port) in out_h
    https_ok = rc_s == 0 and f"LocalPort" in out_s or str(https_port) in out_s
    # Also handle custom ports cleanly
    if not (http_ok and https_ok):
        rc_a, out_a, _ = _run_hidden(
            ["netsh", "advfirewall", "firewall", "show", "rule", "name=LANPulse"]
        )
        if rc_a == 0 and "LANPulse" in out_a:
            http_ok = http_ok or str(http_port) in out_a
            https_ok = https_ok or str(https_port) in out_a
    return {
        "http_rule": bool(http_ok),
        "https_rule": bool(https_ok),
        "ok": bool(http_ok and https_ok),
    }


def fix_firewall_rules(http_port: int = 5050, https_port: int = 8443) -> tuple[bool, str]:
    """Add/refresh Private-network Windows Firewall rules via a single UAC prompt."""
    script = (
        f'netsh advfirewall firewall delete rule name="LANPulse HTTP ({http_port})" >nul 2>&1 & '
        f'netsh advfirewall firewall delete rule name="LANPulse HTTPS ({https_port})" >nul 2>&1 & '
        f'netsh advfirewall firewall add rule name="LANPulse HTTP ({http_port})" dir=in action=allow protocol=TCP localport={http_port} profile=private & '
        f'netsh advfirewall firewall add rule name="LANPulse HTTPS ({https_port})" dir=in action=allow protocol=TCP localport={https_port} profile=private'
    )
    if is_admin():
        rc, _, err = _run_hidden(["cmd.exe", "/c", script], timeout=15)
        if rc == 0:
            return True, f"Firewall rules enabled for Private Wi-Fi (ports {http_port}, {https_port})."
        return False, err or "Failed to update firewall rules."
    return _run_elevated("cmd.exe", f"/c {script}")


def fix_wifi_private(interface_alias: str | None = None) -> tuple[bool, str]:
    """Switch active Public Wi-Fi/Ethernet profile to Private so LAN devices can connect."""
    if interface_alias:
        safe_alias = interface_alias.replace("'", "''")
        ps = f"Set-NetConnectionProfile -InterfaceAlias '{safe_alias}' -NetworkCategory Private"
    else:
        ps = "Get-NetConnectionProfile | Where-Object { $_.NetworkCategory -eq 'Public' } | Set-NetConnectionProfile -NetworkCategory Private"

    if is_admin():
        rc, _, err = _run_hidden(["powershell", "-NoProfile", "-Command", ps], timeout=12)
        if rc == 0:
            return True, "Network profile switched to Private!"
        return False, err or "Could not change network profile."
    return _run_elevated("powershell.exe", f"-NoProfile -Command \"{ps}\"")


def open_windows_setting(target: str) -> tuple[bool, str]:
    """Open the exact Windows Settings page or system tool directly."""
    mapping = {
        "wifi": ("ms-settings:network-wifi", "Opened Wi-Fi settings."),
        "network": ("ms-settings:network-status", "Opened Network status settings."),
        "printers": ("ms-settings:printers", "Opened Printers & Scanners settings."),
        "hotspot": ("ms-settings:network-mobilehotspot", "Opened Mobile Hotspot settings."),
        "firewall": ("wf.msc", "Opened Windows Defender Firewall."),
        "firewall_settings": ("ms-settings:windowsdefender", "Opened Windows Security."),
    }
    entry = mapping.get(target.lower().strip())
    if not entry:
        return False, f"Unknown setting target: {target}"
    uri, msg = entry
    try:
        os.startfile(uri)  # type: ignore[attr-defined]
        return True, msg
    except Exception as e:
        return False, f"Could not open {target}: {e}"


def run_all_diagnostics(http_port: int = 5050, https_port: int = 8443) -> dict[str, Any]:
    """Return structured health checks with actionable direct fix buttons."""
    checks: list[dict[str, Any]] = []

    # 1. Local IP / Wi-Fi link check
    ips = get_local_ips()
    has_lan_ip = any(not ip.startswith("127.") for ip in ips)
    checks.append(
        {
            "id": "network_ip",
            "title": "Local Wi-Fi / LAN IP",
            "status": "ok" if has_lan_ip else "error",
            "detail": f"Connected: {', '.join(ips)}" if has_lan_ip else "No Wi-Fi or hotspot IP detected.",
            "fix_action": None if has_lan_ip else "open_wifi",
            "fix_label": "Open Wi-Fi Settings",
            "open_target": "wifi",
        }
    )

    # 2. Network Category (Private vs Public)
    profiles = get_wifi_profiles()
    public_profiles = [p for p in profiles if p["category"].lower() == "public"]
    if not profiles:
        checks.append(
            {
                "id": "wifi_profile",
                "title": "Wi-Fi Network Profile",
                "status": "warn",
                "detail": "Could not detect active network profile.",
                "fix_action": "open_wifi",
                "fix_label": "Open Wi-Fi Settings",
                "open_target": "wifi",
            }
        )
    elif public_profiles:
        names = ", ".join(p["name"] or p["interface"] for p in public_profiles)
        checks.append(
            {
                "id": "wifi_profile",
                "title": "Wi-Fi Profile is Public (Blocks Devices!)",
                "status": "error",
                "detail": f"'{names}' is set to Public. Switch to Private so your phone can reach this PC.",
                "fix_action": "fix_wifi_private",
                "fix_label": "Switch to Private",
                "open_target": "wifi",
            }
        )
    else:
        names = ", ".join(p["name"] or p["interface"] for p in profiles)
        checks.append(
            {
                "id": "wifi_profile",
                "title": "Wi-Fi Network Profile",
                "status": "ok",
                "detail": f"'{names}' is Private (ready for local sharing).",
                "fix_action": None,
                "fix_label": "Wi-Fi Settings",
                "open_target": "wifi",
            }
        )

    # 3. Windows Firewall Rules
    fw = check_firewall_rules(http_port, https_port)
    checks.append(
        {
            "id": "firewall",
            "title": "Windows Firewall Access",
            "status": "ok" if fw["ok"] else "error",
            "detail": (
                f"Ports {http_port} & {https_port} allowed on Private Wi-Fi."
                if fw["ok"]
                else f"LANPulse rule missing — click Fix Firewall to allow phones on Private Wi-Fi."
            ),
            "fix_action": None if fw["ok"] else "fix_firewall",
            "fix_label": "Fix Firewall (Admin)",
            "open_target": "firewall",
        }
    )

    # 4. Printers
    printers = print_engine.list_printers()
    physical = [p for p in printers if not p["is_virtual"]]
    if physical:
        checks.append(
            {
                "id": "printers",
                "title": "Physical Printer Ready",
                "status": "ok",
                "detail": f"{len(physical)} physical printer(s): {', '.join(p['name'] for p in physical[:2])}",
                "fix_action": None,
                "fix_label": "Printers Settings",
                "open_target": "printers",
            }
        )
    else:
        checks.append(
            {
                "id": "printers",
                "title": "Only Virtual Printers Found",
                "status": "warn",
                "detail": f"{len(printers)} virtual printer(s) only (e.g. Print to PDF). Connect a USB/Wi-Fi printer for silent printing.",
                "fix_action": "open_printers",
                "fix_label": "Open Printers",
                "open_target": "printers",
            }
        )

    # 5. SSL Certificate
    cert_ok = CERT_FILE.exists() and KEY_FILE.exists()
    checks.append(
        {
            "id": "ssl_cert",
            "title": "Local HTTPS Certificate",
            "status": "ok" if cert_ok else "warn",
            "detail": "Self-signed TLS certificate ready." if cert_ok else "Will auto-generate on HTTPS start.",
            "fix_action": None if cert_ok else "regen_cert",
            "fix_label": "Generate Cert",
            "open_target": None,
        }
    )

    overall = "error" if any(c["status"] == "error" for c in checks) else (
        "warn" if any(c["status"] == "warn" for c in checks) else "ok"
    )
    return {
        "overall": overall,
        "is_admin": is_admin(),
        "lan_ips": ips,
        "checks": checks,
    }


def generate_qr_image(data: str, box_size: int = 8) -> Image.Image:
    """Generate a high-contrast PIL QR image completely offline."""
    import qrcode

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=box_size,
        border=2,
    )
    qr.add_data(data)
    qr.make(fit=True)
    return qr.make_image(fill_color="#0f172a", back_color="#ffffff").convert("RGB")


def generate_qr_png_bytes(data: str, box_size: int = 8) -> bytes:
    img = generate_qr_image(data, box_size=box_size)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
