"""
Build standalone TrayBeamCafe.exe (native Edge WebView2 embedded UI + custom icon)
Run: python cyber-cafe-edition/build_cafe_exe.py
Output: releases/TrayBeamCafe.exe
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parent
RELEASES_DIR = REPO_ROOT / "releases"
ICON_PATH = BASE_DIR / "assets" / "traybeam.ico"


def main() -> None:
    if not ICON_PATH.is_file():
        raise FileNotFoundError(f"Missing app icon: {ICON_PATH}")

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        "TrayBeamCafe",
        "--icon",
        str(ICON_PATH),
        "--distpath",
        str(RELEASES_DIR),
        "--workpath",
        str(BASE_DIR / "build_cafe"),
        "--specpath",
        str(BASE_DIR / "build_cafe"),
        "--add-data",
        f"{BASE_DIR / 'static'};static",
        "--add-data",
        f"{BASE_DIR / 'assets'};assets",
        "--add-data",
        f"{BASE_DIR / 'licenses'};licenses",
        "--add-data",
        f"{BASE_DIR / 'store_config.json'};.",
        *(
            ["--add-data", f"{BASE_DIR / 'bin' / 'SumatraPDF.exe'};bin"]
            if (BASE_DIR / "bin" / "SumatraPDF.exe").is_file()
            else []
        ),
        "--collect-all",
        "webview",
        "--collect-all",
        "pythonnet",
        "--collect-all",
        "clr_loader",
        "--collect-data",
        "certifi",
        # Exclude bloated/unrelated packages so the EXE stays lean (< 100 MB) and crash-free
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
    RELEASES_DIR.mkdir(parents=True, exist_ok=True)
    print("Building TrayBeamCafe.exe (embedded WebView2 UI + icon)...")
    res = subprocess.run(cmd, cwd=str(BASE_DIR))
    if res.returncode != 0:
        sys.exit(res.returncode)
    exe = RELEASES_DIR / "TrayBeamCafe.exe"
    if exe.exists():
        mb = exe.stat().st_size / (1024 * 1024)
        print(f"\n[SUCCESS] Built {exe} ({mb:.1f} MB)")
        # Clean build temp folder to keep repo tidy
        shutil.rmtree(BASE_DIR / "build_cafe", ignore_errors=True)
    else:
        print("[ERROR] EXE not found after build!")
        sys.exit(1)


if __name__ == "__main__":
    main()
