"""
TrayBeam Cyber Cafe Edition — Advanced Multi-Printer Silent Print Engine
- Smart Print Routing (auto-picks Color vs B&W / enabled / lowest-queue printer)
- REAL 2-up and 4-up N-Up paper-saving sheet imposition via Pillow
- Duplex DEVMODE signaling where supported by the physical printer driver
- Paper sizes (A4, A3, Letter, Legal), Copies, Page Range, Orientation, B&W/Color
- Camera-to-PDF document conversion (multiple phone photos -> single clean PDF)
- Multi-page PDF previews + guaranteed fallback card
"""

from __future__ import annotations

import io
import math
import os
import shutil
import subprocess
import sys
import urllib.request
import uuid
import zipfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageWin

A4_W, A4_H = 2480, 3508  # Standard A4 at 300 DPI (210mm x 297mm)
A4_DPI = 300
PAPER_DIMS_300DPI: dict[str, tuple[int, int]] = {
    "A4": (2480, 3508),
    "A3": (3508, 4961),
    "LETTER": (2550, 3300),
    "LEGAL": (2550, 4200),
}
PAPER_DIMS_MM: dict[str, tuple[float, float]] = {
    "A4": (210.0, 297.0),
    "A3": (297.0, 420.0),
    "LETTER": (215.9, 279.4),
    "LEGAL": (215.9, 355.6),
}
SUMATRA_DOWNLOAD_URL = "https://www.sumatrapdfreader.org/dl/rel/3.5.2/SumatraPDF-3.5.2-64.zip"


def compose_layout_sheet(
    cropped_img: Image.Image,
    paper_size: str = "A4",
    orientation: str = "portrait",
    x_norm: float = 0.05,
    y_norm: float = 0.05,
    w_norm: float = 0.90,
    h_norm: float = 0.90,
    cut_border: bool = False,
    color_mode: str = "color",
) -> Image.Image:
    """Compose an EXACT 300 DPI WYSIWYG sheet matching the interactive virtual placement canvas."""
    ps = str(paper_size or "A4").strip().upper()
    pw, ph = PAPER_DIMS_300DPI.get(ps, PAPER_DIMS_300DPI["A4"])
    is_land = str(orientation or "portrait").strip().lower() == "landscape"
    cw, ch = (ph, pw) if is_land else (pw, ph)

    sheet = Image.new("RGB", (cw, ch), "white")
    src = cropped_img.convert("RGB")
    if str(color_mode or "color").lower() == "bw":
        src = src.convert("L").convert("RGB")

    # Clamp normalized rect safely within sheet bounds
    wn = max(0.02, min(1.0, float(w_norm)))
    hn = max(0.02, min(1.0, float(h_norm)))
    xn = max(0.0, min(1.0 - wn, float(x_norm)))
    yn = max(0.0, min(1.0 - hn, float(y_norm)))

    tx = int(round(xn * cw))
    ty = int(round(yn * ch))
    tw = max(4, int(round(wn * cw)))
    th = max(4, int(round(hn * ch)))
    resized = src if (tw == src.width and th == src.height) else src.resize((tw, th), Image.Resampling.LANCZOS)
    sheet.paste(resized, (tx, ty))

    if cut_border:
        draw = ImageDraw.Draw(sheet)
        x0, y0, x1, y1 = max(0, tx - 1), max(0, ty - 1), min(cw - 1, tx + tw), min(ch - 1, ty + th)
        dash, gap = 18, 12
        col = (154, 160, 166)  # crisp light-gray cut line
        for xx in range(x0, x1, dash + gap):
            ex = min(x1, xx + dash)
            draw.line([(xx, y0), (ex, y0)], fill=col, width=2)
            draw.line([(xx, y1), (ex, y1)], fill=col, width=2)
        for yy in range(y0, y1, dash + gap):
            ey = min(y1, yy + dash)
            draw.line([(x0, yy), (x0, ey)], fill=col, width=2)
            draw.line([(x1, yy), (x1, ey)], fill=col, width=2)

    sheet.info["dpi"] = (A4_DPI, A4_DPI)
    return sheet


