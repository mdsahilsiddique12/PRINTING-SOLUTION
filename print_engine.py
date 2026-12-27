"""
LANPulse Native Silent Print Engine
- Zero external downloads required: renders PDF/images/text via PyMuPDF + Pillow
  directly to any Windows printer DC (win32print / win32ui).
- Automatically leverages SumatraPDF if present for ultra-fast native PDF spooling.
- Supports copies, B&W vs Color, page ranges, orientation, fit-to-page,
  live printer status, queue inspection/cancellation, and ephemeral auto-delete.
"""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageWin

from security import secure_delete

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


# Win32 Printer status bitmasks
PRINTER_STATUS_MAP = [
    (0x00000001, "Paused"),
    (0x00000002, "Error"),
    (0x00000004, "Pending Deletion"),
    (0x00000008, "Paper Jam"),
    (0x00000010, "Paper Out"),
    (0x00000020, "Manual Feed"),
    (0x00000040, "Paper Problem"),
    (0x00000080, "Offline"),
    (0x00000100, "IO Active"),
    (0x00000200, "Busy"),
    (0x00000400, "Printing"),
    (0x00000800, "Output Bin Full"),
    (0x00001000, "Not Available"),
    (0x00002000, "Waiting"),
    (0x00004000, "Processing"),
    (0x00008000, "Initializing"),
    (0x00010000, "Warming Up"),
    (0x00020000, "Toner Low"),
    (0x00040000, "No Toner"),
    (0x00080000, "Page Punt"),
    (0x00100000, "User Intervention"),
    (0x00200000, "Out of Memory"),
    (0x00400000, "Door Open"),
    (0x00800000, "Server Unknown"),
    (0x01000000, "Power Save"),
]

VIRTUAL_PORT_HINTS = ("portprompt:", "nul:", "shrfax:", "microsoft.office.onenote", "rustdesk")


