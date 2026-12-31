"""
TrayBeam Cyber Cafe Edition — Phase 1 Core File & Smart Print Tools
Zero-bloat implementation using ONLY already-installed packages:
- PyMuPDF (fitz): Mixed-PDF Color/B&W page analysis, merge, split/extract, PDF compression
- Pillow + numpy: Image -> PDF, CSC target-KB compressor (20/50/100/200 KB & custom), chroma detection
- cryptography: PBKDF2-SHA256 + Fernet password-protected settings backup (.lpbackup)
"""

from __future__ import annotations

import base64
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from PIL import Image, ImageOps

try:
    import fitz  # PyMuPDF
except ImportError:
    fitz = None

_ocr_worker_script = Path(__file__).resolve().parent / "ocr_worker.py"


def _has_rapidocr() -> bool:
    if getattr(sys, "frozen", False):
        return False
    return importlib.util.find_spec("rapidocr_onnxruntime") is not None


def _has_cv2() -> bool:
    return importlib.util.find_spec("cv2") is not None


def _has_windows_ocr() -> bool:
    return os.name == "nt"


def ocr_engine_status() -> dict[str, bool]:
    has_r = _has_rapidocr()
    has_t = _has_tesseract()
    has_w = _has_windows_ocr()
    any_ocr = bool(has_r or has_t or has_w)
    return {
        "rapidocr": has_r,
        "tesseract": has_t,
        "windows_ocr": has_w,
        "opencv": _has_cv2(),
        "ocr_ready": any_ocr,
        "any_ocr": any_ocr,
        "searchable_pdf": bool(fitz is not None and any_ocr),
    }


_WINRT_OCR_PS = r'''
param([string]$ListPath)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
Function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}
[Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType = WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine, Windows.Media.Ocr, ContentType = WindowsRuntime] | Out-Null

$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) {
    $lang = New-Object Windows.Globalization.Language("en-US")
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
}
if ($null -eq $engine) {
    throw "Windows OCR language pack unavailable on this PC."
}
$paths = Get-Content -Path $ListPath -Encoding UTF8 | Where-Object { $_.Trim().Length -gt 0 }
$pages = @()
foreach ($p in $paths) {
    $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($p)) ([Windows.Storage.StorageFile])
    $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
    $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    $lines = @()
    foreach ($ln in $result.Lines) {
        $words = @()
        foreach ($w in $ln.Words) {
            $br = $w.BoundingRect
            $words += @{ t = $w.Text; x = [double]$br.X; y = [double]$br.Y; w = [double]$br.Width; h = [double]$br.Height }
        }
        $lines += @{ text = $ln.Text; words = $words }
    }
    $stream.Dispose()
    $pages += @{ text = $result.Text; width = [int]$bitmap.PixelWidth; height = [int]$bitmap.PixelHeight; lines = $lines }
}
@{ ok = $true; pages = $pages } | ConvertTo-Json -Depth 7 -Compress
'''


def _windows_builtin_ocr_batch(img_paths: list[Path], timeout: int = 120) -> list[dict[str, Any]]:
    """Zero-download offline Windows 10/11 built-in WinRT OCR returning lines & word bboxes."""
    if os.name != "nt" or not img_paths:
        return []
    ps_fd, ps_s = tempfile.mkstemp(prefix="tb_wocr_", suffix=".ps1")
    os.close(ps_fd)
    lst_fd, lst_s = tempfile.mkstemp(prefix="tb_wlst_", suffix=".txt")
    os.close(lst_fd)
    ps_path, lst_path = Path(ps_s), Path(lst_s)
    try:
        ps_path.write_text(_WINRT_OCR_PS, encoding="utf-8")
        lst_path.write_text("\n".join(str(p.resolve()) for p in img_paths), encoding="utf-8")
        kw: dict[str, Any] = {"capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace", "timeout": timeout}
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(ps_path), "-ListPath", str(lst_path)],
            **kw,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()
            raise RuntimeError(f"Windows OCR failed: {err[:240]}")
        raw = (proc.stdout or "").strip()
        if not raw:
            raise RuntimeError("Windows OCR returned empty output.")
        data = json.loads(raw.splitlines()[-1])
        pages = data.get("pages") or []
        if isinstance(pages, dict):
            pages = [pages]
        return pages
    finally:
        for fp in (ps_path, lst_path):
            try:
                fp.unlink(missing_ok=True)
            except OSError:
                pass


def _windows_builtin_ocr_image(img_path: Path) -> str:
    pages = _windows_builtin_ocr_batch([img_path], timeout=60)
    if not pages:
        return ""
    lines = pages[0].get("lines") or []
    if isinstance(lines, dict):
        lines = [lines]
    if lines:
        return "\n".join(str(ln.get("text") or "") for ln in lines if ln.get("text")).strip()
    return str(pages[0].get("text") or "").strip()


IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".jfif", ".bmp", ".webp", ".gif", ".tif", ".tiff"}


def parse_page_range_1based(spec: str, total_pages: int) -> list[int]:
    """Return sorted 0-based page indices from a human spec like '1-3, 5' or 'all'."""
    if total_pages <= 0:
        return []
    cleaned = (spec or "").strip().lower()
    if not cleaned or cleaned == "all":
        return list(range(total_pages))
    indices: set[int] = set()
    for part in cleaned.split(","):
        p = part.strip()
        if not p:
            continue
        try:
            if "-" in p:
                a_s, b_s = p.split("-", 1)
                a = int(a_s.strip()) if a_s.strip() else 1
                b = int(b_s.strip()) if b_s.strip() else total_pages
                if a > b:
                    a, b = b, a
                for n in range(max(1, a), min(total_pages, b) + 1):
                    indices.add(n - 1)
            else:
                n = int(p)
                if 1 <= n <= total_pages:
                    indices.add(n - 1)
        except ValueError:
            continue
    return sorted(indices) or list(range(total_pages))


def indices_to_range_spec(one_based_pages: list[int]) -> str:
    """Compact sorted 1-based page numbers like [1,2,3,5,7,8] -> '1-3,5,7-8'."""
    if not one_based_pages:
        return ""
    nums = sorted(set(int(x) for x in one_based_pages))
    ranges: list[str] = []
    start = prev = nums[0]
    for n in nums[1:]:
        if n == prev + 1:
            prev = n
        else:
            ranges.append(f"{start}-{prev}" if start != prev else f"{start}")
            start = prev = n
    ranges.append(f"{start}-{prev}" if start != prev else f"{start}")
    return ",".join(ranges)


# ============================================================
# 1. Mixed-PDF Color vs. B&W Auto-Detector
# ============================================================