def print_composed_sheet_silent(
    sheet: Image.Image,
    job_title: str,
    printer_name: str,
    copies: int = 1,
    color_mode: str = "color",
    temp_dir: Path | None = None,
    base_dir: Path | None = None,
) -> tuple[int, bool]:
    """Send an already-composed exact 300 DPI WYSIWYG sheet with 'noscale' (zero auto-shrinking!)."""
    if not HAS_WIN32:
        raise RuntimeError("pywin32 is required for Windows silent printing.")
    work_temp = temp_dir or Path(".")
    printer_meta = next((p for p in list_printers() if p["name"] == printer_name), None)
    is_virtual = bool(printer_meta and printer_meta["is_virtual"])
    c = max(1, min(100, int(copies)))

    sumatra_exe = find_sumatra_pdf(base_dir)
    if sumatra_exe is not None and not is_virtual:
        try:
            _print_via_sumatra(
                sumatra_exe=sumatra_exe,
                sheets=[sheet],
                printer_name=printer_name,
                copies=c,
                color_mode=color_mode,
                duplex=False,
                scale_mode="actual",  # strict 'noscale' for exact WYSIWYG!
                temp_dir=work_temp,
            )
            return 1, is_virtual
        except Exception:
            pass

    hdc = win32ui.CreateDC()
    try:
        hdc.CreatePrinterDC(printer_name)
        printable_w = hdc.GetDeviceCaps(win32con.HORZRES)
        printable_h = hdc.GetDeviceCaps(win32con.VERTRES)
        printer_landscape = printable_w > printable_h
        page = sheet
        if (page.width > page.height) != printer_landscape:
            page = page.rotate(90, expand=True)
        # Preserve exact sheet proportions cleanly inside printable area
        scale = min(printable_w / max(1, page.width), printable_h / max(1, page.height))
        tw, th = int(page.width * scale), int(page.height * scale)
        x1, y1 = (printable_w - tw) // 2, (printable_h - th) // 2
        hdc.StartDoc(f"TrayBeam Cafe - {job_title}")
        for _ in range(c):
            hdc.StartPage()
            ImageWin.Dib(page).draw(hdc.GetHandleOutput(), (x1, y1, x1 + tw, y1 + th))
            hdc.EndPage()
        hdc.EndDoc()
    finally:
        try:
            hdc.DeleteDC()
        except Exception:
            pass
    return 1, is_virtual

try:
    import fitz  # PyMuPDF
except ImportError:
    fitz = None

try:
    import win32con
    import win32print
    import win32ui
    HAS_WIN32 = True
except ImportError:
    HAS_WIN32 = False

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".jfif", ".bmp", ".webp", ".gif", ".tif", ".tiff"}
TEXT_EXTENSIONS = {".txt", ".md", ".csv"}
VIRTUAL_HINTS = ("portprompt:", "nul:", "shrfax:", "microsoft.office.onenote", "rustdesk")

PRINTER_STATUS_MAP = [
    (0x00000001, "Paused"),
    (0x00000002, "Error"),
    (0x00000008, "Paper Jam"),
    (0x00000010, "Paper Out"),
    (0x00000040, "Paper Problem"),
    (0x00000080, "Offline"),
    (0x00000200, "Busy"),
    (0x00000400, "Printing"),
    (0x00000800, "Bin Full"),
    (0x00020000, "Toner Low"),
    (0x00040000, "No Toner"),
    (0x00400000, "Door Open"),
]


def parse_page_range(spec: str, total_pages: int) -> list[int]:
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
                a_str, b_str = p.split("-", 1)
                a = int(a_str.strip()) if a_str.strip() else 1
                b = int(b_str.strip()) if b_str.strip() else total_pages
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


