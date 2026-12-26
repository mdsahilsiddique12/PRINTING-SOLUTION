"""
Build standalone LANPulse.exe using PyInstaller.
Run: python build_exe.py
Output: dist/LANPulse.exe
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def main() -> None:
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        "LANPulse",
        "--add-data",
        f"{BASE_DIR / 'static'};static",
        # Exclude huge unrelated packages from global Python env for a fast, lean .exe
        *[
            arg
            for mod in [
                "pandas", "numpy", "scipy", "matplotlib", "sqlalchemy", "alembic",
                "pytz", "tzdata", "babel", "pytest", "selenium", "pygame", "kivy",
                "kivymd", "tkinter", "PySide6", "onnxruntime", "ctranslate2",
                "faster_whisper", "huggingface_hub", "tokenizers", "av",
                "firebase_admin", "grpc", "google", "googleapiclient", "redis",
                "psycopg2", "asyncpg", "pyaudio", "speech_recognition", "edge_tts",
                "pyttsx3", "gtts", "reportlab", "pdf2image", "pypdf", "PyPDF2",
                "tqdm", "rich", "pygments", "docutils", "IPython", "jupyter",
                "notebook", "webview", "eel", "flask", "pyramid", "gevent",
                "trio", "bottle",
            ]
            for arg in ("--exclude-module", mod)
        ],
        "--hidden-import",
        "uvicorn.logging",
        "--hidden-import",
        "uvicorn.loops",
        "--hidden-import",
        "uvicorn.loops.auto",
        "--hidden-import",
        "uvicorn.protocols",
        "--hidden-import",
        "uvicorn.protocols.http",
        "--hidden-import",
        "uvicorn.protocols.http.auto",
        "--hidden-import",
        "uvicorn.protocols.websockets",
        "--hidden-import",
        "uvicorn.protocols.websockets.auto",
        "--hidden-import",
        "uvicorn.lifespan",
        "--hidden-import",
        "uvicorn.lifespan.on",
        "--hidden-import",
        "qrcode",
        "--hidden-import",
        "qrcode.image.pil",
        "--hidden-import",
        "fitz",
        "--hidden-import",
        "win32print",
        "--hidden-import",
        "win32ui",
        "--hidden-import",
        "win32con",
        "--hidden-import",
        "win32api",
        "--hidden-import",
        "win32gui",
        "--hidden-import",
        "pyperclip",
        "--hidden-import",
        "pyautogui",
        "--hidden-import",
        "psutil",
        "--hidden-import",
        "comtypes",
        str(BASE_DIR / "desktop_app.py"),
    ]
    print("Building LANPulse.exe...")
    res = subprocess.run(cmd, cwd=str(BASE_DIR))
    if res.returncode != 0:
        sys.exit(res.returncode)
    exe_path = BASE_DIR / "dist" / "LANPulse.exe"
    if exe_path.exists():
        print(f"\n[SUCCESS] Built standalone executable: {exe_path} ({exe_path.stat().st_size / (1024*1024):.1f} MB)")


if __name__ == "__main__":
    main()
