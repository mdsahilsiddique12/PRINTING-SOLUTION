"""
One-command compiler for TrayBeamCafe-Setup.exe using Inno Setup 6 (ISCC.exe).
Run after build_cafe_exe.py: python cyber-cafe-edition/installer/build_installer.py
Output: releases/TrayBeamCafe-Setup.exe
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

INSTALLER_DIR = Path(__file__).resolve().parent
ISS_PATH = INSTALLER_DIR / "TrayBeamCafe.iss"
OUT_SETUP = INSTALLER_DIR.parent.parent / "releases" / "TrayBeamCafe-Setup.exe"


def _find_iscc() -> Path | None:
    local = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        Path(local) / "Programs" / "Inno Setup 6" / "ISCC.exe",
        Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
        Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
    ]
    for c in candidates:
        if c.is_file():
            return c
    return None


def main() -> None:
    iscc = _find_iscc()
    if not iscc:
        print("[ERROR] Inno Setup 6 (ISCC.exe) not found. Install via: winget install JRSoftware.InnoSetup")
        sys.exit(1)
    res = subprocess.run([str(iscc), str(ISS_PATH)], cwd=str(INSTALLER_DIR))
    if res.returncode != 0:
        sys.exit(res.returncode)
    if OUT_SETUP.is_file():
        mb = OUT_SETUP.stat().st_size / (1024 * 1024)
        print(f"\n[SUCCESS] Built installer: {OUT_SETUP} ({mb:.1f} MB)")


if __name__ == "__main__":
    main()