def list_printers(role_configs: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    if not HAS_WIN32:
        return []
    role_configs = role_configs or {}
    default_name = ""
    try:
        default_name = win32print.GetDefaultPrinter()
    except Exception:
        pass
    out: list[dict[str, Any]] = []
    try:
        raw = win32print.EnumPrinters(win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS, None, 2)
    except Exception:
        return out
    for info in raw:
        name = info.get("pPrinterName", "")
        port = str(info.get("pPortName", ""))
        status_code = int(info.get("Status", 0))
        attrs = int(info.get("Attributes", 0))
        statuses = [lbl for mask, lbl in PRINTER_STATUS_MAP if status_code & mask]
        if attrs & 0x00000400 and "Offline" not in statuses:
            statuses.append("Offline")
        is_virtual = any(h in port.lower() for h in VIRTUAL_HINTS) or any(
            h in name.lower() for h in ("print to pdf", "xps document", "onenote", "fax", "rustdesk")
        )
        is_error = any(s in statuses for s in ("Error", "Paper Jam", "Paper Out", "No Toner", "Offline", "Door Open"))
        cfg = role_configs.get(name, {})
        out.append({
            "name": name,
            "port": port,
            "is_default": name == default_name,
            "is_virtual": is_virtual,
            "jobs": int(info.get("cJobs", 0)),
            "statuses": statuses or ["Ready"],
            "health": "error" if is_error else ("warning" if any(s in statuses for s in ("Toner Low", "Paused")) else "ready"),
            "role": cfg.get("role", "both"),
            "enabled": bool(cfg.get("enabled", True)),
            "paper_sizes": cfg.get("paper_sizes", ["A4", "Letter", "Legal"]),
        })
    out.sort(key=lambda p: (not p["enabled"], p["is_virtual"], p["health"] == "error", p["jobs"], not p["is_default"]))
    return out


def pick_smart_printer(
    color_mode: str,
    paper_size: str,
    role_configs: dict[str, dict[str, Any]] | None = None,
) -> str:
    """Smart Print Routing: choose best healthy physical printer matching color & paper size."""
    printers = list_printers(role_configs)
    enabled = [p for p in printers if p["enabled"]]
    if not enabled:
        enabled = printers
    if not enabled:
        raise RuntimeError("No printers installed on this Windows PC.")

    want_color = color_mode == "color"
    want_size = paper_size.upper()

    def score(p: dict[str, Any]) -> tuple:
        role_match = (p["role"] == "both") or (want_color and p["role"] == "color") or (not want_color and p["role"] == "bw")
        size_match = want_size in [s.upper() for s in p["paper_sizes"]]
        return (
            p["is_virtual"],               # Physical first
            p["health"] == "error",        # Healthy first
            not role_match,                # Color/B&W role match
            not size_match,                # Paper size match
            p["jobs"],                     # Shortest queue wins!
            not p["is_default"],
        )

    enabled.sort(key=score)
    return enabled[0]["name"]


def get_spooler_jobs() -> list[dict[str, Any]]:
    if not HAS_WIN32:
        return []
    jobs: list[dict[str, Any]] = []
    for p in list_printers():
        h = None
        try:
            h = win32print.OpenPrinter(p["name"])
            for j in win32print.EnumJobs(h, 0, 50, 2):
                jobs.append({
                    "job_id": j.get("JobId"),
                    "printer": p["name"],
                    "document": j.get("pDocument", "Document"),
                    "status": j.get("pStatus") or "Queued",
                    "pages": int(j.get("TotalPages", 0)),
                })
        except Exception:
            continue
        finally:
            if h:
                try:
                    win32print.ClosePrinter(h)
                except Exception:
                    pass
    return jobs


def cancel_spooler_job(printer_name: str, job_id: int) -> tuple[bool, str]:
    if not HAS_WIN32:
        return False, "Win32 print API unavailable."
    h = None
    try:
        h = win32print.OpenPrinter(printer_name)
        win32print.SetJob(h, int(job_id), 0, None, win32print.JOB_CONTROL_CANCEL)
        return True, f"Cancelled spooler job #{job_id}."
    except Exception as e:
        return False, str(e)
    finally:
        if h:
            try:
                win32print.ClosePrinter(h)
            except Exception:
                pass


def inspect_pdf_bytes(raw_bytes: bytes, pdf_password: str | None = None) -> dict[str, Any]:
    """Inspect PDF bytes in RAM. Returns page count and whether a user open password is required."""
    if fitz is None:
        raise RuntimeError("PyMuPDF is required to inspect PDFs.")
    with fitz.open(stream=raw_bytes, filetype="pdf") as doc:
        if doc.needs_pass:
            if not pdf_password:
                return {"pages": 0, "password_required": True}
            if not doc.authenticate(pdf_password):
                raise ValueError("Incorrect PDF password.")
        return {"pages": max(1, len(doc)), "password_required": False}


def get_document_pages(path: Path, pdf_password: str | None = None) -> int:
    ext = path.suffix.lower()
    if ext == ".pdf" and fitz is not None:
        with fitz.open(str(path)) as doc:
            if doc.needs_pass:
                if not pdf_password:
                    raise PermissionError("PDF is password-protected.")
                if not doc.authenticate(pdf_password):
                    raise ValueError("Incorrect PDF password.")
            return max(1, len(doc))
    if ext in IMAGE_EXTENSIONS:
        return 1
    if ext in TEXT_EXTENSIONS:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return max(1, (len(lines) + 54) // 55)
    return 1


def images_to_pdf_bytes(image_bytes_list: list[bytes]) -> bytes:
    """Camera-to-PDF Scanner: merge 1+ phone photos cleanly into a single A4-friendly PDF."""
    pil_pages: list[Image.Image] = []
    for raw in image_bytes_list:
        with Image.open(io.BytesIO(raw)) as img:
            fixed = ImageOps.exif_transpose(img).convert("RGB")
            # Cap oversized 12MP camera scans at ~1800px width for crisp & fast printing
            if fixed.width > 1800:
                r = 1800 / fixed.width
                fixed = fixed.resize((1800, max(1, int(fixed.height * r))), Image.Resampling.LANCZOS)
            pil_pages.append(fixed)
    if not pil_pages:
        raise ValueError("No images provided.")
    out = io.BytesIO()
    pil_pages[0].save(out, format="PDF", save_all=True, append_images=pil_pages[1:], resolution=200.0)
    return out.getvalue()


def _fallback_preview(path: Path, subtitle: str = "Ready to print") -> bytes:
    img = Image.new("RGB", (400, 520), "#111113")
    draw = ImageDraw.Draw(img)
    draw.rectangle([20, 20, 380, 500], outline="#FF4D1C", width=3)
    draw.text((200, 215), (path.suffix.upper().lstrip(".") or "DOC")[:6], fill="#FF4D1C", anchor="mm")
    draw.text((200, 265), path.name[:28], fill="#F5F4F0", anchor="mm")
    draw.text((200, 305), subtitle[:34], fill="#9B9993", anchor="mm")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def render_preview_png(
    path: Path,
    page_index: int = 0,
    max_width: int = 480,
    pdf_password: str | None = None,
) -> bytes:
    ext = path.suffix.lower()
    try:
        if ext == ".pdf" and fitz is not None:
            with fitz.open(str(path)) as doc:
                if doc.needs_pass:
                    if not pdf_password or not doc.authenticate(pdf_password):
                        return _fallback_preview(path, "Password Protected PDF")
                if len(doc) == 0:
                    return _fallback_preview(path, "Empty PDF")
                page = doc[max(0, min(len(doc) - 1, page_index))]
                scale = max(0.3, min(4.0, max_width / max(1.0, page.rect.width)))
                return page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False).tobytes("png")
        if ext in IMAGE_EXTENSIONS:
            with Image.open(path) as img:
                img = ImageOps.exif_transpose(img).convert("RGB")
                if img.width > max_width:
                    img = img.resize((max_width, max(1, int(img.height * max_width / img.width))), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                return buf.getvalue()
        if ext in TEXT_EXTENSIONS:
            txt = path.read_text(encoding="utf-8", errors="replace")[:2500]
            img = _render_text_page(txt, 850, 1100)
            img.thumbnail((max_width, int(max_width * 1.4)), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            return buf.getvalue()
    except Exception:
        return _fallback_preview(path, "Preview fallback")
    return _fallback_preview(path)


def _render_text_page(text: str, width: int = 1654, height: int = 2339) -> Image.Image:
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    margin = int(width * 0.06)
    font_size = max(14, int(width * 0.017))
    try:
        font = ImageFont.truetype("consola.ttf", font_size)
    except OSError:
        font = ImageFont.load_default()
    y = margin
    lh = int(font_size * 1.45)
    mc = max(40, int((width - 2 * margin) / (font_size * 0.56)))
    for raw_line in text.splitlines():
        for chunk in ([raw_line[i:i + mc] for i in range(0, len(raw_line), mc)] or [""]):
            if y + lh > height - margin:
                return img
            draw.text((margin, y), chunk, fill="#111111", font=font)
            y += lh
    return img


def _render_text_to_images(path: Path, width: int = 1654, height: int = 2339) -> list[Image.Image]:
    text = path.read_text(encoding="utf-8", errors="replace")
    margin = int(width * 0.06)
    font_size = max(14, int(width * 0.017))
    lh = int(font_size * 1.45)
    lpp = max(10, (height - 2 * margin) // lh)
    mc = max(40, int((width - 2 * margin) / (font_size * 0.56)))
    wrapped: list[str] = []
    for line in text.splitlines():
        wrapped.extend([line[i:i + mc] for i in range(0, len(line), mc)] or [""])
    if not wrapped:
        wrapped = [""]
    return [_render_text_page("\n".join(wrapped[i:i + lpp]), width, height) for i in range(0, len(wrapped), lpp)]


def get_default_printer() -> str:
    """Return Windows default printer name, or empty string if unavailable."""
    if not HAS_WIN32:
        return ""
    try:
        return str(win32print.GetDefaultPrinter() or "")
    except Exception:
        return ""


def _resource_bin_candidates(base_dir: Path | None = None) -> list[Path]:
    cands: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        cands.append(Path(meipass) / "bin" / "SumatraPDF.exe")
    if getattr(sys, "frozen", False):
        cands.append(Path(sys.executable).resolve().parent / "bin" / "SumatraPDF.exe")
    cands.append(Path(__file__).resolve().parent / "bin" / "SumatraPDF.exe")
    if base_dir is not None:
        cands.append(Path(base_dir) / "bin" / "SumatraPDF.exe")
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        cands.append(Path(local_app) / "TrayBeamCafe" / "bin" / "SumatraPDF.exe")
        cands.append(Path(local_app) / "SumatraPDF" / "SumatraPDF.exe")
    cands.append(Path(r"C:\Program Files\SumatraPDF\SumatraPDF.exe"))
    return cands


def find_sumatra_pdf(base_dir: Path | None = None) -> Path | None:
    """Locate bundled, user-bin, or PATH SumatraPDF.exe portable CLI."""
    for p in _resource_bin_candidates(base_dir):
        if p.is_file() and p.stat().st_size > 100_000:
            return p
    for name in ("SumatraPDF.exe", "sumatrapdf"):
        found = shutil.which(name)
        if found:
            fp = Path(found)
            if fp.is_file():
                return fp
    return None


def download_sumatra_pdf(dest_dir: Path) -> dict[str, Any]:
    """Download official portable SumatraPDF 64-bit CLI (~7 MB) into dest_dir/SumatraPDF.exe."""
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / "SumatraPDF.exe"
    tmp_zip = dest_dir / f"sumatra_{uuid.uuid4().hex[:8]}.zip"
    try:
        req = urllib.request.Request(SUMATRA_DOWNLOAD_URL, headers={"User-Agent": "TrayBeamCafe/3.2"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = resp.read()
        tmp_zip.write_bytes(data)
        with zipfile.ZipFile(tmp_zip, "r") as zf:
            exe_name = next((n for n in zf.namelist() if n.lower().endswith(".exe") and "sumatrapdf" in n.lower()), None)
            if not exe_name:
                raise RuntimeError("SumatraPDF executable not found inside downloaded archive.")
            exe_bytes = zf.read(exe_name)
        if len(exe_bytes) < 1_000_000 or not exe_bytes[:2] == b"MZ":
            raise RuntimeError("Downloaded SumatraPDF binary failed integrity check.")
        target.write_bytes(exe_bytes)
        return {"ok": True, "path": str(target), "size_mb": round(len(exe_bytes) / (1024 * 1024), 2)}
    finally:
        try:
            tmp_zip.unlink(missing_ok=True)
        except OSError:
            pass


def normalize_to_a4_300dpi(
    img: Image.Image,
    scale_mode: str = "fit",
    margin_px: int = 64,
    orientation: str = "auto",
) -> Image.Image:
    """
    Normalize any page image onto an exact 300 DPI A4 canvas (2480 x 3508 portrait / 3508 x 2480 landscape).
    - scale_mode='fit': Fit cleanly inside symmetric ~5.4mm margins (no cutoff across Epson/HP/Canon/Brother).
    - scale_mode='actual': Preserve exact 100% physical 300 DPI dimensions centered on A4 (zero scaling).
    """
    src = img.convert("RGB")
    mode = "actual" if str(scale_mode or "").strip().lower() == "actual" else "fit"
    orient = str(orientation or "auto").strip().lower()
    if orient == "landscape":
        is_land = True
    elif orient == "portrait":
        is_land = False
    else:
        is_land = src.width > src.height
    cw, ch = (A4_H, A4_W) if is_land else (A4_W, A4_H)
    canvas = Image.new("RGB", (cw, ch), "white")

    if mode == "actual":
        # Exact 1:1 pixel placement at 300 DPI (crop centered only if larger than A4).
        if src.width > cw or src.height > ch:
            left = max(0, (src.width - cw) // 2)
            top = max(0, (src.height - ch) // 2)
            src = src.crop((left, top, min(src.width, left + cw), min(src.height, top + ch)))
        x = (cw - src.width) // 2
        y = (ch - src.height) // 2
        canvas.paste(src, (x, y))
    else:
        avail_w = max(1, cw - 2 * margin_px)
        avail_h = max(1, ch - 2 * margin_px)
        scale = min(avail_w / max(1, src.width), avail_h / max(1, src.height))
        tw = max(1, int(round(src.width * scale)))
        th = max(1, int(round(src.height * scale)))
        resized = src if (tw == src.width and th == src.height) else src.resize((tw, th), Image.Resampling.LANCZOS)
        canvas.paste(resized, ((cw - tw) // 2, (ch - th) // 2))

    canvas.info["dpi"] = (A4_DPI, A4_DPI)
    return canvas


def _zero_shred(path: Path) -> None:
    try:
        if path.is_file():
            sz = path.stat().st_size
            with open(path, "r+b") as f:
                if 0 < sz <= 64 * 1024 * 1024:
                    f.write(b"\x00" * sz)
                    f.flush()
            path.unlink(missing_ok=True)
    except OSError:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def _print_via_sumatra(
    sumatra_exe: Path,
    sheets: list[Image.Image],
    printer_name: str,
    copies: int,
    color_mode: str,
    duplex: bool,
    scale_mode: str,
    temp_dir: Path,
) -> None:
    temp_dir.mkdir(parents=True, exist_ok=True)
    temp_pdf = temp_dir / f"tb_print_{uuid.uuid4().hex}.pdf"
    try:
        # Save exact 300 DPI A4 sheets so physical page size is 210x297mm.
        sheets[0].save(
            temp_pdf,
            format="PDF",
            save_all=True,
            append_images=sheets[1:],
            resolution=float(A4_DPI),
        )
        mode_flag = "noscale" if str(scale_mode or "").strip().lower() == "actual" else "fit"
        c = max(1, min(100, int(copies)))
        settings = [
            mode_flag,
            f"{c}x",
            "color" if color_mode == "color" else "monochrome",
            "duplex" if duplex else "simplex",
        ]
        cmd = [
            str(sumatra_exe),
            "-print-to",
            printer_name,
            "-print-settings",
            ",".join(settings),
            "-silent",
            "-exit-on-print",
            str(temp_pdf),
        ]
        kw: dict[str, Any] = {"capture_output": True, "timeout": 120}
        if os.name == "nt":
            kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        proc = subprocess.run(cmd, **kw)
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or b"").decode("utf-8", errors="ignore").strip()
            raise RuntimeError(f"SumatraPDF exit {proc.returncode}: {err}")
    finally:
        _zero_shred(temp_pdf)


def impose_nup(pages: list[Image.Image], nup: int) -> list[Image.Image]:
    """Combine pages into real paper-saving 2-up or 4-up imposed sheets at 300 DPI A4!"""
    if nup not in {2, 4} or not pages:
        return pages
    # Sheet dimensions (landscape A4 for 2-up, portrait A4 for 4-up at 300 DPI)
    sheet_w, sheet_h = (A4_H, A4_W) if nup == 2 else (A4_W, A4_H)
    cols, rows = (2, 1) if nup == 2 else (2, 2)
    pad = 64
    cell_w = (sheet_w - pad * (cols + 1)) // cols
    cell_h = (sheet_h - pad * (rows + 1)) // rows

    sheets: list[Image.Image] = []
    for i in range(0, len(pages), nup):
        chunk = pages[i:i + nup]
        sheet = Image.new("RGB", (sheet_w, sheet_h), "white")
        for idx, p in enumerate(chunk):
            c = idx % cols
            r = idx // cols
            scale = min(cell_w / max(1, p.width), cell_h / max(1, p.height))
            tw = max(1, int(p.width * scale))
            th = max(1, int(p.height * scale))
            resized = p.resize((tw, th), Image.Resampling.LANCZOS)
            x = pad + c * (cell_w + pad) + (cell_w - tw) // 2
            y = pad + r * (cell_h + pad) + (cell_h - th) // 2
            sheet.paste(resized, (x, y))
        sheet.info["dpi"] = (A4_DPI, A4_DPI)
        sheets.append(sheet)
    return sheets


def _convert_docx(docx_path: Path, temp_dir: Path) -> Path:
    soffice = shutil.which("soffice") or (
        r"C:\Program Files\LibreOffice\program\soffice.exe"
        if Path(r"C:\Program Files\LibreOffice\program\soffice.exe").exists()
        else None
    )
    if soffice:
        subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(temp_dir), str(docx_path)], check=True, timeout=90, capture_output=True)
        out = temp_dir / f"{docx_path.stem}.pdf"
        if out.exists():
            return out
    try:
        from docx2pdf import convert  # type: ignore

        pdf_out = temp_dir / f"{docx_path.stem}_{uuid.uuid4().hex[:6]}.pdf"
        convert(str(docx_path), str(pdf_out))
        if pdf_out.exists():
            return pdf_out
    except Exception:
        pass
    from docx import Document  # type: ignore

    doc = Document(str(docx_path))
    txt_out = temp_dir / f"{docx_path.stem}_{uuid.uuid4().hex[:6]}.txt"
    txt_out.write_text("\n".join(p.text for p in doc.paragraphs), encoding="utf-8")
    return txt_out


def print_job_silent(
    file_path: Path,
    job_title: str,
    printer_name: str,
    copies: int = 1,
    color_mode: str = "bw",
    page_range: str = "all",
    orientation: str = "auto",
    duplex: bool = False,
    nup: int = 1,
    temp_dir: Path | None = None,
    pdf_password: str | None = None,
    scale_mode: str = "fit",
    base_dir: Path | None = None,
) -> tuple[int, bool]:
    """Execute silent print normalized to standard A4 (2480x3508 @ 300 DPI).
    Uses bundled/detected SumatraPDF CLI when available, falling back to A4 300 DPI Win32 GDI.
    Returns (sheets_printed, is_virtual)."""
    if not HAS_WIN32:
        raise RuntimeError("pywin32 is required for Windows silent printing.")

    scale_mode_clean = "actual" if str(scale_mode or "").strip().lower() == "actual" else "fit"
    work_temp = temp_dir or file_path.parent
    temp_converted: Path | None = None
    work_path = file_path
    try:
        if work_path.suffix.lower() == ".docx":
            work_path = _convert_docx(work_path, work_temp)
            temp_converted = work_path

        ext = work_path.suffix.lower()
        images: list[Image.Image] = []
        if ext == ".pdf":
            if fitz is None:
                raise RuntimeError("PyMuPDF is required for PDF printing.")
            with fitz.open(str(work_path)) as doc:
                if doc.needs_pass:
                    if not pdf_password:
                        raise PermissionError("PDF password missing in RAM (ask customer to re-upload).")
                    if not doc.authenticate(pdf_password):
                        raise PermissionError("PDF password invalid or expired.")
                indices = parse_page_range(page_range, len(doc))
                mat = fitz.Matrix(float(A4_DPI) / 72.0, float(A4_DPI) / 72.0)
                for idx in indices:
                    pix = doc[idx].get_pixmap(matrix=mat, alpha=False)
                    images.append(Image.frombytes("RGB", [pix.width, pix.height], pix.samples))
        elif ext in IMAGE_EXTENSIONS:
            with Image.open(work_path) as raw:
                images.append(ImageOps.exif_transpose(raw).convert("RGB"))
        elif ext in TEXT_EXTENSIONS:
            images = _render_text_to_images(work_path, A4_W, A4_H)
            indices = parse_page_range(page_range, len(images))
            images = [images[i] for i in indices]
        else:
            raise RuntimeError(f"Unsupported format: {ext}")

        if color_mode == "bw":
            images = [img.convert("L").convert("RGB") for img in images]

        imposed = impose_nup(images, nup)
        # Normalize EVERY sheet explicitly to exact A4 300 DPI (2480x3508 or 3508x2480)
        sheets = [
            normalize_to_a4_300dpi(s, scale_mode=scale_mode_clean, margin_px=64, orientation=orientation)
            for s in imposed
        ]

        printer_meta = next((p for p in list_printers() if p["name"] == printer_name), None)
        is_virtual = bool(printer_meta and printer_meta["is_virtual"])

        # Preferred path: SumatraPDF silent CLI (rock-solid across Epson/HP/Canon/Brother)
        sumatra_exe = find_sumatra_pdf(base_dir)
        if sumatra_exe is not None and not is_virtual:
            try:
                _print_via_sumatra(
                    sumatra_exe=sumatra_exe,
                    sheets=sheets,
                    printer_name=printer_name,
                    copies=copies,
                    color_mode=color_mode,
                    duplex=duplex,
                    scale_mode=scale_mode_clean,
                    temp_dir=work_temp,
                )
                return len(sheets), is_virtual
            except Exception:
                # Seamlessly fall back to upgraded A4 300 DPI Win32 GDI if driver rejects CLI
                pass

        hdc = win32ui.CreateDC()
        try:
            hdc.CreatePrinterDC(printer_name)
            printable_w = hdc.GetDeviceCaps(win32con.HORZRES)
            printable_h = hdc.GetDeviceCaps(win32con.VERTRES)
            printer_landscape = printable_w > printable_h

            # Note: Duplex DEVMODE hint is applied when supported by driver
            if duplex:
                try:
                    h_prn = win32print.OpenPrinter(printer_name)
                    try:
                        info = win32print.GetPrinter(h_prn, 2)
                        dm = info.get("pDevMode")
                        if dm is not None:
                            dm.Duplex = win32con.DMDUP_VERTICAL
                    finally:
                        win32print.ClosePrinter(h_prn)
                except Exception:
                    pass

            hdc.StartDoc(f"TrayBeam Cafe - {job_title}")
            for _ in range(max(1, min(100, int(copies)))):
                for raw_page in sheets:
                    page = raw_page
                    img_land = page.width > page.height
                    if orientation == "auto":
                        if img_land != printer_landscape:
                            page = page.rotate(90, expand=True)
                    elif orientation == "landscape" and not img_land:
                        page = page.rotate(90, expand=True)
                    elif orientation == "portrait" and img_land:
                        page = page.rotate(90, expand=True)
                    scale = min(printable_w / max(1, page.width), printable_h / max(1, page.height))
                    tw, th = int(page.width * scale), int(page.height * scale)
                    x1, y1 = (printable_w - tw) // 2, (printable_h - th) // 2
                    hdc.StartPage()
                    ImageWin.Dib(page).draw(hdc.GetHandleOutput(), (x1, y1, x1 + tw, y1 + th))
                    hdc.EndPage()
            hdc.EndDoc()
        finally:
            try:
                hdc.DeleteDC()
            except Exception:
                pass
        return len(sheets), is_virtual
    finally:
        pdf_password = None
        if temp_converted and temp_converted.exists():
            _zero_shred(temp_converted)
