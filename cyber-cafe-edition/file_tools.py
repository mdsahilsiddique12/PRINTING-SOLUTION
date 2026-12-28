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

try:
    import cv2  # type: ignore
except ImportError:
    cv2 = None

_ocr_lock = threading.Lock()
_rapid_ocr_instance: Any = None
_rapid_ocr_checked = False


def _get_rapid_ocr() -> Any:
    """Lazy thread-safe loader for offline neural RapidOCR (zero external Tesseract exe required)."""
    global _rapid_ocr_instance, _rapid_ocr_checked
    if _rapid_ocr_checked:
        return _rapid_ocr_instance
    with _ocr_lock:
        if _rapid_ocr_checked:
            return _rapid_ocr_instance
        _rapid_ocr_checked = True
        try:
            from rapidocr_onnxruntime import RapidOCR  # type: ignore

            _rapid_ocr_instance = RapidOCR()
        except Exception:
            _rapid_ocr_instance = None
        return _rapid_ocr_instance


def _has_rapidocr() -> bool:
    import importlib.util

    return importlib.util.find_spec("rapidocr_onnxruntime") is not None


def ocr_engine_status() -> dict[str, bool]:
    has_r = _has_rapidocr()
    has_t = _has_tesseract()
    return {
        "rapidocr": has_r,
        "tesseract": has_t,
        "opencv": cv2 is not None,
        "ocr_ready": bool(has_r or has_t),
        "searchable_pdf": bool(fitz is not None and (has_r or has_t)),
    }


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
    Uses OpenCV when available; gracefully returns original image if no clear document quad is found
    so we never accidentally crop out real content.
    """
    rgb = ImageOps.exif_transpose(img).convert("RGB")
    if cv2 is None:
        return rgb
    try:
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


def _run_rapidocr_image(img: Image.Image) -> list[tuple[list[list[float]], str, float]]:
    """Run bundled offline neural RapidOCR on a PIL image. Returns [(quad_pts, text, conf), ...]."""
    engine = _get_rapid_ocr()
    if engine is None:
        return []
    arr = np.asarray(ImageOps.exif_transpose(img).convert("RGB"))
    res, _ = engine(arr)
    out: list[tuple[list[list[float]], str, float]] = []
    for item in (res or []):
        try:
            box, txt, conf = item[0], str(item[1]).strip(), float(item[2])
            if txt:
                out.append((box, txt, conf))
        except Exception:
            continue
    return out


def extract_text_local(file_path: Path, pdf_password: str | None = None) -> dict[str, Any]:
    """
    Offline zero-cloud Adobe-grade text extraction:
    1. Digital PDFs: instant native text via PyMuPDF.
    2. Scanned PDFs / images: bundled offline RapidOCR neural model (zero Tesseract install needed).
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

    # Path 2: Bundled neural RapidOCR (works 100% offline on scanned photos & receipts!)
    rapid = _get_rapid_ocr()
    if rapid is not None:
        if ext in IMAGE_EXTS:
            with Image.open(file_path) as im:
                lines = _run_rapidocr_image(im)
            txt = "\n".join(t for _, t, _ in lines).strip()
            return {
                "ok": bool(txt),
                "engine": "rapidocr_ai",
                "text": txt,
                "ocr_available": True,
                "message": f"Offline AI OCR extracted {len(lines)} line(s) ({len(txt)} chars)." if txt else "No readable text detected in image.",
            }
        if ext == ".pdf" and fitz is not None:
            with fitz.open(str(file_path)) as doc:
                if doc.needs_pass:
                    if not pdf_password or not doc.authenticate(pdf_password):
                        raise PermissionError("PDF is password-protected.")
                mat = fitz.Matrix(180.0 / 72.0, 180.0 / 72.0)
                total_lines = 0
                for i, p in enumerate(doc):
                    pix = p.get_pixmap(matrix=mat, colorspace=fitz.csRGB, alpha=False)
                    im = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                    lines = _run_rapidocr_image(im)
                    if lines:
                        total_lines += len(lines)
                        text_parts.append(f"--- Page {i + 1} ---\n" + "\n".join(t for _, t, _ in lines))
            joined = "\n\n".join(text_parts).strip()
            return {
                "ok": bool(joined),
                "engine": "rapidocr_ai",
                "text": joined,
                "ocr_available": True,
                "message": f"Offline AI OCR extracted {total_lines} line(s) ({len(joined)} chars)." if joined else "No readable text detected in scanned PDF.",
            }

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

    return {
        "ok": False,
        "engine": "none",
        "ocr_available": False,
        "text": "",
        "message": "No embedded text found. Install rapidocr-onnxruntime (or Tesseract OCR) for offline scanned-image OCR.",
    }


