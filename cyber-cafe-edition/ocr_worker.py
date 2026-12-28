"""
Isolated persistent OCR worker for LANPulse Cyber Cafe Edition.
Runs RapidOCR (ONNX Runtime) in a clean child Python process WITHOUT PyQt5 loaded so
PyQt5's older bundled msvcp140.dll (14.26) can never trigger 0xC0000005 in onnxruntime.

Modes:
  python ocr_worker.py --daemon    (keeps RapidOCR warm in RAM; JSON lines over stdin/stdout!)
  python ocr_worker.py extract <input_path> <output_json_path> [pdf_password]
  python ocr_worker.py searchable <input_path> <output_pdf_path> <output_json_path> [pdf_password]
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageOps

try:
    import fitz  # PyMuPDF
except ImportError:
    fitz = None

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".jfif", ".bmp", ".webp", ".gif", ".tif", ".tiff"}
_OCR_MAX_DIM = 1400  # Optimal speed/accuracy sweet spot for CPU ONNX inference


def _run_rapidocr(engine: Any, img: Image.Image) -> list[tuple[list[list[float]], str, float]]:
    rgb = ImageOps.exif_transpose(img).convert("RGB")
    w, h = rgb.size
    scale = 1.0
    if max(w, h) > _OCR_MAX_DIM:
        scale = _OCR_MAX_DIM / float(max(w, h))
        work = rgb.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.BILINEAR)
    else:
        work = rgb
    arr = np.asarray(work)
    res, _ = engine(arr)
    inv = 1.0 / scale
    out: list[tuple[list[list[float]], str, float]] = []
    for item in (res or []):
        try:
            box_raw, txt, conf = item[0], str(item[1]).strip(), float(item[2])
            if not txt:
                continue
            box = [[float(pt[0]) * inv, float(pt[1]) * inv] for pt in box_raw]
            out.append((box, txt, conf))
        except Exception:
            continue
    return out


def do_extract(engine: Any, input_path: Path, pdf_password: str | None) -> dict[str, Any]:
    ext = input_path.suffix.lower()
    if ext in IMAGE_EXTS:
        with Image.open(input_path) as im:
            lines = _run_rapidocr(engine, im)
        txt = "\n".join(t for _, t, _ in lines).strip()
        return {
            "ok": bool(txt),
            "engine": "rapidocr_ai",
            "text": txt,
            "ocr_available": True,
            "message": f"Offline AI OCR extracted {len(lines)} line(s) ({len(txt)} chars)." if txt else "No readable text detected in image.",
        }

    if ext == ".pdf" and fitz is not None:
        text_parts: list[str] = []
        total_lines = 0
        with fitz.open(str(input_path)) as doc:
            if doc.needs_pass:
                if not pdf_password or not doc.authenticate(pdf_password):
                    return {"ok": False, "engine": "rapidocr_ai", "error": "password_required", "message": "PDF is password-protected."}
            mat = fitz.Matrix(150.0 / 72.0, 150.0 / 72.0)
            for i, p in enumerate(doc):
                pix = p.get_pixmap(matrix=mat, colorspace=fitz.csRGB, alpha=False)
                im = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                lines = _run_rapidocr(engine, im)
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

    return {"ok": False, "engine": "none", "text": "", "ocr_available": True, "message": "Unsupported file type for OCR."}


def do_searchable(engine: Any, input_path: Path, out_pdf_path: Path, pdf_password: str | None) -> dict[str, Any]:
    if fitz is None:
        raise RuntimeError("PyMuPDF is required for searchable PDF generation.")
    ext = input_path.suffix.lower()
    out = fitz.open()
    total_lines = 0
    try:
        def _embed(pil_im: Image.Image, target_w: float, target_h: float) -> None:
            nonlocal total_lines
            rgb = ImageOps.exif_transpose(pil_im).convert("RGB")
            jb = io.BytesIO()
            rgb.save(jb, format="JPEG", quality=88, optimize=True)
            pg = out.new_page(width=target_w, height=target_h)
            pg.insert_image(pg.rect, stream=jb.getvalue())
            lines = _run_rapidocr(engine, rgb)
            sx = target_w / max(1, rgb.width)
            sy = target_h / max(1, rgb.height)
            for box, txt, _conf in lines:
                xs = [pt[0] for pt in box]
                ys = [pt[1] for pt in box]
                x0, y0, x1, y1 = min(xs) * sx, min(ys) * sy, max(xs) * sx, max(ys) * sy
                bh = max(4.0, y1 - y0)
                fsize = max(5.0, min(42.0, bh * 0.85))
                try:
                    pg.insert_text((x0, y1 - bh * 0.15), txt, fontsize=fsize, fontname="helv", render_mode=3)
                    total_lines += 1
                except Exception:
                    continue

        if ext in IMAGE_EXTS:
            with Image.open(input_path) as im:
                rgb = ImageOps.exif_transpose(im).convert("RGB")
                tw = 595.0
                th = tw * (rgb.height / max(1, rgb.width))
                _embed(rgb, tw, th)
        elif ext == ".pdf":
            with fitz.open(str(input_path)) as src:
                if src.needs_pass:
                    if not pdf_password or not src.authenticate(pdf_password):
                        return {"ok": False, "error": "password_required", "message": "PDF is password-protected."}
                mat = fitz.Matrix(160.0 / 72.0, 160.0 / 72.0)
                for sp in src:
                    pix = sp.get_pixmap(matrix=mat, colorspace=fitz.csRGB, alpha=False)
                    im = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                    _embed(im, sp.rect.width, sp.rect.height)
        else:
            return {"ok": False, "error": "unsupported", "message": "Searchable PDF supports PDFs and images only."}

        pdf_bytes = out.tobytes(garbage=3, deflate=True)
        out_pdf_path.write_bytes(pdf_bytes)
        return {"ok": True, "engine": "rapidocr_ai", "pages": len(out), "lines": total_lines, "size_kb": round(len(pdf_bytes) / 1024, 1)}
    finally:
        out.close()


def _daemon_loop() -> int:
    from rapidocr_onnxruntime import RapidOCR  # type: ignore

    # Keep ONNX model warm in RAM across all OCR calls!
    engine = RapidOCR()
    sys.stdout.write(json.dumps({"ready": True}) + "\n")
    sys.stdout.flush()
    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception as e:
            sys.stdout.write(json.dumps({"ok": False, "message": f"Bad request: {e}"}) + "\n")
            sys.stdout.flush()
            continue
        cmd = req.get("cmd")
        if cmd == "quit":
            break
        try:
            if cmd == "extract":
                res = do_extract(engine, Path(req["input"]), req.get("password") or None)
            elif cmd == "searchable":
                res = do_searchable(engine, Path(req["input"]), Path(req["output_pdf"]), req.get("password") or None)
            elif cmd == "ping":
                res = {"ok": True, "pong": True}
            else:
                res = {"ok": False, "message": f"Unknown cmd: {cmd}"}
        except Exception as e:
            res = {"ok": False, "engine": "rapidocr_ai", "text": "", "message": f"OCR error: {e}"}
        sys.stdout.write(json.dumps(res, ensure_ascii=False) + "\n")
        sys.stdout.flush()
    return 0


def main() -> int:
    if len(sys.argv) >= 2 and sys.argv[1] == "--daemon":
        return _daemon_loop()
    if len(sys.argv) < 4:
        return 2
    from rapidocr_onnxruntime import RapidOCR  # type: ignore

    engine = RapidOCR()
    mode = sys.argv[1]
    inp = Path(sys.argv[2])
    if mode == "extract":
        out_json = Path(sys.argv[3])
        pw = sys.argv[4] if len(sys.argv) > 4 else ""
        try:
            res = do_extract(engine, inp, pw or None)
        except Exception as e:
            res = {"ok": False, "engine": "rapidocr_ai", "text": "", "ocr_available": True, "message": f"OCR error: {e}"}
        out_json.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
        return 0
    if mode == "searchable" and len(sys.argv) >= 5:
        out_pdf = Path(sys.argv[3])
        out_json = Path(sys.argv[4])
        pw = sys.argv[5] if len(sys.argv) > 5 else ""
        try:
            res = do_searchable(engine, inp, out_pdf, pw or None)
        except Exception as e:
            res = {"ok": False, "engine": "rapidocr_ai", "message": f"Searchable PDF error: {e}"}
        out_json.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