def find_sumatra_pdf() -> str | None:
    """Locate SumatraPDF if installed locally (optional fast path)."""
    base_dir = Path(__file__).resolve().parent
    candidates = [
        base_dir / "tools" / "SumatraPDF.exe",
        Path(r"C:\Program Files\SumatraPDF\SumatraPDF.exe"),
        Path(r"C:\Program Files (x86)\SumatraPDF\SumatraPDF.exe"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "SumatraPDF" / "SumatraPDF.exe",
    ]
    for path in candidates:
        if path.exists() and path.is_file():
            return str(path)
    found = shutil.which("SumatraPDF") or shutil.which("sumatrapdf")
    return found


def parse_page_range(spec: str, total_pages: int) -> list[int]:
    """Parse '1-3, 5, 7-' into 0-based sorted unique page indices."""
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
    return sorted(indices)


def list_printers() -> list[dict[str, Any]]:
    """List installed Windows printers with live status, job count, and type."""
    if not HAS_WIN32:
        return []

    default_name = ""
    try:
        default_name = win32print.GetDefaultPrinter()
    except Exception:
        pass

    results: list[dict[str, Any]] = []
    try:
        flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
        raw = win32print.EnumPrinters(flags, None, 2)
    except Exception:
        return results

    for info in raw:
        name = info.get("pPrinterName", "")
        port = str(info.get("pPortName", ""))
        driver = str(info.get("pDriverName", ""))
        status_code = int(info.get("Status", 0))
        jobs = int(info.get("cJobs", 0))
        attrs = int(info.get("Attributes", 0))

        statuses = [label for mask, label in PRINTER_STATUS_MAP if status_code & mask]
        if attrs & 0x00000400:  # PRINTER_ATTRIBUTE_WORK_OFFLINE
            if "Offline" not in statuses:
                statuses.append("Offline")

        port_low = port.lower()
        name_low = name.lower()
        is_virtual = any(h in port_low for h in VIRTUAL_PORT_HINTS) or any(
            h in name_low for h in ("print to pdf", "xps document", "onenote", "fax", "rustdesk")
        )
        is_error = any(
            s in statuses
            for s in ("Error", "Paper Jam", "Paper Out", "No Toner", "Offline", "Door Open", "Not Available")
        )
        is_warning = any(
            s in statuses for s in ("Toner Low", "Paper Problem", "Paused", "Output Bin Full", "User Intervention")
        )

        results.append(
            {
                "name": name,
                "port": port,
                "driver": driver,
                "is_default": name == default_name,
                "is_virtual": is_virtual,
                "jobs": jobs,
                "statuses": statuses or ["Ready"],
                "health": "error" if is_error else ("warning" if is_warning else "ready"),
            }
        )

    # Sort: physical ready printers first, then default, then virtual
    results.sort(key=lambda p: (p["is_virtual"], not p["is_default"], p["name"].lower()))
    return results


def get_spooler_jobs(printer_name: str | None = None) -> list[dict[str, Any]]:
    """Fetch active jobs from Windows Print Spooler."""
    if not HAS_WIN32:
        return []
    targets = [printer_name] if printer_name else [p["name"] for p in list_printers()]
    jobs: list[dict[str, Any]] = []
    for name in targets:
        handle = None
        try:
            handle = win32print.OpenPrinter(name)
            raw_jobs = win32print.EnumJobs(handle, 0, 50, 2)
            for j in raw_jobs:
                jobs.append(
                    {
                        "job_id": j.get("JobId"),
                        "printer": name,
                        "document": j.get("pDocument", "Document"),
                        "status": j.get("pStatus") or _decode_job_status(int(j.get("Status", 0))),
                        "pages": int(j.get("TotalPages", 0)),
                        "pages_printed": int(j.get("PagesPrinted", 0)),
                        "size_bytes": int(j.get("Size", 0)),
                    }
                )
        except Exception:
            continue
        finally:
            if handle:
                try:
                    win32print.ClosePrinter(handle)
                except Exception:
                    pass
    return jobs


def cancel_spooler_job(printer_name: str, job_id: int) -> tuple[bool, str]:
    if not HAS_WIN32:
        return False, "Win32 print API unavailable."
    handle = None
    try:
        handle = win32print.OpenPrinter(printer_name)
        win32print.SetJob(handle, int(job_id), 0, None, win32print.JOB_CONTROL_CANCEL)
        return True, f"Cancelled job #{job_id} on {printer_name}."
    except Exception as e:
        return False, f"Could not cancel job #{job_id}: {e}"
    finally:
        if handle:
            try:
                win32print.ClosePrinter(handle)
            except Exception:
                pass


def _decode_job_status(code: int) -> str:
    if code & 0x0002:
        return "Error"
    if code & 0x0004:
        return "Deleting"
    if code & 0x0008:
        return "Spooling"
    if code & 0x0010:
        return "Printing"
    if code & 0x0020:
        return "Offline"
    if code & 0x0040:
        return "Paper Out"
    if code & 0x0080:
        return "Printed"
    if code & 0x0001:
        return "Paused"
    return "Queued"


IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".jfif", ".bmp", ".webp", ".gif", ".tif", ".tiff"}
TEXT_EXTENSIONS = {".txt", ".md", ".csv"}


