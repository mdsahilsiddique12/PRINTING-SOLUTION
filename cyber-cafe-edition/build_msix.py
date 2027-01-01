"""
TrayBeam Cyber Cafe — Microsoft Store MSIX Builder & Asset Generator

Usage:
  1. Generate Store PNG assets only:
       python cyber-cafe-edition/build_msix.py --assets-only
  2. Stage full MSIX (--onedir) package folder + AppxManifest.xml:
       python cyber-cafe-edition/build_msix.py --stage-only
  3. Build full .msix package (requires Windows SDK MakeAppx.exe):
       python cyber-cafe-edition/build_msix.py --package-name <Name> --publisher "<CN=...>"

Values for --package-name and --publisher come directly from:
  Microsoft Partner Center -> Apps and games -> TrayBeam -> Product identity
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image

BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parent
RELEASES_DIR = REPO_ROOT / "releases"
MSIX_DIR = BASE_DIR / "msix"
MSIX_ASSETS_DIR = MSIX_DIR / "assets"
TEMPLATE_PATH = MSIX_DIR / "AppxManifest.template.xml"
STORE_CFG_PATH = BASE_DIR / "store_config.json"
LOGO_SRC = BASE_DIR / "assets" / "traybeam-logo.png"
ICON_PATH = BASE_DIR / "assets" / "traybeam.ico"
BG_DARK = (30, 34, 42, 255)  # #1e222a matches dashboard dark graphite


def read_app_version() -> str:
    txt = (BASE_DIR / "server.py").read_text(encoding="utf-8")
    m = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', txt, re.M)
    return m.group(1) if m else "3.2.1"


def to_msix_version(ver: str) -> str:
    nums = re.findall(r"\d+", ver)
    while len(nums) < 3:
        nums.append("0")
    return f"{nums[0]}.{nums[1]}.{nums[2]}.0"


def _paste_centered(canvas_size: tuple[int, int], logo_frac: float, transparent: bool = False) -> Image.Image:
    bg = (0, 0, 0, 0) if transparent else BG_DARK
    canvas = Image.new("RGBA", canvas_size, bg)
    logo = Image.open(LOGO_SRC).convert("RGBA")
    side = max(16, int(min(canvas_size) * logo_frac))
    logo_r = logo.resize((side, side), Image.Resampling.LANCZOS)
    x = (canvas_size[0] - side) // 2
    y = (canvas_size[1] - side) // 2
    canvas.alpha_composite(logo_r, (x, y))
    return canvas


def generate_store_assets() -> list[Path]:
    if not LOGO_SRC.is_file():
        raise FileNotFoundError(f"Missing source logo: {LOGO_SRC}")
    MSIX_ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    specs = [
        ("StoreLogo.png", (50, 50), 0.90, True),
        ("Square44x44Logo.png", (44, 44), 0.92, True),
        ("Square150x150Logo.png", (150, 150), 0.78, False),
        ("Wide310x150Logo.png", (310, 150), 0.72, False),
        ("SplashScreen.png", (620, 300), 0.52, False),
    ]
    out: list[Path] = []
    for fname, size, frac, transp in specs:
        dest = MSIX_ASSETS_DIR / fname
        _paste_centered(size, frac, transp).save(dest, "PNG")
        out.append(dest)
    return out


def find_makeappx() -> Path | None:
    found = shutil.which("MakeAppx.exe") or shutil.which("makeappx")
    if found:
        return Path(found)
    kits = Path(r"C:\Program Files (x86)\Windows Kits\10\bin")
    if kits.is_dir():
        hits = sorted(kits.rglob("makeappx.exe"), reverse=True)
        for h in hits:
            if "x64" in str(h).lower():
                return h
        if hits:
            return hits[0]
    return None


def build_onedir(stage_dir: Path) -> Path:
    """Build PyInstaller --onedir bundle (required for fast MSIX launch & clean layout)."""
    work_dir = BASE_DIR / "build_msix"
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onedir", "--windowed",
        "--name", "TrayBeamCafe",
        "--icon", str(ICON_PATH),
        "--distpath", str(work_dir / "dist"),
        "--workpath", str(work_dir / "work"),
        "--specpath", str(work_dir),
        "--add-data", f"{BASE_DIR / 'static'};static",
        "--add-data", f"{BASE_DIR / 'assets'};assets",
        "--add-data", f"{BASE_DIR / 'licenses'};licenses",
        "--add-data", f"{STORE_CFG_PATH};.",
        "--collect-all", "webview",
        "--collect-all", "pythonnet",
        "--collect-all", "clr_loader",
        "--collect-data", "certifi",
        *[
            arg
            for mod in [
                "PyQt5", "PyQt6", "PySide6", "PySide2", "tkinter",
                "cv2", "onnxruntime", "rapidocr_onnxruntime", "pytesseract",
                "pandas", "scipy", "matplotlib", "sqlalchemy", "alembic",
                "pytz", "tzdata", "babel", "pytest", "selenium", "pygame",
                "kivy", "kivymd", "ctranslate2", "faster_whisper",
                "huggingface_hub", "tokenizers", "av", "firebase_admin",
                "grpc", "google", "googleapiclient", "redis", "psycopg2",
                "asyncpg", "pyaudio", "speech_recognition", "edge_tts",
                "pyttsx3", "gtts", "reportlab", "pdf2image", "pypdf",
                "PyPDF2", "tqdm", "rich", "pygments", "docutils", "IPython",
                "jupyter", "notebook", "eel", "flask", "pyramid", "gevent",
                "trio", "torch", "torchvision", "torchaudio", "sympy",
                "sklearn", "scikit-learn",
            ]
            for arg in ("--exclude-module", mod)
        ],
        "--hidden-import", "uvicorn.logging",
        "--hidden-import", "uvicorn.loops",
        "--hidden-import", "uvicorn.loops.auto",
        "--hidden-import", "uvicorn.protocols",
        "--hidden-import", "uvicorn.protocols.http",
        "--hidden-import", "uvicorn.protocols.http.auto",
        "--hidden-import", "uvicorn.protocols.websockets",
        "--hidden-import", "uvicorn.protocols.websockets.auto",
        "--hidden-import", "uvicorn.lifespan",
        "--hidden-import", "uvicorn.lifespan.on",
        "--hidden-import", "qrcode",
        "--hidden-import", "qrcode.image.pil",
        "--hidden-import", "fitz",
        "--hidden-import", "cryptography",
        "--hidden-import", "cryptography.fernet",
        "--hidden-import", "win32print",
        "--hidden-import", "win32ui",
        "--hidden-import", "win32con",
        "--hidden-import", "win32api",
        "--hidden-import", "win32gui",
        "--hidden-import", "pyperclip",
        "--hidden-import", "pyautogui",
        "--hidden-import", "psutil",
        "--hidden-import", "comtypes",
        "--hidden-import", "bottle",
        "--hidden-import", "proxy_tools",
        str(BASE_DIR / "cafe_desktop_app.py"),
    ]
    res = subprocess.run(cmd, cwd=str(BASE_DIR))
    if res.returncode != 0:
        sys.exit(res.returncode)

    built_dir = work_dir / "dist" / "TrayBeamCafe"
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    shutil.copytree(built_dir, stage_dir)

    # Copy bundled external CLI helpers into package root bin\ (read-only inside WindowsApps)
    bin_dst = stage_dir / "bin"
    bin_dst.mkdir(parents=True, exist_ok=True)
    for exe_name in ("SumatraPDF.exe", "cloudflared.exe"):
        src = BASE_DIR / "bin" / exe_name
        if src.is_file():
            shutil.copy2(src, bin_dst / exe_name)
        else:
            print(f"[WARN] Optional helper missing and skipped: {src}")

    # Copy Store PNG visual assets
    assets_dst = stage_dir / "assets"
    assets_dst.mkdir(parents=True, exist_ok=True)
    for p in MSIX_ASSETS_DIR.glob("*.png"):
        shutil.copy2(p, assets_dst / p.name)

    shutil.rmtree(work_dir, ignore_errors=True)
    return stage_dir


def render_manifest(dest: Path, package_name: str, publisher: str, publisher_display: str, msix_ver: str) -> None:
    tpl = TEMPLATE_PATH.read_text(encoding="utf-8")
    xml = (
        tpl.replace("__PACKAGE_NAME__", package_name)
        .replace("__PUBLISHER__", publisher)
        .replace("__PUBLISHER_DISPLAY_NAME__", publisher_display)
        .replace("__VERSION__", msix_ver)
    )
    dest.write_text(xml, encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--assets-only", action="store_true", help="Only generate Store logo PNGs.")
    ap.add_argument("--stage-only", action="store_true", help="Build --onedir stage folder + manifest without running MakeAppx.")
    ap.add_argument("--package-name", default="", help="Exact Identity Name from Partner Center.")
    ap.add_argument("--publisher", default="", help="Exact Publisher CN=... from Partner Center.")
    ap.add_argument("--publisher-display", default="", help="Publisher Display Name.")
    args = ap.parse_args()

    assets = generate_store_assets()
    print(f"[OK] Generated {len(assets)} Store PNG assets in {MSIX_ASSETS_DIR}")
    if args.assets_only:
        return

    cfg = json.loads(STORE_CFG_PATH.read_text(encoding="utf-8")) if STORE_CFG_PATH.is_file() else {}
    pkg_name = args.package_name or cfg.get("store_package_name") or "TrayBeam.CyberCafe"
    publisher = args.publisher or "CN=REPLACE-WITH-PARTNER-CENTER-PUBLISHER-ID"
    pub_disp = args.publisher_display or cfg.get("store_publisher_display_name") or "Sahil Siddique"
    msix_ver = to_msix_version(read_app_version())

    stage_dir = RELEASES_DIR / "TrayBeamMSIX_Stage"
    build_onedir(stage_dir)
    render_manifest(stage_dir / "AppxManifest.xml", pkg_name, publisher, pub_disp, msix_ver)
    print(f"[OK] Staged MSIX layout at {stage_dir} (Version {msix_ver})")

    if args.stage_only:
        return

    makeappx = find_makeappx()
    out_msix = RELEASES_DIR / f"TrayBeam_{msix_ver}_x64.msix"
    if not makeappx:
        print("\n[INFO] MakeAppx.exe not found on this PC.")
        print("Install Windows SDK once with:")
        print("  winget install Microsoft.WindowsSDK.10.0.22621")
        print("Then pack with:")
        print(f'  MakeAppx.exe pack /d "{stage_dir}" /p "{out_msix}" /o')
        return

    res = subprocess.run([str(makeappx), "pack", "/d", str(stage_dir), "/p", str(out_msix), "/o"])
    if res.returncode != 0:
        sys.exit(res.returncode)
    print(f"\n[SUCCESS] Built MSIX package: {out_msix} ({out_msix.stat().st_size / (1024 * 1024):.1f} MB)")


if __name__ == "__main__":
    main()