def analyze_pdf_color_pages(
    pdf_path: Path,
    pdf_password: str | None = None,
    chroma_threshold: int = 22,
    color_pixel_ratio: float = 0.004,
) -> dict[str, Any]:
    """
    Fast low-DPI chroma scan to classify every PDF page as Color vs B&W.
    Ignores subtle scanner noise / warm paper tint using both chroma delta and ratio thresholds.
    """
    if fitz is None:
        raise RuntimeError("PyMuPDF is required for color page analysis.")
    color_pages: list[int] = []
    bw_pages: list[int] = []
    with fitz.open(str(pdf_path)) as doc:
        if doc.needs_pass:
            if not pdf_password:
                raise PermissionError("PDF is password-protected.")
            if not doc.authenticate(pdf_password):
                raise ValueError("Incorrect PDF password.")
        total = len(doc)
        mat = fitz.Matrix(48.0 / 72.0, 48.0 / 72.0)  # Fast ~48 DPI scan
        for i in range(total):
            pix = doc[i].get_pixmap(matrix=mat, colorspace=fitz.csRGB, alpha=False)
            arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
            max_c = arr.max(axis=2).astype(np.int16)
            min_c = arr.min(axis=2).astype(np.int16)
            chroma = max_c - min_c
            # Ignore very dark/black text pixels with tiny RGB rounding noise
            is_colorful = (chroma > chroma_threshold) & (max_c > 40)
            ratio = float(np.count_nonzero(is_colorful)) / max(1, chroma.size)
            if ratio >= color_pixel_ratio:
                color_pages.append(i + 1)
            else:
                bw_pages.append(i + 1)
    return {
        "total_pages": len(color_pages) + len(bw_pages),
        "color_pages": color_pages,
        "bw_pages": bw_pages,
        "color_range": indices_to_range_spec(color_pages),
        "bw_range": indices_to_range_spec(bw_pages),
        "is_mixed": bool(color_pages and bw_pages),
    }


# ============================================================
# 2. Smart Dropzone Operations (Combine / Merge / Split)
# ============================================================

def combine_images_to_pdf(image_paths: list[Path]) -> bytes:
    """Combine 1+ images in exact given order into one crisp multi-page PDF."""
    if not image_paths:
        raise ValueError("No images provided.")
    pages: list[Image.Image] = []
    for p in image_paths:
        with Image.open(p) as raw:
            fixed = ImageOps.exif_transpose(raw).convert("RGB")
            if fixed.width > 2000:
                scale = 2000.0 / fixed.width
                fixed = fixed.resize((2000, max(1, int(fixed.height * scale))), Image.Resampling.LANCZOS)
            pages.append(fixed)
    buf = io.BytesIO()
    pages[0].save(buf, format="PDF", save_all=True, append_images=pages[1:], resolution=200.0)
    return buf.getvalue()


def merge_pdfs(pdf_paths: list[Path]) -> bytes:
    """Merge 2+ unencrypted PDFs in exact given order."""
    if fitz is None:
        raise RuntimeError("PyMuPDF is required for PDF merging.")
    if len(pdf_paths) < 2:
        raise ValueError("Select at least 2 PDF files to merge.")
    out = fitz.open()
    try:
        for p in pdf_paths:
            with fitz.open(str(p)) as src:
                if src.needs_pass:
                    raise PermissionError(f"'{p.name}' is password-protected. Unlock or download it first.")
                out.insert_pdf(src)
        return out.tobytes(garbage=3, deflate=True)
    finally:
        out.close()


def split_extract_pdf(pdf_path: Path, page_spec: str, pdf_password: str | None = None) -> tuple[bytes, int]:
    """Extract selected pages (e.g. '1-3, 5') into a brand-new PDF. Returns (bytes, page_count)."""
    if fitz is None:
        raise RuntimeError("PyMuPDF is required for PDF splitting.")
    with fitz.open(str(pdf_path)) as src:
        if src.needs_pass:
            if not pdf_password:
                raise PermissionError("PDF is password-protected.")
            if not src.authenticate(pdf_password):
                raise ValueError("Incorrect PDF password.")
        indices = parse_page_range_1based(page_spec, len(src))
        if not indices:
            raise ValueError("No valid pages matched that range.")
        out = fitz.open()
        try:
            for idx in indices:
                out.insert_pdf(src, from_page=idx, to_page=idx)
            return out.tobytes(garbage=3, deflate=True), len(indices)
        finally:
            out.close()


# ============================================================
# 3. Universal Image & PDF Compressor (with CSC KB Presets!)
# ============================================================

PRESET_PARAMS: dict[str, dict[str, Any]] = {
    "high": {"max_w": 2200, "quality": 88, "dpi": 180},
    "balanced": {"max_w": 1600, "quality": 74, "dpi": 140},
    "small": {"max_w": 1100, "quality": 52, "dpi": 100},
}