def get_document_info(file_path: Path, pdf_password: str | None = None) -> dict[str, Any]:
    """Return page count, dimensions, and whether a PDF requires a user password."""
    ext = file_path.suffix.lower()
    if ext == ".pdf" and fitz is not None:
        with fitz.open(str(file_path)) as doc:
            if doc.needs_pass:
                if not pdf_password:
                    return {"pages": 0, "type": "pdf", "password_required": True}
                if not doc.authenticate(pdf_password):
                    raise ValueError("Incorrect PDF password.")
            return {"pages": max(1, len(doc)), "type": "pdf", "password_required": False}
    if ext in IMAGE_EXTENSIONS:
        with Image.open(file_path) as img:
            return {"pages": 1, "type": "image", "width": img.width, "height": img.height, "password_required": False}
    if ext in TEXT_EXTENSIONS:
        text = file_path.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        pages = max(1, (len(lines) + 54) // 55)
        return {"pages": pages, "type": "text", "password_required": False}
    return {"pages": 1, "type": ext.lstrip("."), "password_required": False}


def _fallback_preview_png(file_path: Path, ext: str, subtitle: str = "Ready to print") -> bytes:
    img = Image.new("RGB", (400, 520), "#0f172a")
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([24, 24, 376, 496], radius=24, fill="#1e293b", outline="#38bdf8", width=4)
    label = (ext.upper().lstrip(".") or "DOC")[:6]
    draw.text((200, 215), label, fill="#38bdf8", anchor="mm")
    draw.text((200, 265), file_path.name[:28], fill="#e2e8f0", anchor="mm")
    draw.text((200, 305), subtitle[:34], fill="#94a3b8", anchor="mm")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def render_preview_png(
    file_path: Path,
    page_index: int = 0,
    max_width: int = 480,
    pdf_password: str | None = None,
) -> bytes:
    """Render a crisp PNG thumbnail of a PDF page (in-memory unlock if encrypted), image, or text."""
    ext = file_path.suffix.lower()
    try:
        if ext == ".pdf" and fitz is not None:
            with fitz.open(str(file_path)) as doc:
                if doc.needs_pass:
                    if not pdf_password or not doc.authenticate(pdf_password):
                        return _fallback_preview_png(file_path, ext, "Password Protected PDF")
                if len(doc) == 0:
                    return _fallback_preview_png(file_path, ext, "Empty PDF")
                idx = max(0, min(len(doc) - 1, page_index))
                page = doc[idx]
                scale = max(0.3, min(2.0, max_width / max(1.0, page.rect.width)))
                pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
                return pix.tobytes("png")

        if ext in IMAGE_EXTENSIONS:
            with Image.open(file_path) as img:
                img = ImageOps.exif_transpose(img).convert("RGB")
                if img.width > max_width:
                    ratio = max_width / img.width
                    img = img.resize((max_width, max(1, int(img.height * ratio))), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                return buf.getvalue()

        if ext in TEXT_EXTENSIONS:
            text = file_path.read_text(encoding="utf-8", errors="replace")[:2500]
            img = _render_text_page(text, width=850, height=1100)
            img.thumbnail((max_width, int(max_width * 1.4)), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            return buf.getvalue()
    except Exception:
        return _fallback_preview_png(file_path, ext, "Preview fallback — still printable")

    return _fallback_preview_png(file_path, ext, "Ready to print")


def _render_text_page(text: str, width: int = 1654, height: int = 2339) -> Image.Image:
    """Render plain text onto an A4 white page."""
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    margin = int(width * 0.06)
    font_size = max(14, int(width * 0.017))
    try:
        font = ImageFont.truetype("consola.ttf", font_size)
    except OSError:
        try:
            font = ImageFont.truetype("arial.ttf", font_size)
        except OSError:
            font = ImageFont.load_default()

    y = margin
    line_h = int(font_size * 1.45)
    max_chars = max(40, int((width - 2 * margin) / (font_size * 0.56)))
    for raw_line in text.splitlines():
        chunks = [raw_line[i:i + max_chars] for i in range(0, len(raw_line), max_chars)] or [""]
        for chunk in chunks:
            if y + line_h > height - margin:
                return img
            draw.text((margin, y), chunk, fill="#111111", font=font)
            y += line_h
    return img


def _render_text_to_images(file_path: Path, width: int = 1654, height: int = 2339) -> list[Image.Image]:
    text = file_path.read_text(encoding="utf-8", errors="replace")
    margin = int(width * 0.06)
    font_size = max(14, int(width * 0.017))
    line_h = int(font_size * 1.45)
    lines_per_page = max(10, (height - 2 * margin) // line_h)
    max_chars = max(40, int((width - 2 * margin) / (font_size * 0.56)))

    wrapped: list[str] = []
    for raw_line in text.splitlines():
        wrapped.extend([raw_line[i:i + max_chars] for i in range(0, len(raw_line), max_chars)] or [""])
    if not wrapped:
        wrapped = [""]

    pages: list[Image.Image] = []
    for i in range(0, len(wrapped), lines_per_page):
        chunk = "\n".join(wrapped[i:i + lines_per_page])
        pages.append(_render_text_page(chunk, width=width, height=height))
    return pages


def _convert_docx_to_pdf(docx_path: Path, out_dir: Path) -> Path:
    """Try converting DOCX to PDF via LibreOffice or Microsoft Word (docx2pdf)."""
    pdf_path = out_dir / f"{docx_path.stem}_{uuid.uuid4().hex[:6]}.pdf"

    soffice = (
        shutil.which("soffice")
        or (r"C:\Program Files\LibreOffice\program\soffice.exe" if Path(r"C:\Program Files\LibreOffice\program\soffice.exe").exists() else None)
    )
    if soffice:
        subprocess.run(
            [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(docx_path)],
            check=True,
            timeout=90,
            capture_output=True,
        )
        produced = out_dir / f"{docx_path.stem}.pdf"
        if produced.exists():
            return produced

    try:
        from docx2pdf import convert  # type: ignore

        convert(str(docx_path), str(pdf_path))
        if pdf_path.exists():
            return pdf_path
    except Exception:
        pass

    # Fallback: extract text cleanly via python-docx and render printable pages
    try:
        from docx import Document  # type: ignore

        doc = Document(str(docx_path))
        paragraphs = [p.text for p in doc.paragraphs]
        txt_path = out_dir / f"{docx_path.stem}_{uuid.uuid4().hex[:6]}.txt"
        txt_path.write_text("\n".join(paragraphs), encoding="utf-8")
        return txt_path
    except Exception as e:
        raise RuntimeError(f"DOCX conversion requires Word or LibreOffice ({e}). Export as PDF for best results.")


@dataclass
class PrintJobRecord:
    id: str
    filename: str
    printer: str
    copies: int
    color_mode: str
    page_range: str
    orientation: str
    fit_to_page: bool
    auto_delete: bool
    pages: int = 0
    status: str = "queued"  # queued | printing | completed | failed
    message: str = ""
    method: str = "native-gdi"
    wiped: bool = False
    created_at: float = field(default_factory=time.time)
    completed_at: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "filename": self.filename,
            "printer": self.printer,
            "copies": self.copies,
            "color_mode": self.color_mode,
            "page_range": self.page_range,
            "orientation": self.orientation,
            "fit_to_page": self.fit_to_page,
            "auto_delete": self.auto_delete,
            "pages": self.pages,
            "status": self.status,
            "message": self.message,
            "method": self.method,
            "wiped": self.wiped,
            "created_at": self.created_at,
            "completed_at": self.completed_at,
        }


class PrintEngine:
    """Thread-safe background print queue & history manager."""

    def __init__(self, temp_dir: Path, on_update: Callable[[dict[str, Any]], None] | None = None) -> None:
        self.temp_dir = temp_dir
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self.on_update = on_update
        self._lock = threading.RLock()
        self.history: list[PrintJobRecord] = []
        self.sumatra_path = find_sumatra_pdf()

    def _emit(self, record: PrintJobRecord) -> None:
        if self.on_update:
            try:
                self.on_update(record.to_dict())
            except Exception:
                pass

    def get_history(self) -> list[dict[str, Any]]:
        with self._lock:
            return [r.to_dict() for r in reversed(self.history[-40:])]

    def clear_history(self) -> None:
        with self._lock:
            self.history.clear()

    def engine_info(self) -> dict[str, Any]:
        return {
            "has_win32": HAS_WIN32,
            "has_pymupdf": fitz is not None,
            "has_sumatra": bool(self.sumatra_path),
            "engine": "SumatraPDF + Native Win32 GDI" if self.sumatra_path else "Native Win32 GDI + PyMuPDF",
        }

    def submit_job(
        self,
        file_path: Path,
        display_name: str,
        printer_name: str,
        copies: int = 1,
        color_mode: str = "color",
        page_range: str = "",
        orientation: str = "auto",
        fit_to_page: bool = True,
        auto_delete: bool = True,
        is_temp_file: bool = True,
        pdf_password: str | None = None,
    ) -> PrintJobRecord:
        copies = max(1, min(50, int(copies)))
        color_mode = "bw" if color_mode == "bw" else "color"
        orientation = orientation if orientation in {"auto", "portrait", "landscape"} else "auto"

        if not printer_name:
            printers = list_printers()
            if not printers:
                raise RuntimeError("No printers installed on this Windows PC.")
            printer_name = printers[0]["name"]

        record = PrintJobRecord(
            id=uuid.uuid4().hex[:10],
            filename=display_name,
            printer=printer_name,
            copies=copies,
            color_mode=color_mode,
            page_range=page_range.strip() or "all",
            orientation=orientation,
            fit_to_page=fit_to_page,
            auto_delete=auto_delete,
        )
        with self._lock:
            self.history.append(record)
            if len(self.history) > 100:
                self.history = self.history[-100:]
        self._emit(record)

        thread = threading.Thread(
            target=self._run_job,
            args=(record, file_path, is_temp_file, pdf_password),
            daemon=True,
        )
        thread.start()
        return record

    def _run_job(
        self,
        record: PrintJobRecord,
        source_path: Path,
        is_temp_file: bool,
        pdf_password: str | None = None,
    ) -> None:
        converted_temp: Path | None = None
        try:
            record.status = "printing"
            record.message = "Preparing document..."
            self._emit(record)

            work_path = source_path
            ext = work_path.suffix.lower()

            if ext == ".docx":
                record.message = "Converting DOCX for silent print..."
                self._emit(record)
                converted_temp = _convert_docx_to_pdf(work_path, self.temp_dir)
                work_path = converted_temp
                ext = work_path.suffix.lower()

            # Check if target is a virtual prompt printer so user isn't surprised
            printer_meta = next((p for p in list_printers() if p["name"] == record.printer), None)
            is_virtual = bool(printer_meta and printer_meta["is_virtual"])

            # Never pass encrypted PDFs to external SumatraPDF CLI (keeps password out of process args!)
            if ext == ".pdf" and self.sumatra_path and not is_virtual and not pdf_password:
                record.method = "sumatrapdf"
                self._print_with_sumatra(work_path, record)
            else:
                record.method = "native-gdi"
                self._print_native_gdi(work_path, ext, record, pdf_password=pdf_password)

            record.status = "completed"
            if is_virtual:
                record.message = "Sent to virtual printer (check laptop screen for Save dialog)."
            else:
                record.message = f"Sent {record.pages} page(s) × {record.copies} to {record.printer}."
        except Exception as e:
            record.status = "failed"
            record.message = str(e)
        finally:
            # Drop password reference from memory immediately after spooling!
            pdf_password = None
            if converted_temp and converted_temp.exists():
                secure_delete(converted_temp)
            if is_temp_file and record.auto_delete and source_path.exists():
                record.wiped = secure_delete(source_path)
            record.completed_at = time.time()
            self._emit(record)

    def _print_with_sumatra(self, pdf_path: Path, record: PrintJobRecord) -> None:
        if fitz is not None:
            with fitz.open(str(pdf_path)) as doc:
                indices = parse_page_range(record.page_range, len(doc))
                record.pages = len(indices)

        settings = [f"{record.copies}x"]
        if record.color_mode == "bw":
            settings.append("monochrome")
        else:
            settings.append("color")
        if record.orientation in {"portrait", "landscape"}:
            settings.append(record.orientation)
        settings.append("fit" if record.fit_to_page else "noscale")
        if record.page_range and record.page_range != "all":
            settings.append(record.page_range.replace(" ", ""))

        cmd = [
            self.sumatra_path,
            "-silent",
            "-print-to",
            record.printer,
            "-print-settings",
            ",".join(settings),
            str(pdf_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if res.returncode != 0:
            raise RuntimeError(res.stderr.strip() or f"SumatraPDF exited with code {res.returncode}")

    def _print_native_gdi(
        self,
        file_path: Path,
        ext: str,
        record: PrintJobRecord,
        pdf_password: str | None = None,
    ) -> None:
        if not HAS_WIN32:
            raise RuntimeError("pywin32 is required for native Windows printing.")

        images: list[Image.Image] = []
        if ext == ".pdf":
            if fitz is None:
                raise RuntimeError("PyMuPDF is required for PDF rendering.")
            with fitz.open(str(file_path)) as doc:
                if doc.needs_pass:
                    if not pdf_password or not doc.authenticate(pdf_password):
                        raise RuntimeError("PDF is password-protected. Please unlock it first.")
                if len(doc) == 0:
                    raise RuntimeError("PDF document is empty.")
                indices = parse_page_range(record.page_range, len(doc))
                if not indices:
                    raise RuntimeError(f"Page range '{record.page_range}' matched 0 pages (document has {len(doc)}).")
                record.pages = len(indices)
                # Render at crisp 200 DPI (balance of razor-sharp output & blazing speed)
                zoom = 200.0 / 72.0
                mat = fitz.Matrix(zoom, zoom)
                for idx in indices:
                    pix = doc[idx].get_pixmap(matrix=mat, alpha=False)
                    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                    images.append(img)
        elif ext in IMAGE_EXTENSIONS:
            with Image.open(file_path) as raw:
                images.append(ImageOps.exif_transpose(raw).convert("RGB"))
            record.pages = 1
        elif ext in TEXT_EXTENSIONS:
            images = _render_text_to_images(file_path)
            indices = parse_page_range(record.page_range, len(images))
            if indices:
                images = [images[i] for i in indices]
            record.pages = len(images)
        else:
            raise RuntimeError(f"Unsupported format for native printing: {ext}")

        if not images:
            raise RuntimeError("Nothing to print.")

        record.message = f"Spooling {len(images)} page(s) × {record.copies}..."
        self._emit(record)

        # Apply grayscale conversion cleanly if B&W requested
        processed: list[Image.Image] = []
        for img in images:
            if record.color_mode == "bw":
                img = img.convert("L").convert("RGB")
            processed.append(img)

        hdc = win32ui.CreateDC()
        try:
            hdc.CreatePrinterDC(record.printer)
            printable_w = hdc.GetDeviceCaps(win32con.HORZRES)
            printable_h = hdc.GetDeviceCaps(win32con.VERTRES)
            printer_landscape = printable_w > printable_h

            hdc.StartDoc(f"LANPulse - {record.filename}")
            for _copy in range(record.copies):
                for raw_page in processed:
                    page = raw_page
                    img_landscape = page.width > page.height

                    # Smart rotation so image always fills page cleanly
                    if record.orientation == "auto":
                        if img_landscape != printer_landscape:
                            page = page.rotate(90, expand=True)
                    elif record.orientation == "landscape" and not img_landscape:
                        page = page.rotate(90, expand=True)
                    elif record.orientation == "portrait" and img_landscape:
                        page = page.rotate(90, expand=True)

                    if record.fit_to_page:
                        scale = min(printable_w / max(1, page.width), printable_h / max(1, page.height))
                        target_w = int(page.width * scale)
                        target_h = int(page.height * scale)
                    else:
                        dpi_x = max(72, hdc.GetDeviceCaps(win32con.LOGPIXELSX))
                        dpi_y = max(72, hdc.GetDeviceCaps(win32con.LOGPIXELSY))
                        target_w = min(printable_w, int(page.width * dpi_x / 200.0))
                        target_h = min(printable_h, int(page.height * dpi_y / 200.0))

                    x1 = (printable_w - target_w) // 2
                    y1 = (printable_h - target_h) // 2
                    x2 = x1 + target_w
                    y2 = y1 + target_h

                    hdc.StartPage()
                    dib = ImageWin.Dib(page)
                    dib.draw(hdc.GetHandleOutput(), (x1, y1, x2, y2))
                    hdc.EndPage()
            hdc.EndDoc()
        finally:
            try:
                hdc.DeleteDC()
            except Exception:
                pass