def make_searchable_pdf(file_path: Path, pdf_password: str | None = None, dpi: int = 180) -> tuple[bytes, dict[str, Any]]:
    """
    Adobe Acrobat-style 'Recognize Text' — embeds an invisible selectable/searchable text layer
    (PDF render_mode=3) aligned directly over every scanned page or image using offline RapidOCR.
    """
    if fitz is None:
        raise RuntimeError("PyMuPDF is required for searchable PDF generation.")
    rapid = _get_rapid_ocr()
    ext = file_path.suffix.lower()

    if rapid is not None:
        out = fitz.open()
        total_lines = 0
        try:
            def _embed_page_ocr(pil_im: Image.Image, target_w: float, target_h: float) -> None:
                nonlocal total_lines
                jb = io.BytesIO()
                rgb = ImageOps.exif_transpose(pil_im).convert("RGB")
                rgb.save(jb, format="JPEG", quality=88, optimize=True)
                pg = out.new_page(width=target_w, height=target_h)
                pg.insert_image(pg.rect, stream=jb.getvalue())
                lines = _run_rapidocr_image(rgb)
                sx = target_w / max(1, rgb.width)
                sy = target_h / max(1, rgb.height)
                for box, txt, _conf in lines:
                    xs = [pt[0] for pt in box]
                    ys = [pt[1] for pt in box]
                    x0, y0, x1, y1 = min(xs) * sx, min(ys) * sy, max(xs) * sx, max(ys) * sy
                    bh = max(4.0, y1 - y0)
                    fsize = max(5.0, min(42.0, bh * 0.85))
                    # render_mode=3 makes text invisible while keeping it fully selectable & Ctrl+F searchable!
                    try:
                        pg.insert_text((x0, y1 - bh * 0.15), txt, fontsize=fsize, fontname="helv", render_mode=3)
                        total_lines += 1
                    except Exception:
                        continue

            if ext in IMAGE_EXTS:
                with Image.open(file_path) as im:
                    rgb = ImageOps.exif_transpose(im).convert("RGB")
                    # Fit cleanly to standard A4-equivalent point height preserving aspect
                    tw = 595.0
                    th = tw * (rgb.height / max(1, rgb.width))
                    _embed_page_ocr(rgb, tw, th)
            elif ext == ".pdf":
                with fitz.open(str(file_path)) as src:
                    if src.needs_pass:
                        if not pdf_password or not src.authenticate(pdf_password):
                            raise PermissionError("PDF is password-protected.")
                    mat = fitz.Matrix(dpi / 72.0, dpi / 72.0)
                    for sp in src:
                        pix = sp.get_pixmap(matrix=mat, colorspace=fitz.csRGB, alpha=False)
                        im = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                        _embed_page_ocr(im, sp.rect.width, sp.rect.height)
            else:
                raise ValueError("Searchable PDF supports PDFs and images only.")
            pdf_bytes = out.tobytes(garbage=3, deflate=True)
            return pdf_bytes, {"engine": "rapidocr_ai", "pages": len(out), "lines": total_lines, "size_kb": round(len(pdf_bytes) / 1024, 1)}
        finally:
            out.close()

    # Fallback: Tesseract native PDF generator
    if _has_tesseract():
        import pytesseract  # type: ignore

        lang = _tesseract_lang_arg()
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

    raise RuntimeError("No offline OCR engine available. Install rapidocr-onnxruntime or Tesseract OCR.")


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