def compress_image_bytes(
    raw_bytes: bytes,
    preset: str = "balanced",
    target_kb: int | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """
    Compress an image to a preset ('high'|'balanced'|'small') OR under an exact target KB
    (e.g. CSC 20 KB signature, 50 KB photo). Always outputs crisp JPEG bytes.
    """
    cfg = PRESET_PARAMS.get(preset, PRESET_PARAMS["balanced"])
    with Image.open(io.BytesIO(raw_bytes)) as raw:
        img = ImageOps.exif_transpose(raw)
        if img.mode in ("RGBA", "LA", "P"):
            bg = Image.new("RGB", img.size, (255, 255, 255))
            rgba = img.convert("RGBA")
            bg.paste(rgba, mask=rgba.split()[3])
            img = bg
        else:
            img = img.convert("RGB")

        if target_kb is None or target_kb <= 0:
            work = img.copy()
            if max(work.size) > cfg["max_w"]:
                work.thumbnail((cfg["max_w"], cfg["max_w"]), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            work.save(buf, format="JPEG", quality=cfg["quality"], optimize=True, progressive=True)
            out = buf.getvalue()
            return out, {"ext": ".jpg", "size_bytes": len(out), "quality": cfg["quality"], "dimensions": f"{work.width}x{work.height}"}

        # Target-KB mode: binary search quality + adaptive downscaling to fit cleanly <= target_kb
        limit = max(5, int(target_kb)) * 1024
        best: bytes | None = None
        best_meta: dict[str, Any] = {}
        scale = 1.0
        for _ in range(7):
            w = max(80, int(img.width * scale))
            h = max(80, int(img.height * scale))
            work = img.resize((w, h), Image.Resampling.LANCZOS) if scale < 0.99 else img
            lo, hi = 18, 92
            hit: bytes | None = None
            hit_q = lo
            while lo <= hi:
                mid = (lo + hi) // 2
                buf = io.BytesIO()
                work.save(buf, format="JPEG", quality=mid, optimize=True)
                data = buf.getvalue()
                if len(data) <= limit:
                    hit = data
                    hit_q = mid
                    lo = mid + 1
                else:
                    hi = mid - 1
            if hit is not None:
                best = hit
                best_meta = {"ext": ".jpg", "size_bytes": len(hit), "quality": hit_q, "dimensions": f"{work.width}x{work.height}", "target_kb": int(target_kb)}
                break
            # Still over target at lowest quality — shrink dimensions and retry
            buf = io.BytesIO()
            work.save(buf, format="JPEG", quality=18, optimize=True)
            best = buf.getvalue()
            best_meta = {"ext": ".jpg", "size_bytes": len(best), "quality": 18, "dimensions": f"{work.width}x{work.height}", "target_kb": int(target_kb)}
            scale *= 0.72
        assert best is not None
        return best, best_meta


def compress_pdf_bytes(
    raw_bytes: bytes,
    preset: str = "balanced",
    target_kb: int | None = None,
    pdf_password: str | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """
    Compress a PDF cleanly via lossless garbage/deflate first, then adaptive JPEG page rasterization
    if needed to meet preset or CSC target_kb (e.g. 100 KB / 200 KB PDFs).
    """
    if fitz is None:
        raise RuntimeError("PyMuPDF is required for PDF compression.")
    cfg = PRESET_PARAMS.get(preset, PRESET_PARAMS["balanced"])

    with fitz.open(stream=raw_bytes, filetype="pdf") as src:
        if src.needs_pass:
            if not pdf_password:
                raise PermissionError("PDF is password-protected.")
            if not src.authenticate(pdf_password):
                raise ValueError("Incorrect PDF password.")

        # 1. Try lossless optimization first (keeps crisp vector text!)
        lossless = src.tobytes(garbage=4, deflate=True, clean=True)
        if target_kb and target_kb > 0 and len(lossless) <= target_kb * 1024:
            return lossless, {"ext": ".pdf", "size_bytes": len(lossless), "mode": "lossless", "target_kb": int(target_kb)}

        def _rasterize(dpi: int, quality: int) -> bytes:
            out_doc = fitz.open()
            try:
                mat = fitz.Matrix(dpi / 72.0, dpi / 72.0)
                for page in src:
                    pix = page.get_pixmap(matrix=mat, colorspace=fitz.csRGB, alpha=False)
                    im = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                    jb = io.BytesIO()
                    im.save(jb, format="JPEG", quality=quality, optimize=True)
                    new_p = out_doc.new_page(width=page.rect.width, height=page.rect.height)
                    new_p.insert_image(new_p.rect, stream=jb.getvalue())
                return out_doc.tobytes(garbage=4, deflate=True)
            finally:
                out_doc.close()

        if not target_kb or target_kb <= 0:
            candidate = _rasterize(cfg["dpi"], cfg["quality"])
            best = candidate if len(candidate) < len(lossless) else lossless
            mode = "raster" if best is candidate else "lossless"
            return best, {"ext": ".pdf", "size_bytes": len(best), "mode": mode, "dpi": cfg["dpi"], "quality": cfg["quality"]}

        limit = max(20, int(target_kb)) * 1024
        best_bytes = lossless
        best_meta: dict[str, Any] = {"ext": ".pdf", "size_bytes": len(lossless), "mode": "lossless", "target_kb": int(target_kb)}
        attempts = [
            (150, 72),
            (120, 62),
            (100, 52),
            (85, 44),
            (72, 36),
            (60, 28),
            (48, 22),
        ]
        for dpi, q in attempts:
            cand = _rasterize(dpi, q)
            if len(cand) < len(best_bytes):
                best_bytes = cand
                best_meta = {"ext": ".pdf", "size_bytes": len(cand), "mode": "raster", "dpi": dpi, "quality": q, "target_kb": int(target_kb)}
            if len(cand) <= limit:
                return cand, best_meta
        return best_bytes, best_meta


# ============================================================
# 4. Encrypted One-Click Settings Backup / Restore (.lpbackup)
# ============================================================

def _derive_fernet_key(password: str, salt: bytes) -> bytes:
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=200_000,
    )
    return base64.urlsafe_b64encode(kdf.derive(password.encode("utf-8")))


def create_encrypted_backup(payload: dict[str, Any], password: str) -> bytes:
    import os

    if not password or len(password) < 6:
        raise ValueError("Backup password must be at least 6 characters.")
    salt = os.urandom(16)
    key = _derive_fernet_key(password, salt)
    token = Fernet(key).encrypt(json.dumps(payload).encode("utf-8"))
    envelope = {
        "format": "traybeam-cafe-backup-v1",
        "salt": base64.b64encode(salt).decode("ascii"),
        "token": token.decode("ascii"),
    }
    return json.dumps(envelope, indent=2).encode("utf-8")


def decrypt_encrypted_backup(raw_bytes: bytes, password: str) -> dict[str, Any]:
    if not password:
        raise ValueError("Enter the backup password.")
    try:
        envelope = json.loads(raw_bytes.decode("utf-8"))
        if envelope.get("format") != "traybeam-cafe-backup-v1":
            raise ValueError("Not a valid TrayBeam Cyber Café backup file.")
        salt = base64.b64decode(envelope["salt"])
        token = envelope["token"].encode("ascii")
    except ValueError:
        raise
    except Exception:
        raise ValueError("Backup file is corrupted or unrecognized.")
    try:
        key = _derive_fernet_key(password, salt)
        decrypted = Fernet(key).decrypt(token)
        data = json.loads(decrypted.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Invalid backup payload.")
        return data
    except InvalidToken:
        raise ValueError("Incorrect backup password.")


# ============================================================
# 5. Phase 3: Scan & Clean Filters (Magic Color / Crisp B&W / Original)
#    + Acrobat-Lite (Rotate, Delete Page, Sign & Stamp, Local Text Extract)
# ============================================================

def orig_backup_path(file_path: Path) -> Path:
    return file_path.parent / f"{file_path.name}.orig"


def ensure_orig_backup(file_path: Path) -> Path:
    """Save one untouched original copy inside the SAME cafe folder before destructive edits."""
    bak = orig_backup_path(file_path)
    if not bak.exists() and file_path.is_file():
        bak.write_bytes(file_path.read_bytes())
    return bak if bak.exists() else file_path


def get_source_for_filter(file_path: Path) -> Path:
    bak = orig_backup_path(file_path)
    return bak if bak.is_file() else file_path


def restore_orig_backup(file_path: Path) -> bool:
    bak = orig_backup_path(file_path)
    if not bak.is_file():
        return False
    file_path.write_bytes(bak.read_bytes())
    return True


def wipe_orig_backup(file_path: Path) -> None:
    bak = orig_backup_path(file_path)
    if bak.exists():
        try:
            sz = bak.stat().st_size
            with open(bak, "r+b") as f:
                if sz > 0:
                    f.write(b"\x00" * min(sz, 4 * 1024 * 1024))
                f.flush()
            bak.unlink(missing_ok=True)
        except Exception:
            try:
                bak.unlink(missing_ok=True)
            except Exception:
                pass


def apply_scan_filter(img: Image.Image, mode: str = "original") -> Image.Image:
    """
    Print-grade smart document cleanup filters (NO dark-banner hollow halos!):
    - 'original'    : untouched EXIF-corrected RGB
    - 'magic_color' : gentle shadow brightening (only if photo is uneven) + rich true-color vibrancy
    - 'crisp_bw'    : true print-ready grayscale! Clean digital PDFs use pure luminance grayscale
                      so solid dark headers stay SOLID black (never hollow glowing outlines).
    """
    rgb = ImageOps.exif_transpose(img).convert("RGB")
    mode = (mode or "original").lower().strip()
    if mode == "original":
        return rgb

    arr = np.asarray(rgb, dtype=np.float32)

    # Measure whether this looks like an uneven shadowed camera photo vs. a clean digital PDF/brochure
    gray_small = np.asarray(rgb.convert("L").resize((48, 48), Image.Resampling.BILINEAR), dtype=np.float32)
    bright_mask = gray_small > np.percentile(gray_small, 60)
    bg_samples = gray_small[bright_mask] if bright_mask.any() else gray_small
    bg_median = float(np.median(bg_samples))
    bg_std = float(np.std(bg_samples))
    is_shadowed_photo = (bg_median < 232.0 and bg_std > 14.0)

    if mode == "magic_color":
        if is_shadowed_photo:
            small_w = max(6, rgb.width // 64)
            small_h = max(6, rgb.height // 64)
            bg_est = np.asarray(
                rgb.resize((small_w, small_h), Image.Resampling.BILINEAR).resize((rgb.width, rgb.height), Image.Resampling.BILINEAR),
                dtype=np.float32,
            )
            bg_safe = np.maximum(bg_est, 135.0)
            norm = np.clip((arr / bg_safe) * 246.0, 0, 255)
        else:
            norm = arr.copy()
        norm = np.clip((norm - 8.0) * 1.07, 0, 255)
        mean = norm.mean(axis=2, keepdims=True)
        norm = np.clip(mean + (norm - mean) * 1.28, 0, 255)
        return Image.fromarray(norm.astype(np.uint8), mode="RGB")

    if mode == "crisp_bw":
        # Pure perceptual luminance grayscale — preserves solid headers, photos, icons & fine text cleanly!
        lum = (0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2])
        if is_shadowed_photo:
            g_pil = Image.fromarray(lum.astype(np.uint8), mode="L")
            sw = max(6, rgb.width // 72)
            sh = max(6, rgb.height // 72)
            bg_est = np.asarray(
                g_pil.resize((sw, sh), Image.Resampling.BILINEAR).resize((rgb.width, rgb.height), Image.Resampling.BILINEAR),
                dtype=np.float32,
            )
            # Blend 55% leveled + 45% original so solid dark banners NEVER wash out into white!
            leveled = np.clip((lum / np.maximum(bg_est, 155.0)) * 250.0, 0, 255)
            lum = 0.55 * leveled + 0.45 * lum
        out_l = np.clip((lum - 14.0) * 1.12, 0, 255)
        out_l = np.where(out_l >= 242.0, 255.0, out_l)
        return Image.fromarray(out_l.astype(np.uint8), mode="L").convert("RGB")

    return rgb


def _order_quad_points(pts: np.ndarray) -> np.ndarray:
    """Order 4 corner coordinates as [top-left, top-right, bottom-right, bottom-left]."""
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def auto_deskew_image(img: Image.Image) -> Image.Image:
    """
    Adobe Scan / CamScanner grade auto-edge detection & 4-point perspective flatten.
    Uses OpenCV when available (lazy-imported); gracefully returns original image if no clear quad found.
    """
    rgb = ImageOps.exif_transpose(img).convert("RGB")
    if not _has_cv2():
        return rgb
    try:
        import cv2  # type: ignore

        arr = np.asarray(rgb)
        h, w = arr.shape[:2]
        img_area = float(h * w)
        if img_area < 40_000:
            return rgb
        max_dim = 1000.0
        scale = min(1.0, max_dim / max(h, w))
        small = cv2.resize(arr, (int(w * scale), int(h * scale))) if scale < 1.0 else arr
        gray = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        edges = cv2.Canny(blurred, 55, 165)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
        edges = cv2.dilate(edges, kernel, iterations=1)
        contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        contours = sorted(contours, key=cv2.contourArea, reverse=True)[:8]
        small_area = float(small.shape[0] * small.shape[1])

        quad = None
        for c in contours:
            area = cv2.contourArea(c)
            # Only accept confident page-sized contours (25%–95% of frame)
            if area < small_area * 0.25 or area > small_area * 0.96:
                continue
            peri = cv2.arcLength(c, True)
            approx = cv2.approxPolyDP(c, 0.025 * peri, True)
            if len(approx) == 4 and cv2.isContourConvex(approx):
                quad = approx.reshape(4, 2).astype("float32") / scale
                break
        if quad is None:
            return rgb

        tl, tr, br, bl = _order_quad_points(quad)
        width_a = float(np.linalg.norm(br - bl))
        width_b = float(np.linalg.norm(tr - tl))
        max_w = max(int(width_a), int(width_b))
        height_a = float(np.linalg.norm(tr - br))
        height_b = float(np.linalg.norm(tl - bl))
        max_h = max(int(height_a), int(height_b))
        if max_w < 120 or max_h < 120:
            return rgb

        dst = np.array([[0, 0], [max_w - 1, 0], [max_w - 1, max_h - 1], [0, max_h - 1]], dtype="float32")
        m = cv2.getPerspectiveTransform(np.array([tl, tr, br, bl], dtype="float32"), dst)
        warped = cv2.warpPerspective(arr, m, (max_w, max_h))
        return Image.fromarray(warped, mode="RGB")
    except Exception:
        return rgb


def images_to_clean_pdf(
    image_bytes_list: list[bytes],
    scan_filter: str = "original",
    rotations: list[int] | None = None,
    auto_deskew: bool = True,
) -> bytes:
    """Build a crisp printable PDF from 1+ phone/gallery photos with optional auto-deskew, rotation & scan filter."""
    if not image_bytes_list:
        raise ValueError("No images provided.")
    pages: list[Image.Image] = []
    for idx, raw in enumerate(image_bytes_list):
        with Image.open(io.BytesIO(raw)) as im:
            fixed = ImageOps.exif_transpose(im).convert("RGB")
            if auto_deskew and scan_filter != "original":
                fixed = auto_deskew_image(fixed)
            deg = 0
            if rotations and idx < len(rotations):
                deg = int(rotations[idx]) % 360
            if deg in (90, 180, 270):
                # Rotate clockwise (PIL rotate is counter-clockwise!)
                fixed = fixed.rotate(-deg, expand=True)
            if fixed.width > 2000:
                scale = 2000.0 / fixed.width
                fixed = fixed.resize((2000, max(1, int(fixed.height * scale))), Image.Resampling.LANCZOS)
            cleaned = apply_scan_filter(fixed, scan_filter)
            pages.append(cleaned)
    buf = io.BytesIO()
    pages[0].save(buf, format="PDF", save_all=True, append_images=pages[1:], resolution=200.0)
    return buf.getvalue()


def rotate_pdf_page(pdf_path: Path, page_index: int, degrees_cw: int = 90, pdf_password: str | None = None) -> bytes:
    """Rotate a single PDF page clockwise by 90/180/270 degrees."""
    if fitz is None:
        raise RuntimeError("PyMuPDF is required.")
    with fitz.open(str(pdf_path)) as doc:
        if doc.needs_pass:
            if not pdf_password or not doc.authenticate(pdf_password):
                raise PermissionError("PDF is password-protected.")
        if not (0 <= page_index < len(doc)):
            raise ValueError("Page index out of range.")
        page = doc[page_index]
        page.set_rotation((page.rotation + degrees_cw) % 360)
        return doc.tobytes(garbage=3, deflate=True)


def delete_pdf_page(pdf_path: Path, page_index: int, pdf_password: str | None = None) -> tuple[bytes, int]:
    """Delete a single page (blank/accidental scan) from a PDF. Refuses deleting the last remaining page."""
    if fitz is None:
        raise RuntimeError("PyMuPDF is required.")
    with fitz.open(str(pdf_path)) as doc:
        if doc.needs_pass:
            if not pdf_password or not doc.authenticate(pdf_password):
                raise PermissionError("PDF is password-protected.")
        if len(doc) <= 1:
            raise ValueError("Cannot delete the only remaining page of a PDF.")
        if not (0 <= page_index < len(doc)):
            raise ValueError("Page index out of range.")
        doc.delete_page(page_index)
        return doc.tobytes(garbage=3, deflate=True), len(doc)


def filter_pdf_pages(pdf_path: Path, scan_filter: str, pdf_password: str | None = None, dpi: int = 160) -> bytes:
    """Apply 'magic_color' or 'crisp_bw' cleanup across all pages of a scanned PDF."""
    if fitz is None:
        raise RuntimeError("PyMuPDF is required.")
    if scan_filter not in ("magic_color", "crisp_bw"):
        return pdf_path.read_bytes()
    with fitz.open(str(pdf_path)) as src:
        if src.needs_pass:
            if not pdf_password or not src.authenticate(pdf_password):
                raise PermissionError("PDF is password-protected.")
        out = fitz.open()
        try:
            mat = fitz.Matrix(dpi / 72.0, dpi / 72.0)
            for p in src:
                pix = p.get_pixmap(matrix=mat, colorspace=fitz.csRGB, alpha=False)
                im = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                cleaned = apply_scan_filter(im, scan_filter)
                jb = io.BytesIO()
                cleaned.save(jb, format="JPEG", quality=82, optimize=True)
                np_page = out.new_page(width=p.rect.width, height=p.rect.height)
                np_page.insert_image(np_page.rect, stream=jb.getvalue())
            return out.tobytes(garbage=3, deflate=True)
        finally:
            out.close()


def stamp_signature_on_pdf(
    pdf_path: Path,
    page_index: int,
    sig_png_bytes: bytes,
    position: str = "bottom_right",  # bottom_right | bottom_left | bottom_center | center
    width_ratio: float = 0.28,
    pdf_password: str | None = None,
) -> bytes:
    """Stamp a drawn signature or transparent PNG company stamp onto a PDF page locally."""
    if fitz is None:
        raise RuntimeError("PyMuPDF is required.")
    with Image.open(io.BytesIO(sig_png_bytes)) as sim:
        sig_rgba = sim.convert("RGBA")
        # Crop empty transparent padding tightly around ink/stamp
        bbox = sig_rgba.getbbox()
        if bbox:
            sig_rgba = sig_rgba.crop(bbox)
        aspect = sig_rgba.height / max(1, sig_rgba.width)
        sbuf = io.BytesIO()
        sig_rgba.save(sbuf, format="PNG")
        clean_png = sbuf.getvalue()

    with fitz.open(str(pdf_path)) as doc:
        if doc.needs_pass:
            if not pdf_password or not doc.authenticate(pdf_password):
                raise PermissionError("PDF is password-protected.")
        if not (0 <= page_index < len(doc)):
            raise ValueError("Page index out of range.")
        page = doc[page_index]
        pw, ph = page.rect.width, page.rect.height
        sw = max(48.0, min(pw * 0.65, pw * max(0.1, min(0.6, float(width_ratio)))))
        sh = sw * aspect
        margin = 36.0
        if position == "bottom_left":
            x0, y0 = margin, ph - sh - margin
        elif position == "bottom_center":
            x0, y0 = (pw - sw) / 2.0, ph - sh - margin
        elif position == "center":
            x0, y0 = (pw - sw) / 2.0, (ph - sh) / 2.0
        else:  # bottom_right
            x0, y0 = pw - sw - margin, ph - sh - margin
        rect = fitz.Rect(x0, y0, x0 + sw, y0 + sh)
        page.insert_image(rect, stream=clean_png, overlay=True, keep_proportion=True)
        return doc.tobytes(garbage=3, deflate=True)


_ocr_daemon_lock = threading.Lock()
_ocr_daemon_proc: subprocess.Popen[str] | None = None


def _ensure_ocr_daemon() -> subprocess.Popen[str] | None:
    """Keep a single warm RapidOCR child process alive (NO PyQt5 DLLs!) for ~5x faster OCR."""
    global _ocr_daemon_proc
    if _ocr_daemon_proc is not None and _ocr_daemon_proc.poll() is None:
        return _ocr_daemon_proc
    cmd = [sys.executable, str(_ocr_worker_script), "--daemon"]
    kw: dict[str, Any] = {
        "stdin": subprocess.PIPE,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.DEVNULL,
        "text": True,
        "encoding": "utf-8",
        "bufsize": 1,
    }
    if os.name == "nt":
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    try:
        proc = subprocess.Popen(cmd, **kw)
        assert proc.stdout is not None
        ready_line = proc.stdout.readline()
        if ready_line and json.loads(ready_line).get("ready"):
            _ocr_daemon_proc = proc
            return proc
        try:
            proc.kill()
        except Exception:
            pass
    except Exception:
        pass
    return None


def _call_ocr_daemon(payload: dict[str, Any]) -> dict[str, Any] | None:
    global _ocr_daemon_proc
    with _ocr_daemon_lock:
        for _attempt in range(2):
            proc = _ensure_ocr_daemon()
            if proc is None or proc.stdin is None or proc.stdout is None:
                return None
            try:
                proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
                proc.stdin.flush()
                line = proc.stdout.readline()
                if line:
                    return json.loads(line)
            except Exception:
                pass
            try:
                proc.kill()
            except Exception:
                pass
            _ocr_daemon_proc = None
        return None


def shutdown_ocr_daemon() -> None:
    global _ocr_daemon_proc
    with _ocr_daemon_lock:
        if _ocr_daemon_proc is not None:
            try:
                if _ocr_daemon_proc.stdin:
                    _ocr_daemon_proc.stdin.write(json.dumps({"cmd": "quit"}) + "\n")
                    _ocr_daemon_proc.stdin.flush()
                _ocr_daemon_proc.terminate()
            except Exception:
                pass
            _ocr_daemon_proc = None


def _run_ocr_subprocess(args: list[str], timeout: int = 120) -> int:
    cmd = [sys.executable, str(_ocr_worker_script), *args]
    kw: dict[str, Any] = {"timeout": timeout, "capture_output": True}
    if os.name == "nt":
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    proc = subprocess.run(cmd, **kw)
    return int(proc.returncode)


def extract_text_local(file_path: Path, pdf_password: str | None = None) -> dict[str, Any]:
    """
    Fast offline zero-cloud Adobe-grade text extraction:
    1. Digital PDFs: instant native text via PyMuPDF.
    2. Scanned PDFs / images: warm persistent RapidOCR daemon (safe inside PyQt5 pythonw.exe!).
    3. Optional fallback: local Tesseract OCR (supports eng+hin if traineddata installed).
    """
    ext = file_path.suffix.lower()
    text_parts: list[str] = []
    st = ocr_engine_status()

    if ext == ".pdf" and fitz is not None:
        with fitz.open(str(file_path)) as doc:
            if doc.needs_pass:
                if not pdf_password or not doc.authenticate(pdf_password):
                    raise PermissionError("PDF is password-protected.")
            for i, p in enumerate(doc):
                t = (p.get_text("text") or "").strip()
                if t:
                    text_parts.append(f"--- Page {i + 1} ---\n{t}")
        joined = "\n\n".join(text_parts).strip()
        if joined:
            return {
                "ok": True,
                "engine": "pymupdf",
                "text": joined,
                "ocr_available": st["ocr_ready"],
                "message": f"Extracted {len(joined)} chars of embedded text offline.",
            }

    if st["rapidocr"] and _ocr_worker_script.is_file():
        dres = _call_ocr_daemon({"cmd": "extract", "input": str(file_path), "password": pdf_password or ""})
        if dres is not None:
            if dres.get("error") == "password_required":
                raise PermissionError("PDF is password-protected.")
            return dres
        fd, out_json_s = tempfile.mkstemp(prefix="lp_ocr_", suffix=".json")
        os.close(fd)
        out_json = Path(out_json_s)
        try:
            args = ["extract", str(file_path), str(out_json)]
            if pdf_password:
                args.append(pdf_password)
            rc = _run_ocr_subprocess(args, timeout=120)
            if rc == 0 and out_json.is_file() and out_json.stat().st_size > 0:
                res = json.loads(out_json.read_text(encoding="utf-8"))
                if res.get("error") == "password_required":
                    raise PermissionError("PDF is password-protected.")
                return res
            return {"ok": False, "engine": "rapidocr_ai", "text": "", "ocr_available": True, "message": f"OCR worker failed (exit {rc})."}
        finally:
            try:
                out_json.unlink(missing_ok=True)
            except Exception:
                pass

    # Path 3: Optional local Tesseract OCR (eng+hin)
    if st["tesseract"]:
        import pytesseract  # type: ignore

        lang = _tesseract_lang_arg()
        if ext in IMAGE_EXTS:
            with Image.open(file_path) as im:
                txt = pytesseract.image_to_string(apply_scan_filter(im, "crisp_bw"), lang=lang).strip()
            return {"ok": True, "engine": f"tesseract_{lang}", "text": txt, "ocr_available": True, "message": f"Tesseract OCR ({len(txt)} chars)."}
        if ext == ".pdf" and fitz is not None:
            with fitz.open(str(file_path)) as doc:
                if doc.needs_pass and pdf_password:
                    doc.authenticate(pdf_password)
                mat = fitz.Matrix(200.0 / 72.0, 200.0 / 72.0)
                for i, p in enumerate(doc):
                    pix = p.get_pixmap(matrix=mat, colorspace=fitz.csRGB, alpha=False)
                    im = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                    t = pytesseract.image_to_string(apply_scan_filter(im, "crisp_bw"), lang=lang).strip()
                    if t:
                        text_parts.append(f"--- Page {i + 1} ---\n{t}")
            joined = "\n\n".join(text_parts).strip()
            return {"ok": True, "engine": f"tesseract_{lang}", "text": joined, "ocr_available": True, "message": f"Tesseract OCR ({len(joined)} chars)."}

    # Path 4: Zero-download Windows 10/11 built-in offline WinRT OCR (works inside standalone EXE!)
    if st["windows_ocr"]:
        temp_imgs: list[Path] = []
        try:
            if ext in IMAGE_EXTS:
                with Image.open(file_path) as im:
                    fixed = ImageOps.exif_transpose(im).convert("RGB")
                    tfd, ts = tempfile.mkstemp(prefix="tb_ocr_p_", suffix=".png")
                    os.close(tfd)
                    tp = Path(ts)
                    fixed.save(tp, format="PNG")
                    temp_imgs.append(tp)
            elif ext == ".pdf" and fitz is not None:
                with fitz.open(str(file_path)) as doc:
                    if doc.needs_pass:
                        if not pdf_password or not doc.authenticate(pdf_password):
                            raise PermissionError("PDF is password-protected.")
                    mat = fitz.Matrix(200.0 / 72.0, 200.0 / 72.0)
                    for p in doc:
                        pix = p.get_pixmap(matrix=mat, colorspace=fitz.csRGB, alpha=False)
                        tfd, ts = tempfile.mkstemp(prefix="tb_ocr_p_", suffix=".png")
                        os.close(tfd)
                        tp = Path(ts)
                        pix.save(str(tp))
                        temp_imgs.append(tp)
            if temp_imgs:
                pages = _windows_builtin_ocr_batch(temp_imgs, timeout=120)
                for i, pg in enumerate(pages):
                    lns = pg.get("lines") or []
                    if isinstance(lns, dict):
                        lns = [lns]
                    txt = "\n".join(str(ln.get("text") or "") for ln in lns if ln.get("text")).strip() or str(pg.get("text") or "").strip()
                    if txt:
                        text_parts.append(f"--- Page {i + 1} ---\n{txt}" if len(pages) > 1 else txt)
                joined = "\n\n".join(text_parts).strip()
                return {
                    "ok": True,
                    "engine": "windows_builtin_ocr",
                    "text": joined,
                    "ocr_available": True,
                    "message": f"Windows offline OCR ({len(joined)} chars).",
                }
        except PermissionError:
            raise
        except Exception as e:
            return {
                "ok": False,
                "engine": "windows_builtin_ocr",
                "ocr_available": True,
                "text": "",
                "message": f"Windows OCR error: {e}",
            }
        finally:
            for tp in temp_imgs:
                try:
                    tp.unlink(missing_ok=True)
                except OSError:
                    pass

    return {
        "ok": False,
        "engine": "none",
        "ocr_available": False,
        "text": "",
        "message": "No embedded text or offline OCR engine available on this system.",
    }


def make_searchable_pdf(file_path: Path, pdf_password: str | None = None, dpi: int = 180) -> tuple[bytes, dict[str, Any]]:
    """
    Adobe Acrobat-style 'Recognize Text' — runs RapidOCR inside an isolated subprocess to embed
    an invisible selectable/searchable text layer (render_mode=3) directly onto every page.
    """
    if fitz is None:
        raise RuntimeError("PyMuPDF is required for searchable PDF generation.")
    st = ocr_engine_status()

    if st["rapidocr"] and _ocr_worker_script.is_file():
        fd1, out_pdf_s = tempfile.mkstemp(prefix="lp_spdf_", suffix=".pdf")
        os.close(fd1)
        out_pdf = Path(out_pdf_s)
        try:
            dres = _call_ocr_daemon({"cmd": "searchable", "input": str(file_path), "output_pdf": str(out_pdf), "password": pdf_password or ""})
            if dres is not None:
                if dres.get("error") == "password_required":
                    raise PermissionError("PDF is password-protected.")
                if dres.get("ok") and out_pdf.is_file() and out_pdf.stat().st_size > 0:
                    return out_pdf.read_bytes(), dres
                raise RuntimeError(dres.get("message") or "Searchable PDF failed.")
            fd2, out_json_s = tempfile.mkstemp(prefix="lp_smeta_", suffix=".json")
            os.close(fd2)
            out_json = Path(out_json_s)
            try:
                args = ["searchable", str(file_path), str(out_pdf), str(out_json)]
                if pdf_password:
                    args.append(pdf_password)
                rc = _run_ocr_subprocess(args, timeout=180)
                meta = json.loads(out_json.read_text(encoding="utf-8")) if out_json.is_file() and out_json.stat().st_size > 0 else {}
                if meta.get("error") == "password_required":
                    raise PermissionError("PDF is password-protected.")
                if rc == 0 and meta.get("ok") and out_pdf.is_file() and out_pdf.stat().st_size > 0:
                    return out_pdf.read_bytes(), meta
                raise RuntimeError(meta.get("message") or f"Searchable PDF worker failed (exit {rc}).")
            finally:
                try:
                    out_json.unlink(missing_ok=True)
                except Exception:
                    pass
        finally:
            try:
                out_pdf.unlink(missing_ok=True)
            except Exception:
                pass

    # Fallback: Tesseract native PDF generator
    if st["tesseract"]:
        import pytesseract  # type: ignore

        lang = _tesseract_lang_arg()
        ext = file_path.suffix.lower()
        out = fitz.open()
        try:
            if ext in IMAGE_EXTS:
                with Image.open(file_path) as im:
                    part = pytesseract.image_to_pdf_or_hocr(apply_scan_filter(im, "crisp_bw"), extension="pdf", lang=lang)
                with fitz.open(stream=part, filetype="pdf") as pdoc:
                    out.insert_pdf(pdoc)
            elif ext == ".pdf":
                with fitz.open(str(file_path)) as src:
                    if src.needs_pass:
                        if not pdf_password or not src.authenticate(pdf_password):
                            raise PermissionError("PDF is password-protected.")
                    mat = fitz.Matrix(dpi / 72.0, dpi / 72.0)
                    for sp in src:
                        pix = sp.get_pixmap(matrix=mat, colorspace=fitz.csRGB, alpha=False)
                        im = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                        part = pytesseract.image_to_pdf_or_hocr(apply_scan_filter(im, "crisp_bw"), extension="pdf", lang=lang)
                        with fitz.open(stream=part, filetype="pdf") as pdoc:
                            out.insert_pdf(pdoc)
            pdf_bytes = out.tobytes(garbage=3, deflate=True)
            return pdf_bytes, {"engine": f"tesseract_{lang}", "pages": len(out), "lines": 0, "size_kb": round(len(pdf_bytes) / 1024, 1)}
        finally:
            out.close()

    # Fallback 2: Zero-download Windows 10/11 built-in WinRT OCR with invisible selectable text layer
    if st["windows_ocr"]:
        ext = file_path.suffix.lower()
        temp_imgs: list[Path] = []
        page_sizes_pt: list[tuple[float, float]] = []
        out = fitz.open()
        try:
            if ext in IMAGE_EXTS:
                with Image.open(file_path) as im:
                    fixed = ImageOps.exif_transpose(im).convert("RGB")
                    tfd, ts = tempfile.mkstemp(prefix="tb_spdf_p_", suffix=".png")
                    os.close(tfd)
                    tp = Path(ts)
                    fixed.save(tp, format="PNG")
                    temp_imgs.append(tp)
                    w_pt = fixed.width * 72.0 / float(dpi)
                    h_pt = fixed.height * 72.0 / float(dpi)
                    page_sizes_pt.append((w_pt, h_pt))
                    pg = out.new_page(width=w_pt, height=h_pt)
                    pg.insert_image(fitz.Rect(0, 0, w_pt, h_pt), filename=str(tp))
            elif ext == ".pdf":
                with fitz.open(str(file_path)) as src:
                    if src.needs_pass:
                        if not pdf_password or not src.authenticate(pdf_password):
                            raise PermissionError("PDF is password-protected.")
                    mat = fitz.Matrix(dpi / 72.0, dpi / 72.0)
                    for sp in src:
                        pix = sp.get_pixmap(matrix=mat, colorspace=fitz.csRGB, alpha=False)
                        tfd, ts = tempfile.mkstemp(prefix="tb_spdf_p_", suffix=".png")
                        os.close(tfd)
                        tp = Path(ts)
                        pix.save(str(tp))
                        temp_imgs.append(tp)
                        w_pt, h_pt = float(sp.rect.width), float(sp.rect.height)
                        page_sizes_pt.append((w_pt, h_pt))
                        pg = out.new_page(width=w_pt, height=h_pt)
                        pg.insert_image(fitz.Rect(0, 0, w_pt, h_pt), filename=str(tp))
            else:
                raise RuntimeError(f"Unsupported format for searchable PDF: {ext}")

            ocr_pages = _windows_builtin_ocr_batch(temp_imgs, timeout=180)
            total_lines = 0
            for idx, pg_data in enumerate(ocr_pages):
                if idx >= len(out):
                    break
                page = out[idx]
                w_pt, h_pt = page_sizes_pt[idx]
                pw_px = max(1.0, float(pg_data.get("width") or 1.0))
                ph_px = max(1.0, float(pg_data.get("height") or 1.0))
                sx, sy = w_pt / pw_px, h_pt / ph_px
                lns = pg_data.get("lines") or []
                if isinstance(lns, dict):
                    lns = [lns]
                for ln in lns:
                    total_lines += 1
                    words = ln.get("words") or []
                    if isinstance(words, dict):
                        words = [words]
                    for w in words:
                        txt = str(w.get("t") or "").strip()
                        if not txt:
                            continue
                        wx = float(w.get("x") or 0.0) * sx
                        wy = float(w.get("y") or 0.0) * sy
                        wh = max(4.0, float(w.get("h") or 10.0) * sy)
                        fsize = max(4.0, wh * 0.9)
                        baseline_y = wy + wh * 0.85
                        try:
                            page.insert_text(
                                (wx, baseline_y),
                                txt,
                                fontname="helv",
                                fontsize=fsize,
                                render_mode=3,  # Invisible selectable/searchable text layer!
                            )
                        except Exception:
                            pass

            pdf_bytes = out.tobytes(garbage=3, deflate=True)
            return pdf_bytes, {
                "ok": True,
                "engine": "windows_builtin_ocr",
                "pages": len(out),
                "lines": total_lines,
                "size_kb": round(len(pdf_bytes) / 1024, 1),
            }
        finally:
            out.close()
            for tp in temp_imgs:
                try:
                    tp.unlink(missing_ok=True)
                except OSError:
                    pass

    raise RuntimeError("No offline OCR engine available on this Windows PC.")


def _tesseract_lang_arg() -> str:
    try:
        import pytesseract  # type: ignore

        langs = set(pytesseract.get_languages(config=""))
        if "hin" in langs and "eng" in langs:
            return "eng+hin"
    except Exception:
        pass
    return "eng"


def _has_tesseract() -> bool:
    import shutil

    try:
        import pytesseract  # type: ignore  # noqa: F401
    except ImportError:
        return False
    return bool(shutil.which("tesseract") or Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe").exists())


# ============================================================
# 6. JellyKit-Grade Local Offline PDF & Image Utility Suite
# ============================================================

def pdf_to_images_zip(pdf_path: Path, fmt: str = "png", dpi: int = 180, pdf_password: str | None = None) -> bytes:
    """Export every page of a PDF into a ZIP archive of crisp PNG or JPEG images."""
    if fitz is None:
        raise RuntimeError("PyMuPDF is required.")
    fmt_clean = "jpeg" if (fmt or "").lower() in ("jpg", "jpeg") else "png"
    ext = "jpg" if fmt_clean == "jpeg" else "png"
    buf = io.BytesIO()
    with fitz.open(str(pdf_path)) as doc:
        if doc.needs_pass:
            if not pdf_password or not doc.authenticate(pdf_password):
                raise PermissionError("PDF is password-protected.")
        mat = fitz.Matrix(max(72, min(300, int(dpi))) / 72.0, max(72, min(300, int(dpi))) / 72.0)
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for i, p in enumerate(doc):
                pix = p.get_pixmap(matrix=mat, colorspace=fitz.csRGB, alpha=False)
                if fmt_clean == "png":
                    zf.writestr(f"page_{i + 1:02d}.png", pix.tobytes("png"))
                else:
                    im = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                    jb = io.BytesIO()
                    im.save(jb, format="JPEG", quality=90, optimize=True)
                    zf.writestr(f"page_{i + 1:02d}.{ext}", jb.getvalue())
    return buf.getvalue()


def watermark_pdf(pdf_path: Path, text: str, opacity: float = 0.22, pdf_password: str | None = None) -> bytes:
    """Apply a clean diagonal translucent text watermark across all PDF pages."""
    if fitz is None:
        raise RuntimeError("PyMuPDF is required.")
    wm = (text or "CONFIDENTIAL").strip()[:48] or "CONFIDENTIAL"
    with fitz.open(str(pdf_path)) as doc:
        if doc.needs_pass:
            if not pdf_password or not doc.authenticate(pdf_password):
                raise PermissionError("PDF is password-protected.")
        for p in doc:
            rect = p.rect
            fsize = max(24.0, min(68.0, rect.width * 0.085))
            # Center point with subtle diagonal rotation via Shape API
            tw = fitz.get_text_length(wm, fontname="hebo", fontsize=fsize)
            cx, cy = rect.width / 2.0, rect.height / 2.0
            sh = p.new_shape()
            sh.insert_text(
                fitz.Point(cx - tw / 2.0, cy),
                wm,
                fontsize=fsize,
                fontname="hebo",
                color=(0.35, 0.35, 0.38),
                fill_opacity=max(0.06, min(0.65, float(opacity))),
                morph=(fitz.Point(cx, cy), fitz.Matrix(35)),
            )
            sh.commit(overlay=True)
        return doc.tobytes(garbage=3, deflate=True)


def add_page_numbers_pdf(pdf_path: Path, position: str = "bottom_center", pdf_password: str | None = None) -> bytes:
    """Stamp clean 'Page X of Y' footer numbering onto every page of a PDF."""
    if fitz is None:
        raise RuntimeError("PyMuPDF is required.")
    with fitz.open(str(pdf_path)) as doc:
        if doc.needs_pass:
            if not pdf_password or not doc.authenticate(pdf_password):
                raise PermissionError("PDF is password-protected.")
        total = len(doc)
        for i, p in enumerate(doc):
            label = f"Page {i + 1} of {total}"
            fsize = 9.5
            tw = fitz.get_text_length(label, fontname="helv", fontsize=fsize)
            pw, ph = p.rect.width, p.rect.height
            if position == "bottom_right":
                x = pw - tw - 28.0
            elif position == "bottom_left":
                x = 28.0
            else:
                x = (pw - tw) / 2.0
            y = ph - 18.0
            p.insert_text((x, y), label, fontsize=fsize, fontname="helv", color=(0.25, 0.25, 0.28), overlay=True)
        return doc.tobytes(garbage=3, deflate=True)


def encrypt_pdf(pdf_path: Path, user_password: str, existing_password: str | None = None) -> bytes:
    """Password-protect a PDF using AES-256 encryption locally."""
    if fitz is None:
        raise RuntimeError("PyMuPDF is required.")
    pw = (user_password or "").strip()
    if len(pw) < 3:
        raise ValueError("Password must be at least 3 characters.")
    with fitz.open(str(pdf_path)) as doc:
        if doc.needs_pass:
            if not existing_password or not doc.authenticate(existing_password):
                raise PermissionError("Existing PDF password is required.")
        return doc.tobytes(
            garbage=3,
            deflate=True,
            encryption=fitz.PDF_ENCRYPT_AES_256,
            user_pw=pw,
            owner_pw=pw,
        )


def unlock_pdf_bytes(pdf_path: Path, password: str) -> bytes:
    """Return an unlocked PDF byte stream in memory (never overwrites original locked file automatically)."""
    if fitz is None:
        raise RuntimeError("PyMuPDF is required.")
    with fitz.open(str(pdf_path)) as doc:
        if doc.needs_pass:
            if not password or not doc.authenticate(password):
                raise ValueError("Incorrect PDF password.")
        return doc.tobytes(garbage=3, deflate=True)


def reverse_pdf_pages(pdf_path: Path, pdf_password: str | None = None) -> bytes:
    """Reverse the page order of a PDF (handy for back-to-front scans)."""
    if fitz is None:
        raise RuntimeError("PyMuPDF is required.")
    with fitz.open(str(pdf_path)) as doc:
        if doc.needs_pass:
            if not pdf_password or not doc.authenticate(pdf_password):
                raise PermissionError("PDF is password-protected.")
        if len(doc) <= 1:
            return doc.tobytes(garbage=3, deflate=True)
        doc.select(list(range(len(doc) - 1, -1, -1)))
        return doc.tobytes(garbage=3, deflate=True)


def repair_flatten_pdf(pdf_path: Path, pdf_password: str | None = None) -> bytes:
    """Repair broken PDF XREFs and strip/clean bloated objects so stubborn print drivers spool smoothly."""
    if fitz is None:
        raise RuntimeError("PyMuPDF is required.")
    with fitz.open(str(pdf_path)) as doc:
        if doc.needs_pass:
            if not pdf_password or not doc.authenticate(pdf_password):
                raise PermissionError("PDF is password-protected.")
        return doc.tobytes(garbage=4, deflate=True, clean=True)


def convert_or_resize_image(
    raw_bytes: bytes,
    out_fmt: str = "jpg",
    width: int | None = None,
    height: int | None = None,
    quality: int = 90,
) -> tuple[bytes, str]:
    """JellyKit image converter (JPG/PNG/WEBP) + exact pixel resizer for passport/SSC/UPSC forms."""
    fmt_map = {"jpg": ("JPEG", ".jpg"), "jpeg": ("JPEG", ".jpg"), "png": ("PNG", ".png"), "webp": ("WEBP", ".webp")}
    pil_fmt, ext = fmt_map.get((out_fmt or "jpg").lower().strip("."), ("JPEG", ".jpg"))
    with Image.open(io.BytesIO(raw_bytes)) as im:
        work = ImageOps.exif_transpose(im)
        work = work.convert("RGBA") if pil_fmt in ("PNG", "WEBP") and work.mode == "RGBA" else work.convert("RGB")
        if width and height and width >= 16 and height >= 16:
            work = work.resize((min(4000, int(width)), min(4000, int(height))), Image.Resampling.LANCZOS)
        elif width and width >= 16:
            nh = max(16, int(work.height * (int(width) / max(1, work.width))))
            work = work.resize((min(4000, int(width)), min(4000, nh)), Image.Resampling.LANCZOS)
        elif height and height >= 16:
            nw = max(16, int(work.width * (int(height) / max(1, work.height))))
            work = work.resize((min(4000, nw), min(4000, int(height))), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        save_kw: dict[str, Any] = {}
        if pil_fmt in ("JPEG", "WEBP"):
            save_kw["quality"] = max(20, min(98, int(quality)))
        if pil_fmt == "JPEG":
            save_kw["optimize"] = True
        work.save(buf, format=pil_fmt, **save_kw)
        return buf.getvalue(), ext

