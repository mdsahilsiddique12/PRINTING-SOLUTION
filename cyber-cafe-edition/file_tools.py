"""
LANPulse Cyber Cafe Edition — Phase 1 Core File & Smart Print Tools
Zero-bloat implementation using ONLY already-installed packages:
- PyMuPDF (fitz): Mixed-PDF Color/B&W page analysis, merge, split/extract, PDF compression
- Pillow + numpy: Image -> PDF, CSC target-KB compressor (20/50/100/200 KB & custom), chroma detection
- cryptography: PBKDF2-SHA256 + Fernet password-protected settings backup (.lpbackup)
"""

from __future__ import annotations

import base64
import io
import json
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
        "format": "lanpulse-cafe-backup-v1",
        "salt": base64.b64encode(salt).decode("ascii"),
        "token": token.decode("ascii"),
    }
    return json.dumps(envelope, indent=2).encode("utf-8")


def decrypt_encrypted_backup(raw_bytes: bytes, password: str) -> dict[str, Any]:
    if not password:
        raise ValueError("Enter the backup password.")
    try:
        envelope = json.loads(raw_bytes.decode("utf-8"))
        if envelope.get("format") != "lanpulse-cafe-backup-v1":
            raise ValueError("Not a valid LANPulse Cyber Café backup file.")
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
