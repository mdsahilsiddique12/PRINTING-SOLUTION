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


# ============================================================
# 5. Phase 3: Scan & Clean Filters (Magic Color / Crisp B&W / Original)
#    + Acrobat-Lite (Rotate, Delete Page, Sign & Stamp, Local Text Extract)
# ============================================================

def apply_scan_filter(img: Image.Image, mode: str = "original") -> Image.Image:
    """
    CamScanner / Acrobat-style document cleanup using ONLY Pillow + numpy (zero OpenCV bloat):
    - 'original': EXIF-fixed clean RGB
    - 'magic_color': whitens uneven paper shadows & boosts faded ink saturation/contrast
    - 'crisp_bw': local adaptive background normalization -> pure white page, sharp black text
    """
    rgb = ImageOps.exif_transpose(img).convert("RGB")
    mode = (mode or "original").lower().strip()
    if mode == "original":
        return rgb

    arr = np.asarray(rgb, dtype=np.float32)

    if mode == "magic_color":
        # Estimate smooth paper background via large downscale/upscale
        small_w = max(8, rgb.width // 32)
        small_h = max(8, rgb.height // 32)
        bg_est = np.asarray(
            rgb.resize((small_w, small_h), Image.Resampling.BILINEAR).resize((rgb.width, rgb.height), Image.Resampling.BILINEAR),
            dtype=np.float32,
        )
        # Flatten shadows by dividing against local paper luminance (with gentle clamp)
        bg_safe = np.maximum(bg_est, 95.0)
        norm = np.clip((arr / bg_safe) * 248.0, 0, 255)
        # Stretch contrast slightly and boost ink vibrancy
        norm = np.clip((norm - 18.0) * 1.12, 0, 255)
        mean = norm.mean(axis=2, keepdims=True)
        norm = np.clip(mean + (norm - mean) * 1.32, 0, 255)
        return Image.fromarray(norm.astype(np.uint8), mode="RGB")

    if mode == "crisp_bw":
        gray = rgb.convert("L")
        g_arr = np.asarray(gray, dtype=np.float32)
        small_w = max(8, rgb.width // 28)
        small_h = max(8, rgb.height // 28)
        bg_est = np.asarray(
            gray.resize((small_w, small_h), Image.Resampling.BILINEAR).resize((rgb.width, rgb.height), Image.Resampling.BILINEAR),
            dtype=np.float32,
        )
        # Adaptive shadow-normalized grayscale
        norm = np.clip((g_arr / np.maximum(bg_est, 65.0)) * 255.0, 0, 255)
        # Soft S-curve threshold: pure white paper, crisp dark ink (keeps smooth edges for print!)
        crisp = np.where(norm > 205, 255.0, np.where(norm < 125, norm * 0.25, (norm - 125.0) * 3.18))
        crisp_u8 = np.clip(crisp, 0, 255).astype(np.uint8)
        return Image.fromarray(crisp_u8, mode="L").convert("RGB")

    return rgb


def images_to_clean_pdf(
    image_bytes_list: list[bytes],
    scan_filter: str = "original",
    rotations: list[int] | None = None,
) -> bytes:
    """Build a crisp printable PDF from 1+ phone/gallery photos with per-page rotation & scan filter."""
    if not image_bytes_list:
        raise ValueError("No images provided.")
    pages: list[Image.Image] = []
    for idx, raw in enumerate(image_bytes_list):
        with Image.open(io.BytesIO(raw)) as im:
            fixed = ImageOps.exif_transpose(im).convert("RGB")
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


def extract_text_local(file_path: Path, pdf_password: str | None = None) -> dict[str, Any]:
    """
    Offline zero-cloud text extraction:
    1. For digital PDFs: instant native text via PyMuPDF.
    2. For scanned PDFs / images: uses optional pytesseract + Tesseract binary if installed on Windows PC.
    """
    ext = file_path.suffix.lower()
    text_parts: list[str] = []
    engine = "pymupdf"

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
            return {"ok": True, "engine": engine, "text": joined, "ocr_available": _has_tesseract()}

    # Try optional local Tesseract OCR for images or image-only scanned PDFs
    if _has_tesseract():
        import pytesseract  # type: ignore

        engine = "tesseract_ocr"
        if ext in IMAGE_EXTS:
            with Image.open(file_path) as im:
                txt = pytesseract.image_to_string(apply_scan_filter(im, "crisp_bw")).strip()
                return {"ok": True, "engine": engine, "text": txt, "ocr_available": True}
        if ext == ".pdf" and fitz is not None:
            with fitz.open(str(file_path)) as doc:
                if doc.needs_pass and pdf_password:
                    doc.authenticate(pdf_password)
                mat = fitz.Matrix(200.0 / 72.0, 200.0 / 72.0)
                for i, p in enumerate(doc):
                    pix = p.get_pixmap(matrix=mat, colorspace=fitz.csRGB, alpha=False)
                    im = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                    t = pytesseract.image_to_string(apply_scan_filter(im, "crisp_bw")).strip()
                    if t:
                        text_parts.append(f"--- Page {i + 1} ---\n{t}")
            return {"ok": True, "engine": engine, "text": "\n\n".join(text_parts).strip(), "ocr_available": True}

    return {
        "ok": False,
        "engine": "none",
        "ocr_available": False,
        "text": "",
        "message": "No embedded text found (scanned document). Install optional Tesseract OCR + pytesseract for offline scanned-image OCR.",
    }


def _has_tesseract() -> bool:
    import shutil

    try:
        import pytesseract  # type: ignore  # noqa: F401
    except ImportError:
        return False
    return bool(shutil.which("tesseract") or Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe").exists())

