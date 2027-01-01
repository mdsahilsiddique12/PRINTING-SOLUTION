"""
TrayBeam Cyber Cafe Edition — MSIX-Safe Path & Install Mode Helper

Separates strictly read-only install/package files (APP_DIR / RESOURCE_DIR)
from writable per-user runtime data (%LOCALAPPDATA%\\TrayBeamCafe).

Preserves %LOCALAPPDATA%\\TrayBeamCafe so existing café installations never
lose their SQLite DB, Owner/Staff PINs, certificates, or license state.
"""

from __future__ import annotations

import ctypes
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

APPMODEL_ERROR_NO_PACKAGE = 15700
ERROR_INSUFFICIENT_BUFFER = 122


def is_msix() -> bool:
    """Reliably detect Microsoft Store / MSIX package identity on Windows.

    Requires getattr(sys, 'frozen', False) so running source code via Microsoft
    Store Python (python.exe) never falsely reports TrayBeam as an MSIX app.
    Uses kernel32.GetCurrentPackageFullName rather than env vars.
    """
    if os.name != "nt":
        return False
    if os.environ.get("TRAYBEAM_FORCE_MSIX") == "1":
        return True
    if not getattr(sys, "frozen", False):
        return False
    try:
        length = ctypes.c_uint32(0)
        rc = ctypes.windll.kernel32.GetCurrentPackageFullName(ctypes.byref(length), None)
        return rc in (0, ERROR_INSUFFICIENT_BUFFER)
    except Exception:
        return bool(os.environ.get("PackageFamilyName"))


def get_app_dir() -> Path:
    """Return directory containing the executable (or source folder in dev)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def get_resource_dir() -> Path:
    """Return bundled read-only resource root (PyInstaller _MEIPASS or APP_DIR)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass).resolve()
    return get_app_dir()


def get_data_dir() -> Path:
    """Return writable user data directory (%LOCALAPPDATA%\\TrayBeamCafe).

    Supports intentional '.portable' marker next to non-MSIX EXEs only.
    MSIX packages are strictly read-only inside WindowsApps so they ALWAYS
    use %LOCALAPPDATA%\\TrayBeamCafe.
    """
    if getattr(sys, "frozen", False):
        exe_dir = get_app_dir()
        if not is_msix() and (exe_dir / ".portable").is_file():
            return exe_dir
        local_app = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if local_app:
            data_dir = Path(local_app) / "TrayBeamCafe"
            data_dir.mkdir(parents=True, exist_ok=True)
            return data_dir
        fallback = Path.home() / "TrayBeamCafe"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback
    return Path(__file__).resolve().parent


def get_default_watched_dir() -> Path:
    """Return default user-visible watched folder inside Documents."""
    watched = Path.home() / "Documents" / "TrayBeam Watched"
    watched.mkdir(parents=True, exist_ok=True)
    (watched / "processed").mkdir(exist_ok=True)
    return watched


def find_bundled_bin(exe_name: str, extra_dirs: tuple[Path, ...] = (), min_bytes: int = 100_000) -> Path | None:
    """Locate a bundled helper binary (cloudflared.exe, SumatraPDF.exe) safely
    across MSIX --onedir, PyInstaller --onefile, user data dir, and PATH."""
    candidates: list[Path] = [
        get_resource_dir() / "bin" / exe_name,
        get_app_dir() / "bin" / exe_name,
        get_data_dir() / "bin" / exe_name,
    ]
    for d in extra_dirs:
        if d is not None:
            candidates.append(Path(d) / "bin" / exe_name)
    for p in candidates:
        try:
            if p.is_file() and p.stat().st_size >= min_bytes:
                return p
        except OSError:
            continue
    found = shutil.which(exe_name)
    if found:
        fp = Path(found)
        try:
            if fp.is_file():
                return fp
        except OSError:
            pass
    return None


def get_store_config() -> dict[str, Any]:
    """Read optional store_config.json bundled alongside the app."""
    for root in (get_resource_dir(), get_app_dir(), get_data_dir()):
        cfg = root / "store_config.json"
        if cfg.is_file():
            try:
                data = json.loads(cfg.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
    return {}


def get_store_product_id() -> str:
    """Return the 12-character Microsoft Store Product ID if configured."""
    env_id = str(os.environ.get("TRAYBEAM_STORE_PRODUCT_ID") or "").strip()
    if env_id and not env_id.upper().startswith("YOUR_"):
        return env_id
    cfg_id = str(get_store_config().get("store_product_id") or "").strip()
    if cfg_id and not cfg_id.upper().startswith("YOUR_"):
        return cfg_id
    return ""


def get_install_mode() -> str:
    """Return 'msix' for Microsoft Store builds or 'standalone' for direct EXE."""
    return "msix" if is_msix() else "standalone"


APP_DIR = get_app_dir()
RESOURCE_DIR = get_resource_dir()
DATA_ROOT = get_data_dir()
