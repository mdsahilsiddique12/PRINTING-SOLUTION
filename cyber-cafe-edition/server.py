"""
TrayBeam Cyber Cafe & Print Shop Edition — Server
Strict isolation between Customer Counter QR Kiosk (/kiosk), Staff, and Owner Admin (/).
Default HTTPS :8444 (keeps port 8443 free if personal TrayBeam is also installed).
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import datetime
import html
import io
import json
import os
import re
import secrets
import shutil
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import file_tools
import licensing
import peer_discovery
import print_engine
import remote_control
from database import CafeDatabase, calculate_price
from paths import get_app_dir, get_install_mode, get_store_product_id, is_msix
from security import (
    BASE_DIR,
    RESOURCE_DIR,
    RoleAuthManager,
    ensure_self_signed_cert,
    get_local_ips,
    sanitize_filename,
    scan_file_for_malware,
    malware_scanner_status,
    secure_delete,
    validate_upload,
)

DATA_DIR = BASE_DIR / "data"
UPLOADS_DIR = DATA_DIR / "uploads"
EXCHANGE_DIR = DATA_DIR / "exchange"
DROPZONE_DIR = DATA_DIR / "dropzone"
TEMP_DIR = DATA_DIR / "temp"
STATIC_DIR = BASE_DIR / "static"

for _d in (UPLOADS_DIR, EXCHANGE_DIR, DROPZONE_DIR, TEMP_DIR, STATIC_DIR):
    _d.mkdir(parents=True, exist_ok=True)

ADMIN_COOKIE = "traybeam_cafe_session"
CUSTOMER_COOKIE = "traybeam_cafe_customer"
APP_VERSION = "3.2.1"

# When running from a standalone PyInstaller .exe, sync writable BASE_DIR/static
# from bundled RESOURCE_DIR/static whenever the EXE bundle version changes
# so upgrading TrayBeamCafe-Setup.exe always refreshes the UI immediately,
# while keeping in-place Web UI updates working between EXE releases!
if getattr(sys, "frozen", False):
    _bundled_static = RESOURCE_DIR / "static"
    if _bundled_static.is_dir():
        import shutil as _shutil
        _ver_marker = STATIC_DIR / ".bundle_version"
        _cur_marker = ""
        try:
            _cur_marker = _ver_marker.read_text(encoding="utf-8").strip() if _ver_marker.is_file() else ""
        except Exception:
            _cur_marker = ""
        _refresh_all = _cur_marker != APP_VERSION
        for _src in _bundled_static.iterdir():
            if _src.is_file():
                _dst = STATIC_DIR / _src.name
                if _refresh_all or not _dst.exists():
                    try:
                        _shutil.copy2(_src, _dst)
                    except Exception:
                        pass
        try:
            _ver_marker.write_text(APP_VERSION, encoding="utf-8")
        except Exception:
            pass

db = CafeDatabase(DATA_DIR / "cafe.db")
auth = RoleAuthManager()
lic = licensing.LicenseManager(BASE_DIR, db.get_org_id)


def _require_active_license() -> dict[str, Any]:
    st = lic.get_status()
    if st.get("soft_locked"):
        raise HTTPException(
            status_code=402,
            detail=st.get("message") or "Trial or license expired. Activate a 1-year key to resume.",
        )
    return st


def _resolve_configured_dir(setting_key: str, default_dir: Path) -> Path:
    """Return user-configured folder path if valid/creatable, else default café folder."""
    raw = str(db.get_settings().get(setting_key) or "").strip()
    if raw:
        try:
            p = Path(raw).expanduser()
            p.mkdir(parents=True, exist_ok=True)
            if p.is_dir():
                return p
        except Exception:
            pass
    default_dir.mkdir(parents=True, exist_ok=True)
    return default_dir


def _uploads_dir() -> Path:
    return _resolve_configured_dir("uploads_dir", UPLOADS_DIR)


def _exchange_dir() -> Path:
    return _resolve_configured_dir("exchange_dir", EXCHANGE_DIR)


def _dropzone_dir() -> Path:
    return _resolve_configured_dir("dropzone_dir", DROPZONE_DIR)
DEFAULT_UPDATE_FEED_URL = (
    "https://raw.githubusercontent.com/mdsahilsiddique12/"
    "PRINTING-SOLUTION/main/cyber-cafe-edition/update.json"
)
ALLOWED_WEB_UPDATE_FILES = {
    "dashboard.html",
    "dashboard.css",
    "dashboard.js",
    "kiosk.html",
    "kiosk.css",
    "kiosk.js",
}
_update_cache: dict[str, Any] = {"ts": 0.0, "feed_url": "", "manifest": None, "error": ""}

_main_loop: asyncio.AbstractEventLoop | None = None
_active_https = True
_active_port = 8444
_active_kiosk_port = 8445
_active_tunnel_url = ""
_tunnel_mgr_ref: Any = None
_tunnel_status_text = ""
_show_launcher_cb: Any = None


def set_show_launcher_callback(cb: Any) -> None:
    global _show_launcher_cb
    _show_launcher_cb = cb


def set_tunnel_manager(mgr: Any) -> None:
    global _tunnel_mgr_ref
    _tunnel_mgr_ref = mgr


def derive_cafe_pin(org_id: str) -> str:
    """Deterministic 6-digit Café PIN (100000-999999) derived from unique Org ID."""
    import hashlib as _hashlib
    digest = _hashlib.sha256(str(org_id or "traybeam").encode("utf-8")).hexdigest()
    return str((int(digest[:8], 16) % 900000) + 100000)


def _cafe_pin() -> str:
    return derive_cafe_pin(db.get_org_id())


def _pin_registry_secret() -> str:
    import hashlib as _hashlib
    raw = f"{auth.get_kiosk_secret()}:{db.get_org_id()}:traybeam-pin-v1"
    return _hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _pwa_app_url() -> str:
    """Permanent traybeam.in/app link pre-filled with 6-digit PIN + fallback live HTTPS URL."""
    import urllib.parse
    s = db.get_settings()
    pin = _cafe_pin()
    params = {"pin": pin}
    perm_base = str(s.get("permanent_base_url") or "").strip().rstrip("/")
    live_base = perm_base if perm_base.startswith("https://") else (
        _active_tunnel_url.strip().rstrip("/") if _active_tunnel_url.startswith("https://") else ""
    )
    if live_base:
        params["url"] = live_base
    shop = str(s.get("shop_name") or "").strip()
    if shop:
        params["name"] = shop
    return f"https://traybeam.in/app/?{urllib.parse.urlencode(params)}"


_last_pin_reg: dict[str, Any] = {"url": "", "ts": 0.0}


def _register_cafe_pin_async(tunnel_url: str) -> None:
    """Silently register 6-digit PIN -> live HTTPS tunnel URL with traybeam.in Cloudflare Worker."""
    clean_url = str(tunnel_url or "").strip().rstrip("/")
    if not clean_url.startswith("https://") or "custom-tunnel" in clean_url:
        return
    now = time.time()
    if _last_pin_reg["url"] == clean_url and (now - _last_pin_reg["ts"]) < 60:
        return
    _last_pin_reg["url"] = clean_url
    _last_pin_reg["ts"] = now

    def _worker() -> None:
        try:
            s = db.get_settings()
            payload = json.dumps({
                "pin": _cafe_pin(),
                "org_id": db.get_org_id(),
                "secret": _pin_registry_secret(),
                "cafe_name": str(s.get("shop_name") or "TrayBeam Café").strip()[:64],
                "city": str(s.get("shop_address") or "").strip()[:48],
                "tunnel_url": clean_url,
            }).encode("utf-8")
            req = urllib.request.Request(
                "https://traybeam-pin-registry.mdsahilsiddique12.workers.dev/api/register-pin",
                data=payload,
                method="POST",
                headers={"Content-Type": "application/json", "User-Agent": f"TrayBeam-Cafe/{APP_VERSION}"},
            )
            with urllib.request.urlopen(req, timeout=6, context=_make_ssl_ctx()):
                pass
        except Exception:
            # Non-fatal: Worker may not be deployed yet or PC may be offline.
            pass

    threading.Thread(target=_worker, daemon=True).start()


def set_tunnel_status(url: str = "", status_text: str = "") -> None:
    global _active_tunnel_url, _tunnel_status_text
    if url is not None:
        _active_tunnel_url = str(url).strip()
        if _active_tunnel_url.startswith("https://"):
            _register_cafe_pin_async(_active_tunnel_url)
    if status_text is not None:
        _tunnel_status_text = str(status_text).strip()
_gui_callbacks: dict[str, Any] = {}
_owner_clip_history: list[dict[str, Any]] = []
_owner_clip_lock = threading.Lock()

# Encrypted PDF In-Memory Unlock stores (NEVER written to SQLite or logged!)
_pdf_mem_lock = threading.Lock()
PENDING_ENCRYPTED_UPLOADS: dict[str, dict[str, Any]] = {}
JOB_PDF_PASSWORDS: dict[str, str] = {}
EXCHANGE_PDF_PASSWORDS: dict[str, str] = {}
DROPZONE_PDF_PASSWORDS: dict[str, str] = {}


def _get_pdf_pw(source_type: str, item_id: str, override: str = "") -> str | None:
    st = (source_type or "").lower().strip()
    with _pdf_mem_lock:
        if st == "job":
            pw = JOB_PDF_PASSWORDS.get(item_id)
        elif st == "exchange":
            pw = EXCHANGE_PDF_PASSWORDS.get(item_id)
        elif st == "dropzone":
            pw = DROPZONE_PDF_PASSWORDS.get(item_id)
        else:
            pw = None
    return (override or "").strip() or pw or None


def _set_pdf_pw(source_type: str, item_id: str, pw: str) -> None:
    st = (source_type or "").lower().strip()
    val = (pw or "").strip()
    if not val:
        return
    with _pdf_mem_lock:
        if st == "job":
            JOB_PDF_PASSWORDS[item_id] = val
        elif st == "exchange":
            EXCHANGE_PDF_PASSWORDS[item_id] = val
        elif st == "dropzone":
            DROPZONE_PDF_PASSWORDS[item_id] = val
LOCKED_JOB_IDS: set[str] = set()
PENDING_ENCRYPTED_TTL_SEC = 600.0  # 10 minutes

# Ephemeral single-job RAM cache for One-Click "Repeat Last Job" (e.g. paper jam recovery)
LAST_PRINTED_LOCK = threading.Lock()
LAST_PRINTED_CACHE: dict[str, Any] = {}  # {filename, ext, raw_bytes, printer_name, copies, color_mode, page_range, orientation, duplex, nup, ticket_no, ts}


def _prune_pending_encrypted() -> None:
    cutoff = time.time() - PENDING_ENCRYPTED_TTL_SEC
    with _pdf_mem_lock:
        stale = [k for k, v in PENDING_ENCRYPTED_UPLOADS.items() if v.get("created_at", 0) < cutoff]
        for k in stale:
            PENDING_ENCRYPTED_UPLOADS.pop(k, None)


def _clear_job_pdf_password(job_id: str) -> None:
    with _pdf_mem_lock:
        JOB_PDF_PASSWORDS.pop(job_id, None)
        LOCKED_JOB_IDS.discard(job_id)


def _is_job_pdf_locked(job: dict[str, Any]) -> bool:
    if job.get("wiped") or job.get("ext", "").lower() != ".pdf":
        return False
    jid = job["id"]
    with _pdf_mem_lock:
        if jid in JOB_PDF_PASSWORDS:
            return False
        if jid in LOCKED_JOB_IDS:
            return True
    return False


def _record_owner_clip(text: str, source: str) -> dict[str, Any] | None:
    cleaned = str(text or "")
    if not cleaned:
        return None
    entry = {"id": uuid.uuid4().hex[:8], "text": cleaned[:20000], "preview": cleaned[:160], "source": source, "ts": time.time()}
    with _owner_clip_lock:
        if _owner_clip_history and _owner_clip_history[0]["text"] == entry["text"]:
            return None
        _owner_clip_history.insert(0, entry)
        del _owner_clip_history[25:]
    return entry


def _staff_url() -> str:
    ip = get_local_ips()[0]
    scheme = "https" if _active_https else "http"
    return f"{scheme}://{ip}:{_active_port}/staff"


def _on_peer_clipboard(payload: dict[str, Any]) -> None:
    text = str(payload.get("text", ""))
    if text:
        remote_control.write_clipboard(text)
        _record_owner_clip(text, f"peer:{payload.get('sender_name', payload.get('sender_ip', ''))}")
        db.log_audit("system", "peer_clipboard_received", f"Received clipboard from {payload.get('sender_name', payload.get('sender_ip'))}")


discovery = peer_discovery.PeerDiscovery(
    get_announce_info=lambda: {
        "active": True,
        "device_name": db.get_settings().get("shop_name", "TrayBeam Cafe"),
        "port": _active_port,
        "https": _active_https,
        "url": _staff_url(),
    },
    on_clipboard_receive=_on_peer_clipboard,
)


def _notify_gui(event: str, payload: Any = None) -> None:
    cb = _gui_callbacks.get(event)
    if cb:
        try:
            cb(payload)
        except Exception:
            pass


class Hub:
    def __init__(self) -> None:
        self.counter_clients: set[WebSocket] = set()
        self.customer_clients: dict[str, set[WebSocket]] = {}
        self._lock = asyncio.Lock()

    async def broadcast_counter(self, event: str, data: Any) -> None:
        async with self._lock:
            targets = list(self.counter_clients)
        msg = {"event": event, "data": data, "ts": time.time()}
        dead = []
        for ws in targets:
            try:
                await ws.send_json(msg)
            except Exception:
                dead.append(ws)
        if dead:
            async with self._lock:
                for ws in dead:
                    self.counter_clients.discard(ws)

    async def send_customer(self, customer_token: str, event: str, data: Any) -> None:
        async with self._lock:
            targets = list(self.customer_clients.get(customer_token, set()))
        msg = {"event": event, "data": data, "ts": time.time()}
        dead = []
        for ws in targets:
            try:
                await ws.send_json(msg)
            except Exception:
                dead.append(ws)
        if dead:
            async with self._lock:
                bucket = self.customer_clients.get(customer_token, set())
                for ws in dead:
                    bucket.discard(ws)


hub = Hub()


class StaffScreenHub:
    """Routes live screen frames from Staff browsers or Staff PC Agents to the Owner viewer."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self.sources: dict[str, dict[str, Any]] = {}      # staff_id -> metadata + ws + latest frame
        self.watchers: dict[str, set[WebSocket]] = {}     # target_id -> owner viewer websockets

    async def register(self, staff_id: str, meta: dict[str, Any], ws: WebSocket) -> None:
        async with self._lock:
            self.sources[staff_id] = {**meta, "ws": ws, "frame": None, "updated_at": time.time()}
        await hub.broadcast_counter("staff_screens_changed", await self.list_online())

    async def unregister(self, staff_id: str, ws: WebSocket) -> None:
        async with self._lock:
            cur = self.sources.get(staff_id)
            if cur and cur.get("ws") is ws:
                self.sources.pop(staff_id, None)
        await hub.broadcast_counter("staff_screens_changed", await self.list_online())

    async def push_frame(self, staff_id: str, frame: bytes) -> None:
        async with self._lock:
            src = self.sources.get(staff_id)
            if src:
                src["frame"] = frame
                src["updated_at"] = time.time()
            targets = list(self.watchers.get(staff_id, set()))
        dead = []
        for w in targets:
            try:
                await w.send_bytes(frame)
            except Exception:
                dead.append(w)
        if dead:
            async with self._lock:
                bucket = self.watchers.get(staff_id, set())
                for w in dead:
                    bucket.discard(w)

    async def send_command_to_agent(self, staff_id: str, cmd: dict[str, Any]) -> bool:
        async with self._lock:
            src = self.sources.get(staff_id)
            if not src or src.get("mode") != "agent":
                return False
            ws = src.get("ws")
        if not ws:
            return False
        try:
            await ws.send_json(cmd)
            return True
        except Exception:
            return False

    async def add_watcher(self, target_id: str, ws: WebSocket) -> None:
        async with self._lock:
            self.watchers.setdefault(target_id, set()).add(ws)
            src = self.sources.get(target_id)
            cached = src.get("frame") if src else None
        if cached:
            try:
                await ws.send_bytes(cached)
            except Exception:
                pass

    async def remove_watcher(self, target_id: str, ws: WebSocket) -> None:
        async with self._lock:
            bucket = self.watchers.get(target_id)
            if bucket:
                bucket.discard(ws)

    async def list_online(self) -> list[dict[str, Any]]:
        async with self._lock:
            return [
                {
                    "id": sid,
                    "staff_id": sid,
                    "staff_name": s.get("staff_name", sid),
                    "device": s.get("device", "PC"),
                    "ip": s.get("ip", ""),
                    "mode": s.get("mode", "browser"),  # browser (view-only) | agent (full control)
                    "can_control": s.get("mode") == "agent",
                    "updated_at": s.get("updated_at", 0),
                }
                for sid, s in sorted(self.sources.items())
            ]


screen_hub = StaffScreenHub()


def _resolve_order_printer(color_mode: str, paper_size: str, settings: dict[str, Any]) -> str:
    """Resolve printer strictly on the server for Owner/Staff using shop defaults or smart routing."""
    if settings.get("use_default_printers", True):
        size_up = (paper_size or "A4").upper()
        if size_up == "A3" and settings.get("default_printer_other"):
            return str(settings["default_printer_other"])
        if color_mode == "color" and settings.get("default_printer_color"):
            return str(settings["default_printer_color"])
        if color_mode == "bw" and settings.get("default_printer_bw"):
            return str(settings["default_printer_bw"])
        if settings.get("default_printer_other"):
            return str(settings["default_printer_other"])
    if settings.get("smart_routing_enabled", True):
        try:
            return print_engine.pick_smart_printer(color_mode, paper_size, db.get_printer_configs())
        except Exception:
            return ""
    return ""


def _public_customer_job(job: dict[str, Any]) -> dict[str, Any]:
    """Strip internal server paths AND assigned printer names from customer-facing responses."""
    pub = db.public_job(job)
    pub.pop("printer_name", None)
    return pub


def _notify_job(job: dict[str, Any], event: str = "job_update") -> None:
    pub_counter = db.public_job(job)
    pub_customer = _public_customer_job(job)
    if _main_loop and _main_loop.is_running():
        asyncio.run_coroutine_threadsafe(hub.broadcast_counter(event, pub_counter), _main_loop)
        asyncio.run_coroutine_threadsafe(hub.send_customer(job["customer_token"], event, pub_customer), _main_loop)
    _notify_gui(event, pub_counter)


def _store_slug(s: dict[str, Any] | None = None) -> str:
    st = s if s is not None else db.get_settings()
    raw = str(st.get("store_slug") or "").strip().lower()
    if not raw:
        raw = str(st.get("shop_name") or "store").strip().lower()
    slug = re.sub(r"[^a-z0-9-]+", "-", raw).strip("-")[:40]
    return slug or "store"


def _public_kiosk_url() -> str:
    """Return the PERMANENT branded store QR URL when permanent_base_url is set, else active tunnel, else Wi-Fi URL."""
    s = db.get_settings()
    secret = auth.get_kiosk_secret()
    perm_base = str(s.get("permanent_base_url") or "").strip().rstrip("/")
    if perm_base.startswith("https://"):
        slug = _store_slug(s)
        return f"{perm_base}/{slug}?t={secret}"
    if _active_tunnel_url:
        return f"{_active_tunnel_url.rstrip('/')}/k/{secret}"
    return _kiosk_url()


def _kiosk_url() -> str:
    ip = get_local_ips()[0]
    scheme = "https" if _active_https else "http"
    return f"{scheme}://{ip}:{_active_port}/k/{auth.get_kiosk_secret()}"


def _is_request_https(request: Request) -> bool:
    xfp = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    if xfp:
        return xfp == "https"
    return request.url.scheme == "https"


def _make_qr_png(url: str) -> bytes:
    import qrcode

    qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=2)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#111113", back_color="#FFFFFF").convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _safe_delete_in_dir(path: Path, allowed_dir: Path, extra_default: Path | None = None) -> tuple[bool, bool]:
    """Delete ONLY if the resolved path sits strictly inside the café's configured (or default) folder.
    Returns (in_allowed_dir, deleted)."""
    try:
        target = path.resolve()
        allowed_bases = [allowed_dir.resolve()]
        if extra_default is not None:
            allowed_bases.append(extra_default.resolve())
    except Exception:
        return False, False
    if not any(base in target.parents for base in allowed_bases):
        return False, False
    file_tools.wipe_orig_backup(target)
    if not target.is_file():
        return True, False
    return True, secure_delete(target)


def _retention_worker(stop: threading.Event) -> None:
    """Automatically shreds expired customer files & exchange dropzone files per shop privacy retention setting."""
    while not stop.wait(45.0):
        try:
            _prune_pending_encrypted()
            settings = db.get_settings()
            hours = float(settings.get("retention_hours", 1.0))
            if hours <= 0:
                continue
            expired = db.list_unwiped_expired(hours)
            for job in expired:
                p = Path(job["stored_path"])
                allowed, deleted = _safe_delete_in_dir(p, _uploads_dir(), UPLOADS_DIR)
                if allowed and deleted:
                    _clear_job_pdf_password(job["id"])
                    updated = db.update_job(job["id"], wiped=True)
                    if updated:
                        _notify_job(updated)
                    db.log_audit("system", "auto_wipe", f"Shredded expired ticket #{job['ticket_no']} ({job['filename']})")
            for ex in db.list_expired_exchange(hours):
                allowed, deleted = _safe_delete_in_dir(Path(ex["stored_path"]), _exchange_dir(), EXCHANGE_DIR)
                if allowed and deleted:
                    db.mark_exchange_wiped(ex["id"])
                    db.log_audit("system", "auto_wipe_exchange", f"Shredded expired exchange file ({ex['filename']})")
        except Exception:
            pass


def _watched_folder_worker(stop: threading.Event) -> None:
    """Watches a designated CorelDRAW / Photoshop export folder and auto-queues (or auto-prints) finished files."""
    seen_sizes: dict[str, int] = {}
    while not stop.wait(3.0):
        try:
            s = db.get_settings()
            if not s.get("watch_enabled", False):
                seen_sizes.clear()
                continue
            raw_dir = str(s.get("watch_folder") or "").strip()
            if not raw_dir:
                continue
            wdir = Path(raw_dir).expanduser()
            if not wdir.is_dir():
                continue
            processed_dir = wdir / "processed"
            for entry in list(wdir.iterdir()):
                if not entry.is_file() or entry.name.startswith(".") or entry.name.startswith("~$"):
                    continue
                key = str(entry.resolve())
                try:
                    sz = entry.stat().st_size
                except OSError:
                    continue
                if sz <= 0:
                    continue
                # Wait one extra poll cycle until file size stops changing (finished exporting!)
                if seen_sizes.get(key) != sz:
                    seen_sizes[key] = sz
                    continue
                seen_sizes.pop(key, None)
                head = entry.read_bytes()[:4096]
                ok, clean = validate_upload(entry.name, head)
                if not ok:
                    continue
                ext = Path(clean).suffix.lower()
                dst = _uploads_dir() / f"watch_{uuid.uuid4().hex[:10]}{ext}"
                dst.write_bytes(entry.read_bytes())
                processed_dir.mkdir(parents=True, exist_ok=True)
                try:
                    target_done = processed_dir / f"{int(time.time())}_{clean}"
                    entry.replace(target_done)
                except Exception:
                    try:
                        entry.unlink(missing_ok=True)
                    except Exception:
                        pass
                pdf_locked = False
                try:
                    total_pages = print_engine.get_document_pages(dst)
                except PermissionError:
                    total_pages = 0
                    pdf_locked = True
                cm = "color" if s.get("watch_color_mode") == "color" else "bw"
                prn = _resolve_order_printer(cm, "A4", s)
                price = 0.0 if pdf_locked else calculate_price(s, total_pages, 1, cm, "A4", False, 1)
                job = db.create_job({
                    "id": uuid.uuid4().hex[:12],
                    "ticket_no": db.next_ticket_no(),
                    "customer_name": "Watched Folder",
                    "customer_token": "watched_folder",
                    "filename": clean,
                    "stored_path": str(dst),
                    "ext": ext,
                    "file_size": sz,
                    "total_pages": total_pages,
                    "billable_pages": total_pages,
                    "page_range": "all",
                    "copies": 1,
                    "color_mode": cm,
                    "paper_size": "A4",
                    "duplex": False,
                    "nup": 1,
                    "orientation": "auto",
                    "note": "Auto-queued from Watched Folder",
                    "printer_name": prn,
                    "price": price,
                    "currency": s["currency"],
                    "status": "awaiting_approval",
                    "status_message": "Auto-queued from Watched Folder (CorelDRAW/Photoshop).",
                    "source": "watched_folder",
                })
                if pdf_locked:
                    with _pdf_mem_lock:
                        LOCKED_JOB_IDS.add(job["id"])
                _notify_job(job, event="new_job")
                db.log_audit("system", "watched_folder_queued", f"Queued {clean} -> Ticket #{job['ticket_no']}")
                if s.get("watch_auto_print", False) and not pdf_locked and prn:
                    threading.Thread(
                        target=_execute_print_job_bg,
                        args=(job["id"], prn, "system", "watched_folder"),
                        daemon=True,
                    ).start()
        except Exception:
            pass


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global _main_loop
    _main_loop = asyncio.get_running_loop()
    discovery.start()
    stop = threading.Event()
    t = threading.Thread(target=_retention_worker, args=(stop,), daemon=True)
    t.start()
    wt = threading.Thread(target=_watched_folder_worker, args=(stop,), daemon=True)
    wt.start()
    yield
    stop.set()
    file_tools.shutdown_ocr_daemon()
    discovery.stop()


app = FastAPI(title="TrayBeam Cyber Cafe Edition", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "SAMEORIGIN"
    resp.headers["Referrer-Policy"] = "no-referrer"
    return resp


def _get_session(request: Request) -> dict[str, Any] | None:
    tok = request.cookies.get(ADMIN_COOKIE) or request.headers.get("X-Auth-Token")
    return auth.get_session(tok)


def require_counter(request: Request) -> dict[str, Any]:
    sess = _get_session(request)
    if not sess or sess["role"] not in {"owner", "staff"}:
        raise HTTPException(status_code=401, detail="Staff or Owner sign-in required.")
    return sess


def require_remote(request: Request) -> dict[str, Any]:
    """Allow Owner always, or Staff ONLY if Owner enabled allow_remote for that Staff ID."""
    sess = _get_session(request)
    if not sess:
        raise HTTPException(status_code=401, detail="Sign-in required.")
    if sess["role"] == "owner":
        return sess
    if sess["role"] == "staff":
        sid = sess.get("staff_id", "")
        if sid and sid != "STAFF":
            acc = db.get_staff(sid)
            if acc and acc["active"] and acc["allow_remote"]:
                return sess
    raise HTTPException(status_code=403, detail="Remote PC Control is not enabled for this staff account. Ask the Owner to enable it.")


def _actor_label(sess: dict[str, Any]) -> str:
    if sess["role"] == "owner":
        return "owner"
    sid = sess.get("staff_id") or "STAFF"
    name = sess.get("staff_name") or ""
    return f"staff:{sid} ({name})" if name else f"staff:{sid}"


def _is_host_ip(ip: str | None) -> bool:
    return (ip or "") in {"127.0.0.1", "::1", "localhost"}


# ============================================================
# Pydantic Models
# ============================================================

class LoginBody(BaseModel):
    pin: str
    mode: str = "auto"  # owner | staff | auto
    staff_id: str = ""


class StaffCreateBody(BaseModel):
    staff_id: str
    display_name: str
    pin: str
    allow_remote: bool = False


class StaffUpdateBody(BaseModel):
    allow_remote: bool | None = None
    active: bool | None = None
    display_name: str | None = None
    new_pin: str | None = None


class QuoteBody(BaseModel):
    pages: int = 1
    copies: int = 1
    color_mode: str = "bw"
    paper_size: str = "A4"
    duplex: bool = False
    nup: int = 1


class KioskUnlockBody(BaseModel):
    pending_id: str
    password: str


class KioskSendLockedBody(BaseModel):
    pending_id: str


class KioskNameBody(BaseModel):
    name: str


class StorageUpdateBody(BaseModel):
    uploads_dir: str = ""
    exchange_dir: str = ""
    dropzone_dir: str = ""


class StorageOpenBody(BaseModel):
    folder: str  # uploads | exchange | dropzone | temp | data


class ExchangeCombineBody(BaseModel):
    file_ids: list[str]
    output_name: str = ""


class ExchangeSplitBody(BaseModel):
    file_id: str
    page_range: str = "1"
    output_name: str = ""


class ExchangeCompressBody(BaseModel):
    file_id: str
    preset: str = "balanced"  # high | balanced | small
    target_kb: int | None = None


class ExchangePrintAllBody(BaseModel):
    file_ids: list[str]


class SplitPrintBody(BaseModel):
    bw_printer: str = ""
    color_printer: str = ""
    pdf_password: str = ""


class BackupExportBody(BaseModel):
    password: str


class WatchedFolderBody(BaseModel):
    watch_folder: str = ""
    watch_enabled: bool = False
    watch_auto_print: bool = False
    watch_color_mode: str = "bw"


class PrepRotateBody(BaseModel):
    source_type: str  # job | exchange
    item_id: str
    page_index: int = 0
    degrees: int = 90
    pdf_password: str = ""


class PrepDeletePageBody(BaseModel):
    source_type: str
    item_id: str
    page_index: int = 0
    pdf_password: str = ""


class PrepFilterBody(BaseModel):
    source_type: str
    item_id: str
    scan_filter: str = "magic_color"  # original | magic_color | crisp_bw
    pdf_password: str = ""


class PrepStampBody(BaseModel):
    source_type: str
    item_id: str
    page_index: int = 0
    sig_data_url: str
    position: str = "bottom_right"
    width_ratio: float = 0.28
    pdf_password: str = ""


class PrepOcrBody(BaseModel):
    source_type: str
    item_id: str
    pdf_password: str = ""


class PrepCompressBody(BaseModel):
    source_type: str
    item_id: str
    preset: str = "balanced"
    target_kb: int | None = None
    pdf_password: str = ""


class PrepWatermarkBody(BaseModel):
    source_type: str
    item_id: str
    text: str = "CONFIDENTIAL"
    opacity: float = 0.22
    pdf_password: str = ""


class PrepPageNumBody(BaseModel):
    source_type: str
    item_id: str
    position: str = "bottom_center"
    pdf_password: str = ""


class PrepPasswordBody(BaseModel):
    source_type: str
    item_id: str
    new_password: str = ""
    pdf_password: str = ""


class PrepPdfImagesBody(BaseModel):
    source_type: str
    item_id: str
    fmt: str = "png"
    dpi: int = 180
    pdf_password: str = ""


class PrepImgConvertBody(BaseModel):
    source_type: str
    item_id: str
    out_fmt: str = "jpg"
    width: int | None = None
    height: int | None = None
    quality: int = 90


class ApproveBody(BaseModel):
    printer_name: str = ""
    paid: bool | None = None
    pdf_password: str = ""


class RejectBody(BaseModel):
    reason: str = "Unable to print this order."


class PaidBody(BaseModel):
    paid: bool
    payment_method: str = ""  # "cash" | "upi" | ""


class PriceOverrideBody(BaseModel):
    price: float


class PaymentChoiceBody(BaseModel):
    choice: str  # "cash" | "upi"


class QuickCollectBody(BaseModel):
    amount: float
    service_tag: str = "CSC Form"
    note: str = ""
    customer_token: str = ""
    customer_name: str = "Walk-In Customer"


class BatchPrintBody(BaseModel):
    job_ids: list[str]
    printer_name: str = ""


class CancelSpoolerBody(BaseModel):
    printer: str
    job_id: int


class PrinterConfigBody(BaseModel):
    name: str
    role: str = "both"
    enabled: bool = True
    paper_sizes: list[str] = ["A4", "Letter", "Legal"]


class DefaultPrintersBody(BaseModel):
    use_default_printers: bool = True
    default_printer_bw: str = ""
    default_printer_color: str = ""
    default_printer_other: str = ""
    print_scale_mode: str = "fit"  # "fit" | "actual"
    dismiss_prompt: bool = True


class PinChangeBody(BaseModel):
    role: str
    new_pin: str


# ============================================================
# Static Page Routes (Strict Separation!)
# ============================================================

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
async def serve_dashboard():
    return FileResponse(STATIC_DIR / "dashboard.html", media_type="text/html", headers={"Cache-Control": "no-store"})


def require_owner(request: Request) -> dict[str, Any]:
    sess = _get_session(request)
    if not sess:
        raise HTTPException(status_code=401, detail="Owner sign-in required.")
    if sess["role"] != "owner":
        raise HTTPException(status_code=403, detail="Owner permission required (Staff account restricted).")
    return sess


@app.get("/s", include_in_schema=False)
async def serve_staff_short_redirect():
    return RedirectResponse(url="/staff", status_code=302)


@app.get("/staff", include_in_schema=False)
async def serve_staff_dashboard():
    return FileResponse(STATIC_DIR / "dashboard.html", media_type="text/html")


@app.get("/kiosk", include_in_schema=False)
async def serve_kiosk():
    return FileResponse(STATIC_DIR / "kiosk.html", media_type="text/html", headers={"Cache-Control": "no-store"})


@app.get("/k/{secret}", include_in_schema=False)
async def serve_kiosk_qr(secret: str, request: Request):
    if secret != auth.get_kiosk_secret():
        return HTMLResponse("<h2>Counter QR expired. Please scan the latest QR at the print counter.</h2>", status_code=403)
    resp = RedirectResponse(url="/kiosk", status_code=302)
    resp.set_cookie("traybeam_kiosk_ok", secret, max_age=86400 * 30, httponly=True, samesite="lax", secure=_is_request_https(request))
    return resp


# ============================================================
# PWA Web Share Target (WhatsApp -> Share -> TrayBeam Print)
# ============================================================

@app.get("/manifest.webmanifest", include_in_schema=False)
async def kiosk_manifest():
    shop = db.get_settings().get("shop_name", "TrayBeam Print")
    return JSONResponse(
        {
            "name": f"{shop} — Quick Print",
            "short_name": "TrayBeam",
            "start_url": "/kiosk",
            "scope": "/",
            "display": "standalone",
            "background_color": "#F2EFE9",
            "theme_color": "#111113",
            "icons": [
                {"src": "/static/kiosk-icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any maskable"},
                {"src": "/static/kiosk-icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
            ],
            "share_target": {
                "action": "/share-receive",
                "method": "POST",
                "enctype": "multipart/form-data",
                "params": {
                    "title": "title",
                    "text": "text",
                    "files": [
                        {
                            "name": "shared_files",
                            "accept": [
                                "application/pdf",
                                "image/*",
                                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                                ".pdf",
                                ".jpg",
                                ".jpeg",
                                ".png",
                                ".webp",
                                ".docx",
                            ],
                        }
                    ],
                },
            },
        },
        media_type="application/manifest+json",
    )


@app.get("/sw.js", include_in_schema=False)
async def kiosk_service_worker():
    sw_js = """
self.addEventListener('install', (event) => { self.skipWaiting(); });
self.addEventListener('activate', (event) => { event.waitUntil(self.clients.claim()); });
self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (event.request.method === 'POST' && url.pathname === '/share-receive') {
    event.respondWith((async () => {
      try {
        const formData = await event.request.formData();
        const files = formData.getAll('shared_files').filter((f) => f && f.size > 0);
        const cache = await caches.open('traybeam-shared-incoming');
        // Clear any stale entries first
        const keys = await cache.keys();
        await Promise.all(keys.map((k) => cache.delete(k)));
        for (let i = 0; i < files.length; i++) {
          const f = files[i];
          await cache.put(`/incoming-file-${i}`, new Response(f, {
            headers: {
              'Content-Type': f.type || 'application/octet-stream',
              'X-Filename': encodeURIComponent(f.name || `shared_${i + 1}`)
            }
          }));
        }
        return Response.redirect(`/kiosk?shared=${files.length}`, 303);
      } catch (err) {
        return Response.redirect('/kiosk?shared=0', 303);
      }
    })());
  }
});
""".strip()
    return Response(
        content=sw_js,
        media_type="application/javascript",
        headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-store"},
    )


# ============================================================
# Auth Routes (Owner / Staff)
# ============================================================

@app.get("/api/auth/me")
async def auth_me(request: Request):
    ip = request.client.host if request.client else ""
    sess = _get_session(request)
    if not sess:
        return {"authenticated": False, "role": None, "is_host_pc": _is_host_ip(ip)}
    allow_remote = sess["role"] == "owner"
    if sess["role"] == "staff":
        sid = sess.get("staff_id", "")
        if sid and sid != "STAFF":
            acc = db.get_staff(sid)
            allow_remote = bool(acc and acc["active"] and acc["allow_remote"])
    return {
        "authenticated": True,
        "role": sess["role"],
        "staff_id": sess.get("staff_id", "OWNER"),
        "staff_name": sess.get("staff_name", "Owner"),
        "allow_remote": allow_remote,
        "is_host_pc": _is_host_ip(ip),
        "device": sess["device"],
        "org_id": db.get_org_id(),
        "app_version": APP_VERSION,
        "install_mode": get_install_mode(),
        "is_msix": is_msix(),
        "server_url": str(request.base_url).rstrip("/"),
        "license": lic.get_status(),
    }


@app.get("/api/license/status")
async def api_license_status(request: Request):
    """Readable by signed-in counter users OR loopback host PC (for Launcher/activation)."""
    ip = request.client.host if request.client else ""
    sess = _get_session(request)
    if ip not in {"127.0.0.1", "::1", "localhost"} and (not sess or sess["role"] not in {"owner", "staff"}):
        raise HTTPException(status_code=401, detail="Authentication required.")
    return lic.get_status()


class LicenseActivateBody(BaseModel):
    license_key: str


@app.post("/api/admin/license/activate")
async def api_license_activate(body: LicenseActivateBody, request: Request):
    """Activate an Ed25519-signed 1-year license key (Owner or host PC loopback)."""
    ip = request.client.host if request.client else ""
    sess = _get_session(request)
    if ip not in {"127.0.0.1", "::1", "localhost"} and (not sess or sess["role"] != "owner"):
        raise HTTPException(status_code=403, detail="Owner permission required to activate license.")
    ok, msg, st = lic.activate_key(body.license_key)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    db.log_audit("owner", "license_activated", f"Activated {st.get('plan')} license (expires {datetime.datetime.fromtimestamp(st.get('expires_at', 0)).strftime('%Y-%m-%d')})", ip)
    return {"ok": True, "message": msg, "license": st}


@app.post("/api/auth/login")
async def auth_login(body: LoginBody, request: Request, response: Response):
    ip = request.client.host if request.client else "unknown"
    ok, wait = auth.check_rate_limit(ip)
    if not ok:
        raise HTTPException(status_code=429, detail=f"Too many wrong PINs. Wait {wait}s.")

    token: str | None = None
    role: str | None = None
    staff_id = "OWNER"
    staff_name = "Owner"
    allow_remote = False

    # Named Staff ID login (e.g. S101 / RAHUL)
    if body.staff_id.strip():
        lst = lic.get_status()
        if not lst.get("allow_staff"):
            raise HTTPException(status_code=403, detail="Staff accounts require a 3-PC or 5-PC license plan. Upgrade in License & Plans.")
        acc = db.get_staff(body.staff_id)
        if not acc or not acc["active"]:
            auth.failed_attempts.setdefault(ip, []).append(time.time())
            db.log_audit("anonymous", "login_failed", f"Unknown/disabled Staff ID {body.staff_id}", ip)
            raise HTTPException(status_code=401, detail="Invalid or disabled Staff ID.")
        if not await asyncio.to_thread(auth.verify_staff_account, body.pin, acc["pin_salt"], acc["pin_hash"]):
            auth.failed_attempts.setdefault(ip, []).append(time.time())
            db.log_audit("anonymous", "login_failed", f"Wrong PIN for Staff ID {acc['staff_id']}", ip)
            raise HTTPException(status_code=401, detail="Incorrect PIN for this Staff ID.")
        token = auth.create_session_for_staff(
            acc["staff_id"], acc["display_name"], acc["allow_remote"], ip, request.headers.get("User-Agent", "")
        )
        role = "staff"
        staff_id = acc["staff_id"]
        staff_name = acc["display_name"]
        allow_remote = acc["allow_remote"]
    else:
        token, role = await asyncio.to_thread(
            auth.login_with_pin, body.pin, ip, request.headers.get("User-Agent", ""), mode=body.mode
        )
        if not token or not role:
            db.log_audit("anonymous", "login_failed", "Wrong PIN attempt", ip)
            raise HTTPException(status_code=401, detail="Invalid PIN. Check Owner or Staff mode.")
        if role == "staff" and not lic.get_status().get("allow_staff"):
            raise HTTPException(status_code=403, detail="Staff portal is disabled on the 1-PC Solo plan. Upgrade to 3-PC or 5-PC.")
        if role == "owner":
            allow_remote = True
        else:
            staff_id = "STAFF"
            staff_name = "Shared Staff"

    response.set_cookie(
        ADMIN_COOKIE, token, max_age=7 * 86400, httponly=True, samesite="lax", secure=_active_https, path="/"
    )
    actor = f"staff:{staff_id} ({staff_name})" if role == "staff" else "owner"
    db.log_audit(actor, "login", f"Signed in ({role})", ip)
    return {
        "ok": True,
        "role": role,
        "staff_id": staff_id,
        "staff_name": staff_name,
        "allow_remote": allow_remote,
        "is_host_pc": _is_host_ip(ip),
    }


@app.get("/admin-sso/{token}", include_in_schema=False)
async def desktop_owner_sso(token: str, request: Request):
    """One-time auto-login strictly from the local Desktop GUI app (loopback only)."""
    ip = request.client.host if request.client else ""
    if ip not in {"127.0.0.1", "::1", "localhost"}:
        raise HTTPException(status_code=403, detail="Desktop SSO is only allowed on the host PC.")
    sess_tok = auth.consume_desktop_owner_token(token, ip, request.headers.get("User-Agent", ""))
    if not sess_tok:
        return RedirectResponse(url="/", status_code=302)
    resp = RedirectResponse(url="/", status_code=302)
    resp.set_cookie(
        ADMIN_COOKIE, sess_tok, max_age=7 * 86400, httponly=True, samesite="lax", secure=_active_https, path="/"
    )
    db.log_audit("owner", "desktop_sso", "Owner opened Admin Dashboard from Desktop GUI", ip)
    return resp


class InitialSetupBody(BaseModel):
    shop_name: str = ""
    owner_pin: str = ""
    staff_pin: str = ""


@app.get("/setup", include_in_schema=False, response_class=HTMLResponse)
async def desktop_first_time_setup_page(request: Request):
    """Native HTTPS loopback First-Time Setup screen (zero pywebview js_api dependency)."""
    ip = request.client.host if request.client else ""
    if ip not in {"127.0.0.1", "::1", "localhost"}:
        raise HTTPException(status_code=403, detail="First-time setup is only allowed on the host PC.")
    if not auth.needs_setup:
        return RedirectResponse(url="/", status_code=302)
    safe_shop = html.escape(db.get_settings().get("shop_name", "TrayBeam Print & Cyber Cafe"))
    return HTMLResponse(f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width,initial-scale=1.0" />
<link rel="icon" type="image/png" sizes="192x192" href="/static/kiosk-icon-192.png" />
<title>TrayBeam Cyber Café — First-Time Setup</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; min-height: 100vh; display: grid; place-items: center; padding: 24px;
    background: #252932; color: #eef0f4;
    font-family: "Segoe UI", system-ui, Arial, sans-serif;
  }}
  .card {{
    width: 100%; max-width: 440px; padding: 30px 28px; border-radius: 4px;
    background: #2c313c; border: 1px solid #3e4554; border-top: 4px solid #ff4a1c;
    box-shadow: 10px 10px 24px rgba(13,16,22,.58), -6px -6px 16px rgba(64,72,88,.25);
  }}
  .brand {{ display: flex; align-items: center; gap: 10px; margin-bottom: 14px; }}
  .dot {{ width: 14px; height: 14px; border-radius: 3px; background: #ff4a1c; box-shadow: 0 0 10px rgba(255,74,28,.55); }}
  .tag {{ font-family: Consolas, monospace; font-size: 11px; font-weight: 700; letter-spacing: .12em; color: #ff4a1c; }}
  h1 {{ margin: 0 0 6px; font-size: 22px; letter-spacing: -.02em; }}
  p {{ margin: 0 0 18px; font-size: 13px; color: #9ea7b5; line-height: 1.5; }}
  label {{ display: block; font-family: Consolas, monospace; font-size: 11px; font-weight: 700; color: #9ea7b5; letter-spacing: .06em; text-transform: uppercase; margin: 12px 0 5px; }}
  input {{
    width: 100%; padding: 10px 12px; border-radius: 3px; border: 1px solid #3e4554;
    background: #1f232b; color: #eef0f4; font-size: 14px; font-weight: 600; outline: none;
  }}
  input:focus {{ border-color: #ff4a1c; }}
  .err {{ color: #ff6b81; font-family: Consolas, monospace; font-size: 12px; min-height: 18px; margin-top: 10px; }}
  button {{
    width: 100%; margin-top: 12px; padding: 12px 16px; border: none; border-radius: 3px;
    background: linear-gradient(135deg, #ff5d30, #d93810); color: #fff;
    font-family: Consolas, monospace; font-size: 13px; font-weight: 700; letter-spacing: .06em;
    text-transform: uppercase; cursor: pointer;
  }}
  button:hover {{ filter: brightness(1.06); }}
  button:disabled {{ opacity: .55; cursor: wait; }}
  .foot {{ margin-top: 14px; text-align: center; font-family: Consolas, monospace; font-size: 10px; color: #828b99; }}
</style>
</head>
<body>
  <form class="card" id="setupForm" autocomplete="off">
    <div class="brand"><span class="dot"></span><span class="tag">TRAYBEAM.CAFE // FIRST-TIME SETUP</span></div>
    <h1>Configure Your Counter</h1>
    <p>Choose your own Owner PIN (full control) and Staff PIN (print &amp; dropzone only). No black CMD window or random PINs.</p>
    <label for="shop">Shop Name</label>
    <input id="shop" value="{safe_shop}" maxlength="60" />
    <label for="opin">Owner PIN (4–8 digits)</label>
    <input id="opin" type="password" inputmode="numeric" maxlength="8" placeholder="e.g. 246810" required />
    <label for="spin">Staff PIN (4–8 digits)</label>
    <input id="spin" type="password" inputmode="numeric" maxlength="8" placeholder="e.g. 1234" required />
    <div id="err" class="err"></div>
    <button id="go" type="submit">Save PINs &amp; Launch Counter →</button>
    <div class="foot">RUNS LOCALLY IN THIS WINDOW · ZERO BROWSER REQUIRED</div>
  </form>
<script>
  const form = document.getElementById("setupForm");
  const btn = document.getElementById("go");
  const err = document.getElementById("err");
  form.addEventListener("submit", async (e) => {{
    e.preventDefault();
    err.textContent = "";
    btn.disabled = true;
    btn.textContent = "Launching Counter Studio...";
    try {{
      const resp = await fetch("/api/setup/complete", {{
        method: "POST",
        credentials: "same-origin",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{
          shop_name: document.getElementById("shop").value.trim(),
          owner_pin: document.getElementById("opin").value.trim(),
          staff_pin: document.getElementById("spin").value.trim(),
        }}),
      }});
      const data = await resp.json().catch(() => ({{}}));
      if (!resp.ok || !data.ok) {{
        err.textContent = data.detail || "Please check your PINs (4–8 digits each, must be different).";
        btn.disabled = false;
        btn.textContent = "Save PINs & Launch Counter →";
        return;
      }}
      window.location.href = data.redirect || "/";
    }} catch (ex) {{
      err.textContent = "Could not connect to local server: " + ex;
      btn.disabled = false;
      btn.textContent = "Save PINs & Launch Counter →";
    }}
  }});
</script>
</body>
</html>""")


@app.post("/api/setup/complete")
async def desktop_first_time_setup_submit(body: InitialSetupBody, request: Request, response: Response):
    """Complete initial setup strictly on loopback host PC before PINs are set."""
    ip = request.client.host if request.client else ""
    if ip not in {"127.0.0.1", "::1", "localhost"}:
        raise HTTPException(status_code=403, detail="First-time setup is only allowed on the host PC.")
    if not auth.needs_setup:
        raise HTTPException(status_code=403, detail="Initial setup has already been completed.")
    shop = body.shop_name.strip()
    if shop:
        db.update_settings({"shop_name": shop})
    ok, msg = auth.complete_initial_setup(body.owner_pin.strip(), body.staff_pin.strip())
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    # Immediately sign Owner in on loopback so the window transitions straight into Counter Studio!
    sso_tok = auth.create_desktop_owner_token()
    sess_tok = auth.consume_desktop_owner_token(sso_tok, ip, request.headers.get("User-Agent", ""))
    if sess_tok:
        response.set_cookie(
            ADMIN_COOKIE, sess_tok, max_age=7 * 86400, httponly=True, samesite="lax", secure=_active_https, path="/"
        )
    db.log_audit("owner", "initial_setup", f"Completed initial setup for '{shop or 'TrayBeam Cafe'}'", ip)
    return {"ok": True, "redirect": "/"}


# ============================================================
# Host-PC-Only Cafe Launcher, Start/Stop, QR Hub & PIN Recovery
# Strictly restricted to loopback (127.0.0.1 / ::1) so customers
# & staff PCs can NEVER access PIN reset or tunnel controls.
# ============================================================

def _require_loopback(request: Request) -> str:
    ip = request.client.host if request.client else ""
    if ip not in {"127.0.0.1", "::1", "localhost"}:
        raise HTTPException(status_code=403, detail="Launcher is only accessible on the host counter PC.")
    return ip


class LauncherToggleBody(BaseModel):
    action: str = "start"  # start | stop


class LauncherPinsBody(BaseModel):
    shop_name: str = ""
    owner_pin: str = ""
    staff_pin: str = ""


def _launcher_status_payload() -> dict[str, Any]:
    s = db.get_settings()
    kiosk_on = bool(s.get("kiosk_enabled", True))
    perm_base = str(s.get("permanent_base_url") or "").strip().rstrip("/")
    is_perm = bool(perm_base.startswith("https://"))
    tunnel_kiosk = _public_kiosk_url() if (is_perm or _active_tunnel_url) else ""
    tunnel_running = bool(_tunnel_mgr_ref and getattr(_tunnel_mgr_ref, "is_running", lambda: False)())
    return {
        "cafe_live": kiosk_on,
        "kiosk_enabled": kiosk_on,
        "is_permanent_qr": is_perm,
        "store_slug": _store_slug(s),
        "tunnel_live": bool(is_perm or _active_tunnel_url),
        "tunnel_running": tunnel_running,
        "tunnel_status": "PERMANENT DOMAIN" if is_perm else (_tunnel_status_text or ("LIVE HTTPS" if _active_tunnel_url else ("Starting..." if tunnel_running else "Stopped"))),
        "tunnel_url": tunnel_kiosk,
        "kiosk_wifi_url": _kiosk_url(),
        "staff_url": _staff_url(),
        "shop_name": s.get("shop_name", "TrayBeam Print & Cyber Cafe"),
        "org_id": s.get("org_id", ""),
        "needs_setup": auth.needs_setup,
        "pending_count": len(db.list_jobs(status="awaiting_approval", limit=200)),
        "exchange_count": len(db.list_exchange_all(200)),
        "app_version": APP_VERSION,
        "install_mode": get_install_mode(),
        "is_msix": is_msix(),
    }


@app.get("/api/launcher/status")
async def launcher_status(request: Request):
    _require_loopback(request)
    return _launcher_status_payload()


@app.get("/api/launcher/qr")
async def launcher_qr(request: Request, mode: str = Query("5g")):
    _require_loopback(request)
    m = mode.lower().strip()
    if m == "staff":
        url = _staff_url()
    elif m == "5g":
        url = _public_kiosk_url()
    else:
        url = _kiosk_url()
    png = _make_qr_png(url)
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.post("/api/launcher/toggle")
async def launcher_toggle(body: LauncherToggleBody, request: Request):
    ip = _require_loopback(request)
    act = body.action.strip().lower()
    if act == "stop":
        db.update_settings({"kiosk_enabled": False})
        if _tunnel_mgr_ref:
            try:
                _tunnel_mgr_ref.stop()
            except Exception:
                pass
        set_tunnel_status("", "Stopped")
        db.log_audit("owner", "cafe_stopped", "Paused customer kiosk & stopped 5G Drop tunnel from Launcher", ip)
    else:
        db.update_settings({"kiosk_enabled": True})
        if _tunnel_mgr_ref and not _tunnel_mgr_ref.is_running():
            s_cur = db.get_settings()
            named_tok = str(s_cur.get("cf_tunnel_token") or "").strip()
            perm_base = str(s_cur.get("permanent_base_url") or "").strip().rstrip("/")
            set_tunnel_status(
                perm_base if (named_tok and perm_base) else "",
                "Connecting permanent domain..." if named_tok else "Starting 5G Drop tunnel...",
            )
            try:
                _tunnel_mgr_ref.start(
                    on_url=lambda u: set_tunnel_status(u, "LIVE PERMANENT HTTPS" if named_tok else "LIVE HTTPS"),
                    on_status=lambda st, m: set_tunnel_status(
                        m if st == "live" else "",
                        ("LIVE PERMANENT HTTPS" if named_tok else "LIVE HTTPS") if st == "live" else m,
                    ),
                    auto_download=True,
                    named_token=named_tok,
                    public_url=perm_base,
                )
            except Exception as exc:
                set_tunnel_status("", f"Tunnel unavailable: {exc}")
        db.log_audit("owner", "cafe_started", "Started customer kiosk & 5G Drop tunnel from Launcher", ip)
    return _launcher_status_payload()


@app.post("/api/launcher/rotate-qr")
async def launcher_rotate_qr(request: Request):
    ip = _require_loopback(request)
    auth.rotate_kiosk_secret()
    db.log_audit("owner", "qr_rotated", "Rotated counter QR secret from Launcher", ip)
    return _launcher_status_payload()


@app.post("/api/launcher/pins")
async def launcher_save_pins(body: LauncherPinsBody, request: Request):
    ip = _require_loopback(request)
    shop = body.shop_name.strip()
    op = body.owner_pin.strip()
    sp = body.staff_pin.strip()
    if shop:
        db.update_settings({"shop_name": shop})
    if auth.needs_setup:
        if not op:
            raise HTTPException(status_code=400, detail="Please enter an Owner PIN (4–8 digits) to finish initial setup.")
        ok, msg = auth.complete_initial_setup(op, sp)
        if not ok:
            raise HTTPException(status_code=400, detail=msg)
        db.log_audit("owner", "initial_setup", f"Completed initial setup from Launcher for '{shop or 'TrayBeam Cafe'}'", ip)
        return {"ok": True, "message": "Initial Owner/Staff PINs saved! You can now click Open Counter Studio.", "status": _launcher_status_payload()}
    changed: list[str] = []
    if op:
        ok, msg = auth.change_pin("owner", op)
        if not ok:
            raise HTTPException(status_code=400, detail=f"Owner PIN: {msg}")
        changed.append("Owner PIN")
    if sp:
        ok, msg = auth.change_pin("staff", sp)
        if not ok:
            raise HTTPException(status_code=400, detail=f"Staff PIN: {msg}")
        changed.append("Staff PIN")
    if shop:
        changed.append("Shop Name")
    if not changed:
        raise HTTPException(status_code=400, detail="Enter a Shop Name, Owner PIN, or Staff PIN to save.")
    db.log_audit("owner", "pins_reset_launcher", f"Updated {', '.join(changed)} from Host PC Launcher", ip)
    return {"ok": True, "message": f"Saved {', '.join(changed)}!", "status": _launcher_status_payload()}


@app.post("/api/launcher/firewall")
async def launcher_firewall(request: Request):
    _require_loopback(request)
    try:
        import tunnel_manager
        ok, msg = await asyncio.to_thread(tunnel_manager.apply_cafe_firewall_uac, _active_port, _active_kiosk_port)
        return {"ok": ok, "message": msg}
    except Exception as exc:
        return {"ok": False, "message": str(exc)}


@app.post("/api/launcher/show-window")
async def launcher_show_window(request: Request):
    """Bring the desktop EXE's QR/Server Launcher window back to front (loopback only)."""
    _require_loopback(request)
    if callable(_show_launcher_cb):
        try:
            _show_launcher_cb()
            return {"ok": True, "mode": "desktop"}
        except Exception:
            pass
    return {"ok": True, "mode": "browser", "url": "/launcher"}


@app.get("/launcher/enter", include_in_schema=False)
async def launcher_enter_dashboard(request: Request):
    """One-click Owner login directly from Host PC Launcher (loopback only)."""
    ip = _require_loopback(request)
    tok = auth.create_desktop_owner_token()
    sess_tok = auth.consume_desktop_owner_token(tok, ip, request.headers.get("User-Agent", ""))
    resp = RedirectResponse(url="/", status_code=302)
    if sess_tok:
        resp.set_cookie(
            ADMIN_COOKIE, sess_tok, max_age=7 * 86400, httponly=True, samesite="lax", secure=_active_https, path="/"
        )
    db.log_audit("owner", "desktop_sso", "Owner opened Counter Studio from Host Launcher", ip)
    return resp


@app.get("/launcher", include_in_schema=False, response_class=HTMLResponse)
async def desktop_launcher_page(request: Request):
    """All-in-one Host PC Control Launcher inside TrayBeamCafe.exe (Start/Stop, QR, Links, PIN Reset)."""
    _require_loopback(request)
    return HTMLResponse("""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width,initial-scale=1.0" />
<link rel="icon" type="image/png" sizes="192x192" href="/static/kiosk-icon-192.png" />
<title>TrayBeam Cyber Café — Control Launcher</title>
<style>
  :root {
    --bg:#252932; --deep:#1e222a; --surf:#2c313c; --rec:#1f232b;
    --ink:#eef0f4; --mut:#97a0af; --line:#3e4554; --acc:#ff4a1c; --acc2:#d93810;
    --ok:#14d390; --bad:#ff5c72; --blue:#4da3ff;
  }
  * { box-sizing:border-box; }
  body { margin:0; min-height:100vh; background:var(--bg); color:var(--ink); font-family:"Segoe UI",system-ui,Arial,sans-serif; padding:18px 22px 28px; }
  .wrap { max-width:1100px; margin:0 auto; display:flex; flex-direction:column; gap:14px; }
  .top { display:flex; justify-content:space-between; align-items:center; gap:12px; flex-wrap:wrap; background:var(--surf); border:1px solid var(--line); border-top:3px solid var(--acc); border-radius:4px; padding:14px 18px; }
  .brand { display:flex; align-items:center; gap:12px; }
  .brand img { width:38px; height:38px; border-radius:8px; }
  .tag { font-family:Consolas,monospace; font-size:10px; font-weight:700; letter-spacing:.12em; color:var(--acc); text-transform:uppercase; }
  h1 { margin:2px 0 0; font-size:20px; letter-spacing:-.02em; }
  .pill { font-family:Consolas,monospace; font-size:11px; font-weight:700; padding:5px 10px; border-radius:3px; border:1px solid var(--line); background:var(--rec); }
  .pill.on { border-color:var(--ok); color:var(--ok); }
  .pill.off { border-color:var(--bad); color:var(--bad); }
  .btn { display:inline-flex; align-items:center; justify-content:center; gap:6px; padding:9px 14px; border-radius:3px; border:1px solid var(--line); background:var(--surf); color:var(--ink); font-family:Consolas,monospace; font-size:11px; font-weight:700; letter-spacing:.04em; text-transform:uppercase; cursor:pointer; text-decoration:none; }
  .btn:hover { border-color:var(--ink); }
  .btn-hot { background:linear-gradient(135deg,#ff5d30,var(--acc2)); border-color:var(--acc2); color:#fff; }
  .btn-ok { border-color:var(--ok); color:var(--ok); }
  .btn-bad { border-color:var(--bad); color:var(--bad); }
  .btn-lg { padding:12px 18px; font-size:12px; }
  .bar { display:grid; grid-template-columns:1.3fr 1fr auto auto; gap:10px; align-items:center; background:var(--surf); border:1px solid var(--line); border-radius:4px; padding:12px 16px; }
  .stats { display:flex; gap:18px; font-family:Consolas,monospace; font-size:12px; }
  .stats strong { display:block; font-size:18px; color:var(--acc); }
  .grid { display:grid; grid-template-columns:1.25fr 0.9fr; gap:14px; }
  .card { background:var(--surf); border:1px solid var(--line); border-radius:4px; padding:18px; }
  .card h2 { margin:0 0 10px; font-size:14px; font-family:Consolas,monospace; letter-spacing:.06em; text-transform:uppercase; color:var(--ink); border-bottom:1px solid var(--line); padding-bottom:8px; }
  .tabs { display:flex; gap:6px; margin-bottom:12px; flex-wrap:wrap; }
  .qr-row { display:grid; grid-template-columns:220px 1fr; gap:18px; align-items:center; }
  .qr-box { width:220px; height:220px; background:#fff; padding:10px; border-radius:4px; display:grid; place-items:center; }
  .qr-box img { width:100%; height:100%; object-fit:contain; }
  .url-box { display:block; width:100%; background:var(--rec); border:1px solid var(--line); border-radius:3px; padding:9px 11px; font-family:Consolas,monospace; font-size:12px; font-weight:700; color:var(--blue); word-break:break-all; user-select:all; margin:8px 0 10px; }
  .row { display:flex; gap:8px; flex-wrap:wrap; align-items:center; }
  label { display:block; font-family:Consolas,monospace; font-size:10px; font-weight:700; letter-spacing:.06em; text-transform:uppercase; color:var(--mut); margin:10px 0 4px; }
  input { width:100%; padding:9px 11px; border-radius:3px; border:1px solid var(--line); background:var(--rec); color:var(--ink); font-size:13px; font-weight:600; outline:none; }
  input:focus { border-color:var(--acc); }
  .msg { font-family:Consolas,monospace; font-size:11px; min-height:16px; margin-top:8px; }
  .msg.ok { color:var(--ok); }
  .msg.err { color:var(--bad); }
  .setup-warn { display:none; margin-bottom:10px; padding:9px 11px; border-left:4px solid var(--acc); background:var(--rec); font-size:12px; color:#ffd7c7; }
  @media (max-width:860px) { .grid, .bar, .qr-row { grid-template-columns:1fr; } .qr-box { margin:auto; } }
</style>
</head>
<body>
  <div class="wrap">
    <div class="top">
      <div class="brand">
        <img src="/static/kiosk-icon-192.png" alt="TrayBeam" />
        <div>
          <div class="tag">TRAYBEAM.CAFE // HOST CONTROL LAUNCHER</div>
          <h1 id="shopTitle">TrayBeam Print &amp; Cyber Cafe</h1>
        </div>
      </div>
      <div class="row">
        <span id="orgBadge" class="pill">ORG: —</span>
        <span id="cafePill" class="pill on">● CHECKING</span>
        <a href="/launcher/enter" class="btn btn-hot btn-lg">Open Counter Studio →</a>
      </div>
    </div>

    <div class="bar">
      <button id="toggleBtn" class="btn btn-hot btn-lg" type="button">▶ Start Café System</button>
      <div class="stats">
        <div><strong id="stPending">0</strong>PENDING</div>
        <div><strong id="stDrop">0</strong>DROPZONE</div>
        <div><strong id="stTunnel" style="font-size:12px;color:var(--ink);padding-top:6px">—</strong>5G DROP</div>
      </div>
      <button id="fwBtn" class="btn" type="button">Firewall Setup</button>
      <a href="/api/launcher/poster" target="_blank" class="btn">Print Poster</a>
    </div>

    <div class="grid">
      <div class="card">
        <h2>Customer &amp; Staff QR Codes</h2>
        <div class="tabs">
          <button type="button" class="btn btn-hot" data-m="5g">5G Drop QR (Default)</button>
          <button type="button" class="btn" data-m="wifi">Café Wi-Fi QR</button>
          <button type="button" class="btn" data-m="staff">Staff Link QR</button>
        </div>
        <div class="qr-row">
          <div class="qr-box"><img id="qrImg" src="/api/launcher/qr?mode=5g" alt="Counter QR Code" /></div>
          <div>
            <div class="tag" id="qrTag">DEFAULT // 4G/5G CUSTOMER DROP</div>
            <p id="qrDesc" style="margin:6px 0 0;font-size:12px;color:var(--mut);line-height:1.5">Customers scan on their own mobile data — zero Wi-Fi sharing. Café Wi-Fi QR also runs in parallel for large files.</p>
            <code id="qrUrl" class="url-box">—</code>
            <div class="row">
              <button id="copyUrlBtn" class="btn btn-hot" type="button">Copy Link</button>
              <a id="previewLink" href="/kiosk" target="_blank" class="btn">Preview ↗</a>
              <button id="rotBtn" class="btn btn-bad" type="button">Rotate QR</button>
            </div>
            <div id="qrMsg" class="msg"></div>
          </div>
        </div>
      </div>

      <div class="card">
        <h2>Café Details &amp; PINs (Host PC Only)</h2>
        <div id="setupWarn" class="setup-warn"><strong>First-time setup:</strong> Set your Owner PIN (and optional Staff PIN) below so you can always sign in cleanly.</div>
        <form id="pinForm" autocomplete="off">
          <label for="fShop">Shop Name</label>
          <input id="fShop" maxlength="60" placeholder="TrayBeam Print & Cyber Cafe" />
          <label for="fOwner">Owner PIN (4–8 digits — leave blank to keep current)</label>
          <input id="fOwner" type="password" inputmode="numeric" maxlength="8" placeholder="New Owner PIN (e.g. 246810)" />
          <label for="fStaff">Staff PIN (4–8 digits — leave blank to keep current)</label>
          <input id="fStaff" type="password" inputmode="numeric" maxlength="8" placeholder="New Staff PIN (e.g. 1234)" />
          <div class="row" style="margin-top:12px">
            <button type="button" id="showPinBtn" class="btn">Show PINs</button>
            <button type="submit" class="btn btn-hot" style="flex:1">Save Shop &amp; PINs</button>
          </div>
          <div id="pinMsg" class="msg"></div>
        </form>
        <p style="margin:12px 0 0;font-size:11px;color:var(--mut);line-height:1.45">
          Forgot your PIN after signing out? Because you are physically on the host PC, you can reset your Owner &amp; Staff PIN right here anytime. Customers &amp; staff PCs cannot open this page.
        </p>
      </div>
    </div>
  </div>
<script>
(() => {
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => Array.from(document.querySelectorAll(s));
  let mode = "5g", st = null, shopInit = false;

  async function refresh() {
    try {
      const r = await fetch("/api/launcher/status");
      if (!r.ok) return;
      st = await r.json();
      $("#shopTitle").textContent = st.shop_name || "TrayBeam Cafe";
      if (!shopInit) { $("#fShop").value = st.shop_name || ""; shopInit = true; }
      $("#orgBadge").textContent = "ORG: " + (st.org_id || "—");
      $("#stPending").textContent = String(st.pending_count ?? 0);
      $("#stDrop").textContent = String(st.exchange_count ?? 0);
      $("#stTunnel").textContent = st.tunnel_live ? "LIVE" : (st.tunnel_running ? "WAIT" : "OFF");
      $("#cafePill").textContent = st.cafe_live ? "● CAFÉ LIVE" : "● CAFÉ STOPPED";
      $("#cafePill").className = st.cafe_live ? "pill on" : "pill off";
      $("#toggleBtn").textContent = st.cafe_live ? "■ Stop Café System" : "▶ Start Café System";
      $("#toggleBtn").className = st.cafe_live ? "btn btn-bad btn-lg" : "btn btn-hot btn-lg";
      $("#setupWarn").style.display = st.needs_setup ? "block" : "none";
      updateQr();
    } catch (_) {}
  }

  function updateQr() {
    if (!st) return;
    let url = st.kiosk_wifi_url;
    if (mode === "5g") {
      url = st.tunnel_url || st.kiosk_wifi_url;
      $("#qrTag").textContent = st.tunnel_live ? "LIVE // 4G/5G CUSTOMER DROP (HTTPS)" : "STARTING 5G TUNNEL // SHOWING WI-FI QR";
      $("#qrDesc").textContent = st.tunnel_live
        ? "Customers scan on their own mobile data — zero Wi-Fi sharing. Café Wi-Fi QR also runs in parallel."
        : (st.tunnel_status + " — customers can already scan the Wi-Fi QR meanwhile.");
      $("#previewLink").href = "/kiosk";
    } else if (mode === "wifi") {
      url = st.kiosk_wifi_url;
      $("#qrTag").textContent = "PARALLEL // CAFÉ WI-FI LAN (LARGE FILES)";
      $("#qrDesc").textContent = "Direct local Wi-Fi speed for big PDFs & photo batches. Runs alongside 5G Drop.";
      $("#previewLink").href = "/kiosk";
    } else {
      url = st.staff_url;
      $("#qrTag").textContent = "STAFF PORTAL // COPY FOR STAFF PCs";
      $("#qrDesc").textContent = "Copy and bookmark this link on staff computers. Staff sign in with their own Staff ID + PIN.";
      $("#previewLink").href = "/staff";
    }
    $("#qrUrl").textContent = url || "—";
    $("#qrImg").src = "/api/launcher/qr?mode=" + mode + "&t=" + Date.now();
  }

  $$("[data-m]").forEach((b) => b.addEventListener("click", () => {
    mode = b.dataset.m;
    $$("[data-m]").forEach((x) => x.classList.toggle("btn-hot", x === b));
    updateQr();
  }));

  $("#toggleBtn").addEventListener("click", async () => {
    const action = st && st.cafe_live ? "stop" : "start";
    $("#toggleBtn").disabled = true;
    try {
      await fetch("/api/launcher/toggle", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action }),
      });
      await refresh();
    } finally { $("#toggleBtn").disabled = false; }
  });

  $("#copyUrlBtn").addEventListener("click", async () => {
    const txt = $("#qrUrl").textContent || "";
    try { await navigator.clipboard.writeText(txt); $("#qrMsg").className = "msg ok"; $("#qrMsg").textContent = "Link copied!"; }
    catch (_) { $("#qrMsg").className = "msg"; $("#qrMsg").textContent = "Select the blue link and press Ctrl+C."; }
    setTimeout(() => { $("#qrMsg").textContent = ""; }, 2200);
  });

  $("#rotBtn").addEventListener("click", async () => {
    if (!confirm("Rotate the Customer Counter QR secret? Old printed QR codes will stop working.")) return;
    await fetch("/api/launcher/rotate-qr", { method: "POST" });
    $("#qrMsg").className = "msg ok";
    $("#qrMsg").textContent = "QR rotated!";
    refresh();
  });

  $("#fwBtn").addEventListener("click", async () => {
    const r = await fetch("/api/launcher/firewall", { method: "POST" });
    const d = await r.json().catch(() => ({}));
    $("#qrMsg").className = d.ok ? "msg ok" : "msg err";
    $("#qrMsg").textContent = d.message || (d.ok ? "Firewall updated." : "Firewall setup cancelled.");
  });

  $("#showPinBtn").addEventListener("click", () => {
    const show = $("#fOwner").type === "password";
    $("#fOwner").type = show ? "text" : "password";
    $("#fStaff").type = show ? "text" : "password";
    $("#showPinBtn").textContent = show ? "Hide PINs" : "Show PINs";
  });

  $("#pinForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const m = $("#pinMsg");
    m.className = "msg"; m.textContent = "Saving...";
    try {
      const r = await fetch("/api/launcher/pins", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          shop_name: $("#fShop").value.trim(),
          owner_pin: $("#fOwner").value.trim(),
          staff_pin: $("#fStaff").value.trim(),
        }),
      });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) { m.className = "msg err"; m.textContent = d.detail || "Could not save PINs."; return; }
      m.className = "msg ok"; m.textContent = d.message || "Saved!";
      $("#fOwner").value = ""; $("#fStaff").value = "";
      refresh();
    } catch (ex) { m.className = "msg err"; m.textContent = String(ex); }
  });

  refresh();
  setInterval(refresh, 3500);
})();
</script>
</body>
</html>""")


@app.post("/api/auth/logout")
async def auth_logout(request: Request, response: Response):
    tok = request.cookies.get(ADMIN_COOKIE)
    if tok:
        auth.revoke_session(tok)
    response.delete_cookie(ADMIN_COOKIE, path="/")
    return {"ok": True}


# ============================================================
# Isolated Customer Kiosk API (ZERO admin / PC / remote exposure!)
# ============================================================

def _ensure_customer_token(request: Request, response: Response) -> str:
    tok = request.cookies.get(CUSTOMER_COOKIE)
    if not tok or len(tok) < 12:
        tok = secrets.token_urlsafe(18)
        response.set_cookie(CUSTOMER_COOKIE, tok, max_age=86400 * 7, httponly=True, samesite="lax", secure=_is_request_https(request), path="/")
    db.upsert_customer_session(tok)
    return tok


def _notify_exchange(item: dict[str, Any], event: str = "exchange_update") -> None:
    pub_counter = db.public_exchange_file(item, include_token=True)
    pub_customer = db.public_exchange_file(item, include_token=False)
    if _main_loop and _main_loop.is_running():
        asyncio.run_coroutine_threadsafe(hub.broadcast_counter(event, pub_counter), _main_loop)
        asyncio.run_coroutine_threadsafe(hub.send_customer(item["customer_token"], event, pub_customer), _main_loop)


@app.get("/api/kiosk/info")
async def kiosk_info(request: Request, response: Response):
    ctok = _ensure_customer_token(request, response)
    sess = db.get_customer_session(ctok) or {}
    s = db.get_settings()
    return {
        "shop_name": s["shop_name"],
        "cafe_pin": _cafe_pin(),
        "pwa_app_url": _pwa_app_url(),
        "currency": s["currency"],
        "kiosk_enabled": bool(s.get("kiosk_enabled", True)),
        "customer_name": str(sess.get("customer_name") or ""),
        "rates": {
            "bw_a4": s["rate_bw_a4"],
            "color_a4": s["rate_color_a4"],
            "bw_a3": s["rate_bw_a3"],
            "color_a3": s["rate_color_a3"],
            "bw_letter": s["rate_bw_letter"],
            "color_letter": s["rate_color_letter"],
            "bw_legal": s["rate_bw_legal"],
            "color_legal": s["rate_color_legal"],
            "duplex_discount_pct": s["duplex_discount_pct"],
        },
        "max_upload_mb": int(s.get("max_upload_mb", 50)),
        "retention_hours": float(s.get("retention_hours", 1.0)),
        "upi_id": str(s.get("upi_id") or "").strip(),
        "upi_payee_name": str(s.get("upi_payee_name") or s.get("shop_name") or "").strip(),
        "upi_is_merchant": bool(s.get("upi_is_merchant", False)),
        "upi_mcc": re.sub(r"\D+", "", str(s.get("upi_mcc") or ""))[:4],
        "upi_has_standee_qr": bool(str(s.get("upi_merchant_qr_uri") or "").strip().lower().startswith("upi://pay")),
        "pay_before_print": bool(s.get("pay_before_print", False)),
    }


@app.post("/api/kiosk/name")
async def kiosk_set_name(body: KioskNameBody, request: Request, response: Response):
    """Save customer reference name so the counter calls their ticket & sends files to the right person."""
    name = (body.name or "").strip()[:48]
    if not name or len(name) < 2:
        raise HTTPException(status_code=400, detail="Please enter your name (at least 2 characters).")
    ctok = _ensure_customer_token(request, response)
    db.upsert_customer_session(ctok, name)
    return {"ok": True, "customer_name": name}


@app.post("/api/kiosk/quote")
async def kiosk_quote(body: QuoteBody):
    s = db.get_settings()
    price = calculate_price(s, body.pages, body.copies, body.color_mode, body.paper_size, body.duplex, body.nup)
    sheets = ((max(1, body.pages) + (body.nup if body.nup in {1, 2, 4} else 1) - 1) // (body.nup if body.nup in {1, 2, 4} else 1)) * max(1, body.copies)
    return {"price": price, "currency": s["currency"], "total_sheets": sheets}


@app.post("/api/kiosk/upload")
async def kiosk_upload(
    request: Request,
    response: Response,
    files: list[UploadFile] = File(...),
    customer_name: str = Form("Walk-in Guest"),
    copies: int = Form(1),
    color_mode: str = Form("bw"),
    paper_size: str = Form("A4"),
    duplex: bool = Form(False),
    nup: int = Form(1),
    page_range: str = Form("all"),
    orientation: str = Form("auto"),
    note: str = Form(""),
    merge_as_pdf: bool = Form(False),
    scan_filter: str = Form("original"),
    rotations: str = Form("[]"),
    payment_choice: str = Form(""),
):
    s = db.get_settings()
    if lic.get_status().get("soft_locked"):
        raise HTTPException(status_code=402, detail="This café's trial/license has expired. Please notify the counter staff.")
    if not s.get("kiosk_enabled", True):
        raise HTTPException(status_code=503, detail="Print counter uploads are currently paused.")
    if not files:
        raise HTTPException(status_code=400, detail="Please attach at least one document.")

    ctok = _ensure_customer_token(request, response)
    max_bytes = int(s.get("max_upload_mb", 50)) * 1024 * 1024
    color_mode = "color" if color_mode == "color" else "bw"
    paper_size = paper_size.upper() if paper_size.upper() in {"A4", "A3", "LETTER", "LEGAL"} else "A4"
    nup = nup if nup in {1, 2, 4} else 1
    copies = max(1, min(100, int(copies)))
    cname = (customer_name or "Walk-in Guest").strip()[:48] or "Walk-in Guest"
    db.upsert_customer_session(ctok, cname)

    # Camera-to-PDF scan mode: merge multiple photos into one clean PDF!
    prepared: list[tuple[str, Path, int]] = []
    if merge_as_pdf and len(files) >= 1:
        img_blobs: list[bytes] = []
        for f in files:
            data = await f.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise HTTPException(status_code=413, detail=f"Image exceeds {s['max_upload_mb']} MB.")
            ok, res = validate_upload(f.filename or "scan.jpg", data[:4096])
            if not ok:
                raise HTTPException(status_code=400, detail=res)
            img_blobs.append(data)
        try:
            import json as _json
            rot_list = _json.loads(rotations) if rotations else []
            if not isinstance(rot_list, list):
                rot_list = []
        except Exception:
            rot_list = []
        try:
            pdf_bytes = file_tools.images_to_clean_pdf(
                img_blobs,
                scan_filter=scan_filter if scan_filter in {"original", "magic_color", "crisp_bw"} else "original",
                rotations=rot_list,
            )
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Could not build PDF from images: {e}")
        target = _uploads_dir() / f"scan_{uuid.uuid4().hex[:10]}.pdf"
        target.write_bytes(pdf_bytes)
        scan = await asyncio.to_thread(scan_file_for_malware, target)
        if not scan["clean"]:
            secure_delete(target)
            db.log_audit("guest", "malware_blocked", f"Blocked scan PDF ({scan['engine']}): {scan['reason']}", request.client.host if request.client else "")
            raise HTTPException(status_code=400, detail=scan["reason"])
        prepared.append((f"Scan_{datetime.datetime.now().strftime('%H%M')}.pdf", target, len(pdf_bytes)))
    else:
        for f in files:
            head = await f.read(4096)
            ok, res = validate_upload(f.filename or "", head)
            if not ok:
                raise HTTPException(status_code=400, detail=res)
            clean_name = res
            ext = Path(clean_name).suffix.lower()
            target = _uploads_dir() / f"job_{uuid.uuid4().hex[:10]}{ext}"
            total = len(head)
            try:
                with open(target, "wb") as out:
                    out.write(head)
                    while True:
                        chunk = await f.read(1024 * 1024)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > max_bytes:
                            raise HTTPException(status_code=413, detail=f"File exceeds {s['max_upload_mb']} MB.")
                        out.write(chunk)
                scan = await asyncio.to_thread(scan_file_for_malware, target)
                if not scan["clean"]:
                    secure_delete(target)
                    db.log_audit("guest", "malware_blocked", f"Blocked print upload '{clean_name}' ({scan['engine']}): {scan['reason']}", request.client.host if request.client else "")
                    raise HTTPException(status_code=400, detail=scan["reason"])
                prepared.append((clean_name, target, total))
            except Exception:
                secure_delete(target)
                raise

    created_jobs: list[dict[str, Any]] = []
    pending_encrypted: list[dict[str, str]] = []
    smart_printer = _resolve_order_printer(color_mode, paper_size, s)
    clean_range = page_range.strip() or "all"
    clean_orient = orientation if orientation in {"auto", "portrait", "landscape"} else "auto"
    clean_note = (note or "")[:200]
    _prune_pending_encrypted()

    for clean_name, target, fsize in prepared:
        if target.suffix.lower() == ".pdf":
            try:
                total_pages = print_engine.get_document_pages(target)
            except PermissionError:
                # Hold ONLY the encrypted bytes in RAM until customer enters password on phone;
                # shred temp file so abandoned locked uploads leave zero disk footprint.
                raw_enc = target.read_bytes()
                secure_delete(target)
                pending_id = secrets.token_urlsafe(12)
                with _pdf_mem_lock:
                    PENDING_ENCRYPTED_UPLOADS[pending_id] = {
                        "raw_bytes": raw_enc,
                        "filename": clean_name,
                        "file_size": fsize,
                        "customer_name": cname,
                        "customer_token": ctok,
                        "copies": copies,
                        "color_mode": color_mode,
                        "paper_size": paper_size,
                        "duplex": duplex,
                        "nup": nup,
                        "page_range": clean_range,
                        "orientation": clean_orient,
                        "note": clean_note,
                        "printer_name": smart_printer,
                        "source": "camera_scan" if merge_as_pdf else "kiosk",
                        "created_at": time.time(),
                    }
                pending_encrypted.append({"pending_id": pending_id, "filename": clean_name})
                continue
        else:
            total_pages = print_engine.get_document_pages(target)

        idxs = print_engine.parse_page_range(clean_range, total_pages)
        billable = len(idxs)
        price = calculate_price(s, billable, copies, color_mode, paper_size, duplex, nup)
        ticket = db.next_ticket_no()
        job = db.create_job({
            "id": uuid.uuid4().hex[:12],
            "ticket_no": ticket,
            "customer_name": cname,
            "customer_token": ctok,
            "filename": clean_name,
            "stored_path": str(target),
            "ext": target.suffix.lower(),
            "file_size": fsize,
            "total_pages": total_pages,
            "billable_pages": billable,
            "page_range": clean_range,
            "copies": copies,
            "color_mode": color_mode,
            "paper_size": paper_size,
            "duplex": duplex,
            "nup": nup,
            "orientation": clean_orient,
            "note": clean_note,
            "printer_name": smart_printer,
            "price": price,
            "currency": s["currency"],
            "payment_choice": payment_choice.strip().lower() if payment_choice.strip().lower() in ("cash", "upi") else "",
            "status": "awaiting_approval",
            "status_message": "Received! Waiting for counter approval.",
            "source": "camera_scan" if merge_as_pdf else "kiosk",
        })
        created_jobs.append(_public_customer_job(job))
        _notify_job(job, event="new_job")

    if pending_encrypted:
        return {
            "ok": True,
            "status": "password_required",
            "pending_id": pending_encrypted[0]["pending_id"],
            "filename": pending_encrypted[0]["filename"],
            "pending_encrypted": pending_encrypted,
            "jobs": created_jobs,
        }
    return {"ok": True, "status": "ready", "jobs": created_jobs, "pending_encrypted": []}


@app.post("/api/kiosk/unlock")
async def kiosk_unlock_pdf(body: KioskUnlockBody, request: Request):
    """Unlock a customer's encrypted PDF strictly in RAM (password never saved to disk, DB, or logs)."""
    _prune_pending_encrypted()
    ctok = request.cookies.get(CUSTOMER_COOKIE)
    with _pdf_mem_lock:
        entry = PENDING_ENCRYPTED_UPLOADS.get(body.pending_id)
    if not entry or not ctok or entry["customer_token"] != ctok:
        raise HTTPException(status_code=404, detail="Upload expired. Please re-upload your PDF.")

    pw = body.password or ""
    if not pw:
        raise HTTPException(status_code=400, detail="Please enter the PDF password.")

    try:
        info = print_engine.inspect_pdf_bytes(entry["raw_bytes"], pdf_password=pw)
    except ValueError:
        pw = ""
        raise HTTPException(status_code=401, detail="Incorrect PDF password. Please check and try again.")
    except Exception as e:
        pw = ""
        raise HTTPException(status_code=400, detail=f"Could not open PDF: {e}")

    # Valid password! Write ONLY the original ENCRYPTED bytes to disk — zero decrypted copy on disk.
    target = _uploads_dir() / f"job_{uuid.uuid4().hex[:10]}.pdf"
    target.write_bytes(entry["raw_bytes"])

    s = db.get_settings()
    total_pages = max(1, int(info["pages"]))
    idxs = print_engine.parse_page_range(entry["page_range"], total_pages)
    billable = len(idxs)
    price = calculate_price(
        s, billable, entry["copies"], entry["color_mode"], entry["paper_size"], entry["duplex"], entry["nup"]
    )
    ticket = db.next_ticket_no()
    job = db.create_job({
        "id": uuid.uuid4().hex[:12],
        "ticket_no": ticket,
        "customer_name": entry["customer_name"],
        "customer_token": ctok,
        "filename": entry["filename"],
        "stored_path": str(target),
        "ext": ".pdf",
        "file_size": entry["file_size"],
        "total_pages": total_pages,
        "billable_pages": billable,
        "page_range": entry["page_range"],
        "copies": entry["copies"],
        "color_mode": entry["color_mode"],
        "paper_size": entry["paper_size"],
        "duplex": entry["duplex"],
        "nup": entry["nup"],
        "orientation": entry["orientation"],
        "note": entry["note"],
        "printer_name": entry["printer_name"],
        "price": price,
        "currency": s["currency"],
        "status": "awaiting_approval",
        "status_message": "Unlocked in RAM · Waiting for counter approval.",
        "source": entry["source"],
    })
    with _pdf_mem_lock:
        PENDING_ENCRYPTED_UPLOADS.pop(body.pending_id, None)
        JOB_PDF_PASSWORDS[job["id"]] = pw
    pw = ""
    _notify_job(job, event="new_job")
    return {"ok": True, "status": "ready", "job": _public_customer_job(job)}


@app.post("/api/kiosk/send-locked")
async def kiosk_send_locked_pdf(body: KioskSendLockedBody, request: Request):
    """Send a password-protected PDF straight to the counter PC (still encrypted!) so Owner can download, format, or unlock & print it."""
    _prune_pending_encrypted()
    ctok = request.cookies.get(CUSTOMER_COOKIE)
    with _pdf_mem_lock:
        entry = PENDING_ENCRYPTED_UPLOADS.pop(body.pending_id, None)
    if not entry or not ctok or entry["customer_token"] != ctok:
        raise HTTPException(status_code=404, detail="Upload expired. Please re-upload your PDF.")

    target = _uploads_dir() / f"job_{uuid.uuid4().hex[:10]}.pdf"
    target.write_bytes(entry["raw_bytes"])
    s = db.get_settings()
    ticket = db.next_ticket_no()
    job = db.create_job({
        "id": uuid.uuid4().hex[:12],
        "ticket_no": ticket,
        "customer_name": entry["customer_name"],
        "customer_token": ctok,
        "filename": entry["filename"],
        "stored_path": str(target),
        "ext": ".pdf",
        "file_size": entry["file_size"],
        "total_pages": 0,
        "billable_pages": 0,
        "page_range": entry["page_range"],
        "copies": entry["copies"],
        "color_mode": entry["color_mode"],
        "paper_size": entry["paper_size"],
        "duplex": entry["duplex"],
        "nup": entry["nup"],
        "orientation": entry["orientation"],
        "note": entry["note"],
        "printer_name": entry["printer_name"],
        "price": 0.0,
        "currency": s["currency"],
        "status": "awaiting_approval",
        "status_message": "Password-protected PDF · Sent to counter for download or in-RAM print.",
        "source": entry["source"],
    })
    with _pdf_mem_lock:
        LOCKED_JOB_IDS.add(job["id"])
    _notify_job(job, event="new_job")
    pub = _public_customer_job(job)
    pub["pdf_locked"] = True
    return {"ok": True, "status": "sent_locked", "job": pub}


@app.get("/api/kiosk/my-jobs")
async def kiosk_my_jobs(request: Request):
    ctok = request.cookies.get(CUSTOMER_COOKIE)
    if not ctok:
        return {"jobs": []}
    return {"jobs": [_public_customer_job(j) for j in db.list_customer_jobs(ctok)]}


@app.delete("/api/kiosk/my-jobs/{job_id}")
async def kiosk_cancel_my_job(job_id: str, request: Request):
    """Customer can delete/shred their own uploaded file anytime (except while actively printing)."""
    ctok = request.cookies.get(CUSTOMER_COOKIE)
    job = db.get_job(job_id)
    if not job or not ctok or job["customer_token"] != ctok:
        raise HTTPException(status_code=404, detail="Order not found.")
    if job["status"] == "printing":
        raise HTTPException(status_code=400, detail="Cannot delete while actively printing.")
    p = Path(job["stored_path"])
    allowed, deleted = _safe_delete_in_dir(p, _uploads_dir(), UPLOADS_DIR)
    if not allowed:
        raise HTTPException(
            status_code=403,
            detail="Delete is only allowed for files inside the café's default uploads folder.",
        )
    _clear_job_pdf_password(job_id)
    if job["status"] == "awaiting_approval":
        updated = db.update_job(job_id, status="cancelled", status_message="Deleted & shredded by customer.", wiped=True)
    else:
        updated = db.update_job(job_id, status_message="File deleted & shredded by customer.", wiped=True)
    if updated:
        _notify_job(updated)
    return {"ok": True, "wiped": deleted or not p.exists()}


def _parse_merchant_qr_uri(raw_uri: str) -> dict[str, str]:
    """Safely parse a shop's official standee upi://pay?... URI to extract verified pa/pn/mc.
    Never reuses a stale cryptographic 'sign=' parameter on a modified amount."""
    import urllib.parse
    text = str(raw_uri or "").strip()
    if not text.lower().startswith("upi://pay"):
        return {}
    try:
        parsed = urllib.parse.urlparse(text)
        qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=False)
        out: dict[str, str] = {}
        for key in ("pa", "pn", "mc"):
            val = (qs.get(key) or [""])[0].strip()
            if val:
                out[key] = val
        if "mc" in out:
            digits = re.sub(r"\D+", "", out["mc"])
            out["mc"] = digits if len(digits) == 4 else ""
        return out
    except Exception:
        return {}


def _build_upi_links(s: dict[str, Any], amount: float, ref_id: str, service_tag: str = "Print") -> dict[str, Any]:
    """Build safe, mismatch-free NPCI UPI URI (zero fake mc=7399 or unsigned mode=02!).
    - If official Merchant Standee QR URI is provided, inherits its exact verified pa/pn/mc.
    - Only includes 'mc' when explicitly provided by the shop or parsed from their official QR.
    - Includes unique alphanumeric 'tr' for merchant accounts (reconciliation without bank declines).
    - Never attaches a stale 'sign=' to a dynamic amount URI."""
    if float(amount or 0.0) <= 0:
        return {}
    import urllib.parse
    standee = _parse_merchant_qr_uri(str(s.get("upi_merchant_qr_uri") or ""))
    upi = str(s.get("upi_id") or "").strip() or standee.get("pa", "")
    if not upi or "@" not in upi:
        return {}
    is_merchant = bool(s.get("upi_is_merchant", False)) or bool(standee.get("pa"))
    raw_pn = str(s.get("upi_payee_name") or "").strip() or standee.get("pn", "") or str(s.get("shop_name") or "TrayBeam Cafe")
    pn = re.sub(r"[^a-zA-Z0-9 ]+", "", raw_pn).strip()[:40] or "Print Shop"
    amt = f"{float(amount):.2f}"
    raw_tn = f"{service_tag} {ref_id}"
    tn = re.sub(r"[^a-zA-Z0-9 ]+", "", raw_tn).strip()[:30] or "Print Order"
    raw_mcc = re.sub(r"\D+", "", str(s.get("upi_mcc") or ""))
    mcc = raw_mcc if len(raw_mcc) == 4 else standee.get("mc", "")
    tr = ""
    parts = [
        f"pa={urllib.parse.quote(upi, safe='@._-')}",
        f"pn={urllib.parse.quote(pn)}",
    ]
    if is_merchant:
        if mcc:
            parts.append(f"mc={mcc}")
        raw_tr = f"TB{int(time.time())}{ref_id}"
        tr = re.sub(r"[^a-zA-Z0-9]+", "", raw_tr)[:25] or f"TB{int(time.time())}"
        parts.append(f"tr={urllib.parse.quote(tr)}")
    parts.extend([
        f"tn={urllib.parse.quote(tn)}",
        f"am={amt}",
        "cu=INR",
    ])
    query = "&".join(parts)
    return {
        "upi_id": upi,
        "payee_name": pn,
        "mcc": mcc,
        "amount": amt,
        "txn_ref": tr,
        "is_merchant": is_merchant,
        "qr_string": f"upi://pay?{query}",
        "apps": [
            {"id": "gpay", "label": f"GPay ₹{amt}", "uri": f"tez://upi/pay?{query}"},
            {"id": "phonepe", "label": f"PhonePe ₹{amt}", "uri": f"phonepe://pay?{query}"},
            {"id": "paytm", "label": f"Paytm ₹{amt}", "uri": f"paytmmp://pay?{query}"},
            {"id": "other", "label": "Any UPI App", "uri": f"upi://pay?{query}"},
        ],
    }


def _build_upi_uri(s: dict[str, Any], job: dict[str, Any]) -> str:
    links = _build_upi_links(s, float(job.get("price") or 0.0), str(job.get("ticket_no", "")), "Print")
    return str(links.get("qr_string") or "")


def _notify_quick_collect(item: dict[str, Any], event: str = "quick_collect_update") -> None:
    if _main_loop and _main_loop.is_running():
        asyncio.run_coroutine_threadsafe(hub.broadcast_counter(event, item), _main_loop)
        ctok = str(item.get("customer_token") or "")
        if ctok:
            asyncio.run_coroutine_threadsafe(hub.send_customer(ctok, event, item), _main_loop)
    _notify_gui(event, item)


@app.get("/api/kiosk/upi-qr")
async def kiosk_upi_qr(
    amount: float = Query(..., gt=0, le=500000),
    ref: str = Query("ORDER"),
    tag: str = Query("Print"),
):
    s = db.get_settings()
    links = _build_upi_links(s, amount, ref[:16], tag[:16])
    if not links:
        raise HTTPException(status_code=400, detail="Merchant UPI ID is not configured yet.")
    png = _make_qr_png(links["qr_string"])
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.get("/api/kiosk/my-jobs/{job_id}/upi-qr")
async def kiosk_job_upi_qr(job_id: str, request: Request):
    """Anti-fraud DB-locked UPI QR: reads exact price & owner VPA strictly from server DB."""
    ctok = request.cookies.get(CUSTOMER_COOKIE)
    job = db.get_job(job_id)
    if not job or not ctok or job["customer_token"] != ctok:
        raise HTTPException(status_code=404, detail="Order not found.")
    s = db.get_settings()
    links = _build_upi_links(s, float(job.get("price") or 0.0), str(job.get("ticket_no", "")), "Print")
    if not links:
        raise HTTPException(status_code=400, detail="Merchant UPI ID is not configured yet.")
    png = _make_qr_png(links["qr_string"])
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.get("/api/kiosk/quick-collect/{qc_id}/upi-qr")
async def kiosk_qc_upi_qr(qc_id: str, request: Request):
    """Anti-fraud DB-locked Quick Collect UPI QR: amount & VPA strictly from server DB."""
    ctok = request.cookies.get(CUSTOMER_COOKIE) or ""
    item = db.get_quick_collect(qc_id)
    if not item or not ctok or item["customer_token"] != ctok:
        raise HTTPException(status_code=404, detail="Payment request not found.")
    s = db.get_settings()
    links = _build_upi_links(s, float(item.get("amount") or 0.0), f"QC{item['receipt_no']}", str(item.get("service_tag") or "Service"))
    if not links:
        raise HTTPException(status_code=400, detail="Merchant UPI ID is not configured yet.")
    png = _make_qr_png(links["qr_string"])
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.post("/api/kiosk/my-jobs/{job_id}/payment-choice")
async def kiosk_set_payment_choice(job_id: str, body: PaymentChoiceBody, request: Request):
    ctok = request.cookies.get(CUSTOMER_COOKIE)
    job = db.get_job(job_id)
    if not job or not ctok or job["customer_token"] != ctok:
        raise HTTPException(status_code=404, detail="Order not found.")
    if job["paid"]:
        raise HTTPException(status_code=400, detail="Order is already marked paid.")
    ch = str(body.choice or "").strip().lower()
    if ch not in ("cash", "upi"):
        raise HTTPException(status_code=400, detail="Choose 'cash' or 'upi'.")
    updated = db.update_job(job_id, payment_choice=ch, payment_claimed=False)
    if updated:
        _notify_job(updated)
    return {"ok": True, "job": _public_customer_job(updated) if updated else None}


@app.post("/api/kiosk/my-jobs/{job_id}/claim-paid")
async def kiosk_claim_job_paid(job_id: str, request: Request):
    ctok = request.cookies.get(CUSTOMER_COOKIE)
    job = db.get_job(job_id)
    if not job or not ctok or job["customer_token"] != ctok:
        raise HTTPException(status_code=404, detail="Order not found.")
    if job["paid"]:
        return {"ok": True, "already_paid": True}
    updated = db.update_job(job_id, payment_choice="upi", payment_claimed=True, payment_claimed_at=time.time())
    if updated:
        _notify_job(updated)
    return {"ok": True, "job": db.public_job(updated) if updated else None}


@app.get("/api/kiosk/quick-collect")
async def kiosk_quick_collect_list(request: Request):
    ctok = request.cookies.get(CUSTOMER_COOKIE) or ""
    items = db.list_customer_quick_collects(ctok)
    return {"items": items}


class KioskPayCounterBody(BaseModel):
    amount: float
    service_tag: str = "Pay to Counter"
    note: str = ""
    payment_method: str = "upi"  # "upi" | "cash"


@app.post("/api/kiosk/pay-counter")
async def kiosk_pay_counter(body: KioskPayCounterBody, request: Request, response: Response):
    """Customer-initiated Pay to Counter (no file upload required). Always uses owner DB UPI ID!"""
    ctok = _ensure_customer_token(request, response)
    sess = db.get_customer_session(ctok) or {}
    s = db.get_settings()
    amt = round(float(body.amount or 0.0), 2)
    if amt <= 0 or amt > 500000:
        raise HTTPException(status_code=400, detail="Enter a valid amount between ₹1 and ₹5,00,000.")
    cname = str(sess.get("customer_name") or "Walk-In Customer")[:48]
    tag = (body.service_tag or "Pay to Counter").strip()[:32] or "Pay to Counter"
    note = (body.note or "").strip()[:120]
    mode = "cash" if str(body.payment_method or "").lower() == "cash" else "upi"
    item = db.create_quick_collect(
        {
            "id": uuid.uuid4().hex[:12],
            "receipt_no": db.next_qc_no(),
            "customer_token": ctok,
            "customer_name": cname,
            "service_tag": tag,
            "amount": amt,
            "currency": str(s.get("currency") or "₹"),
            "note": f"[Cash] {note}".strip() if mode == "cash" else note,
        }
    )
    if mode == "upi":
        links = _build_upi_links(s, amt, f"QC{item['receipt_no']}", tag)
        if not links:
            raise HTTPException(status_code=400, detail="Counter UPI ID is not configured yet.")
    else:
        links = {}
    db.log_audit("guest", "kiosk_pay_counter", f"Customer {cname} started {mode.upper()} QC #{item['receipt_no']} {item['currency']}{amt:.2f} ({tag})", request.client.host if request.client else "")
    _notify_quick_collect(item)
    return {"ok": True, "item": item, "mode": mode, "upi": links}


@app.post("/api/kiosk/quick-collect/{qc_id}/claim-paid")
async def kiosk_quick_collect_claim(qc_id: str, request: Request):
    ctok = request.cookies.get(CUSTOMER_COOKIE) or ""
    item = db.get_quick_collect(qc_id)
    if not item or not ctok or item["customer_token"] != ctok:
        raise HTTPException(status_code=404, detail="Payment request not found.")
    if item["paid"]:
        return {"ok": True, "already_paid": True}
    updated = db.update_quick_collect(qc_id, payment_claimed=True)
    if updated:
        _notify_quick_collect(updated)
    return {"ok": True, "item": updated}


def _render_receipt_html(job: dict[str, Any], s: dict[str, Any]) -> str:
    import base64
    dt = datetime.datetime.fromtimestamp(job["created_at"]).strftime("%Y-%m-%d %H:%M")
    pm = str(job.get("payment_method") or "").strip().upper()
    status_label = (f"PAID ({pm})" if pm else "PAID") if job["paid"] else "UNPAID"
    upi_block = ""
    if not job["paid"]:
        uri = _build_upi_uri(s, job)
        if uri:
            try:
                qr_b64 = base64.b64encode(_make_qr_png(uri)).decode("ascii")
                upi_block = (
                    f"<div style='text-align:center;margin-top:12px;padding-top:10px;border-top:1px dashed #999'>"
                    f"<div style='font-size:11px;font-weight:800;margin-bottom:6px'>SCAN TO PAY EXACT {html.escape(job['currency'])}{job['price']:.2f} (UPI)</div>"
                    f"<img src='data:image/png;base64,{qr_b64}' style='width:140px;height:140px;border:1px solid #222;padding:4px;background:#fff' />"
                    f"<div style='font-size:10px;color:#555;margin-top:4px'>{html.escape(str(s.get('upi_id') or ''))}</div>"
                    f"</div>"
                )
            except Exception:
                pass
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Receipt #{job['ticket_no']}</title>
<style>
body{{font-family:ui-monospace,Consolas,monospace;background:#f4f1ea;color:#111;padding:18px;display:flex;justify-content:center}}
.r{{width:340px;background:#fff;border:1px solid #222;padding:22px}}
h1{{margin:0 0 4px;font-size:18px;text-align:center}}
.sub{{text-align:center;font-size:11px;color:#555;margin-bottom:14px}}
.tk{{text-align:center;font-size:28px;font-weight:900;border:2px dashed #FF4D1C;padding:8px;margin:10px 0;color:#FF4D1C}}
.row{{display:flex;justify-content:space-between;font-size:12px;padding:5px 0;border-bottom:1px dotted #ccc}}
.tot{{font-size:16px;font-weight:900;border-top:2px solid #111;border-bottom:none;padding-top:10px;margin-top:6px}}
.foot{{text-align:center;font-size:11px;color:#555;margin-top:14px}}
.pbtn{{width:100%;padding:10px;background:#111;color:#fff;border:none;cursor:pointer;margin-top:14px;font-weight:700}}
@media print{{.pbtn{{display:none}}body{{background:#fff;padding:0}}.r{{border:none}}}}
</style></head><body><div class="r">
<h1>{html.escape(s['shop_name'])}</h1>
<div class="sub">{dt}</div>
<div class="tk">#{job['ticket_no']}</div>
<div class="row"><span>Customer</span><strong>{html.escape(job['customer_name'])}</strong></div>
<div class="row"><span>File</span><strong>{html.escape(job['filename'][:22])}</strong></div>
<div class="row"><span>Pages / Range</span><span>{job['billable_pages']} ({html.escape(job['page_range'])})</span></div>
<div class="row"><span>Copies / N-Up</span><span>{job['copies']}× · {job['nup']}-up</span></div>
<div class="row"><span>Mode / Size</span><span>{'Color' if job['color_mode']=='color' else 'B&W'} · {job['paper_size']}</span></div>
<div class="row"><span>Duplex</span><span>{'Double-Sided' if job['duplex'] else 'Single'}</span></div>
<div class="row"><span>Status</span><span>{job['status'].replace('_',' ').upper()} · {status_label}</span></div>
<div class="row tot"><span>TOTAL</span><span>{html.escape(job['currency'])}{job['price']:.2f}</span></div>
{upi_block}
<div class="foot">{html.escape(s.get('receipt_footer','Thank you!'))}</div>
<button class="pbtn" onclick="window.print()">Print Receipt</button>
</div></body></html>"""


@app.get("/api/kiosk/receipt/{job_id}", response_class=HTMLResponse)
async def kiosk_receipt(job_id: str, request: Request):
    ctok = request.cookies.get(CUSTOMER_COOKIE)
    job = db.get_job(job_id)
    if not job or not ctok or job["customer_token"] != ctok:
        raise HTTPException(status_code=404, detail="Receipt not found.")
    return HTMLResponse(_render_receipt_html(job, db.get_settings()))


# ============================================================
# Two-Way Café <-> Customer File Dropzone (Isolated per Customer!)
# Café -> Customer files are ALWAYS manual download (attachment), NEVER auto-saved.
# ============================================================

@app.get("/api/kiosk/exchange")
async def kiosk_exchange_list(request: Request, response: Response):
    ctok = _ensure_customer_token(request, response)
    items = db.list_exchange_for_customer(ctok)
    return {"files": [db.public_exchange_file(x, include_token=False) for x in items]}


@app.post("/api/kiosk/exchange/upload")
async def kiosk_exchange_upload(
    request: Request,
    response: Response,
    files: list[UploadFile] = File(...),
    customer_name: str = Form("Walk-in Guest"),
    note: str = Form(""),
):
    s = db.get_settings()
    if lic.get_status().get("soft_locked"):
        raise HTTPException(status_code=402, detail="This café's trial/license has expired. Please notify the counter staff.")
    if not s.get("kiosk_enabled", True):
        raise HTTPException(status_code=503, detail="Counter file exchange is currently paused.")
    ctok = _ensure_customer_token(request, response)
    cname = (customer_name or "Walk-in Guest").strip()[:48] or "Walk-in Guest"
    db.upsert_customer_session(ctok, cname)
    max_bytes = int(s.get("max_upload_mb", 50)) * 1024 * 1024
    created: list[dict[str, Any]] = []
    for f in files:
        head = await f.read(4096)
        ok, res = validate_upload(f.filename or "", head)
        if not ok:
            raise HTTPException(status_code=400, detail=res)
        clean_name = res
        ext = Path(clean_name).suffix.lower()
        target = _exchange_dir() / f"ex_{uuid.uuid4().hex[:12]}{ext}"
        total = len(head)
        try:
            with open(target, "wb") as out:
                out.write(head)
                while True:
                    chunk = await f.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise HTTPException(status_code=413, detail=f"File exceeds {s['max_upload_mb']} MB.")
                    out.write(chunk)
        except Exception:
            secure_delete(target)
            raise
        scan = await asyncio.to_thread(scan_file_for_malware, target)
        if not scan["clean"]:
            secure_delete(target)
            db.log_audit("guest", "malware_blocked", f"Blocked Drop Zone upload '{clean_name}' ({scan['engine']}): {scan['reason']}", request.client.host if request.client else "")
            raise HTTPException(status_code=400, detail=scan["reason"])
        item = db.create_exchange_file({
            "id": uuid.uuid4().hex[:12],
            "customer_token": ctok,
            "customer_name": cname,
            "direction": "to_cafe",
            "filename": clean_name,
            "stored_path": str(target),
            "ext": ext,
            "file_size": total,
            "note": (note or "")[:200],
        })
        created.append(db.public_exchange_file(item, include_token=False))
        _notify_exchange(item, event="exchange_update")
    return {"ok": True, "files": created}


@app.get("/api/kiosk/exchange/download/{file_id}")
async def kiosk_exchange_download(file_id: str, request: Request):
    """Manual download ONLY (Content-Disposition: attachment) strictly for the owning customer."""
    ctok = request.cookies.get(CUSTOMER_COOKIE)
    item = db.get_exchange_file(file_id)
    if not item or not ctok or item["customer_token"] != ctok or item["wiped"]:
        raise HTTPException(status_code=404, detail="File not found or already deleted.")
    path = Path(item["stored_path"])
    if not path.is_file():
        raise HTTPException(status_code=404, detail="File no longer available.")
    return FileResponse(
        path,
        filename=item["filename"],
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{sanitize_filename(item["filename"])}"', "Cache-Control": "no-store"},
    )


@app.delete("/api/kiosk/exchange/{file_id}")
async def kiosk_exchange_delete(file_id: str, request: Request):
    """Tight Customer Rule: Customer may ONLY delete files THEY sent (to_cafe), NEVER files sent by the café (to_customer)!"""
    ctok = request.cookies.get(CUSTOMER_COOKIE)
    item = db.get_exchange_file(file_id)
    if not item or not ctok or item["customer_token"] != ctok:
        raise HTTPException(status_code=404, detail="File not found.")
    if item["direction"] != "to_cafe":
        raise HTTPException(
            status_code=403,
            detail="You can only delete files you sent. Files sent by the counter can only be managed by the café.",
        )
    allowed, _deleted = _safe_delete_in_dir(Path(item["stored_path"]), _exchange_dir(), EXCHANGE_DIR)
    if not allowed:
        raise HTTPException(
            status_code=403,
            detail="Delete is only allowed for files inside the café's default dropzone folder.",
        )
    updated = db.mark_exchange_wiped(file_id)
    if updated:
        _notify_exchange(updated, event="exchange_update")
    return {"ok": True}


@app.get("/api/counter/exchange")
async def counter_exchange_list(_sess: dict = Depends(require_counter)):
    files = [db.public_exchange_file(x, include_token=True) for x in db.list_exchange_all()]
    customers = db.list_recent_customers(40)
    return {"files": files, "customers": customers}


@app.post("/api/counter/exchange/send")
async def counter_exchange_send(
    files: list[UploadFile] = File(...),
    customer_token: str = Form(...),
    note: str = Form(""),
    sess: dict = Depends(require_counter),
):
    """Send 1+ files from Café counter to ONE specific customer (manual download only on customer phone!)."""
    ctok = (customer_token or "").strip()
    cust = db.get_customer_session(ctok)
    if not cust:
        raise HTTPException(status_code=404, detail="Customer session not found. Ask them to open the Kiosk QR first.")
    max_bytes = int(db.get_settings().get("max_upload_mb", 50)) * 1024 * 1024
    sent: list[dict[str, Any]] = []
    for f in files:
        head = await f.read(4096)
        ok, res = validate_upload(f.filename or "", head)
        if not ok:
            raise HTTPException(status_code=400, detail=res)
        clean_name = res
        ext = Path(clean_name).suffix.lower()
        target = _exchange_dir() / f"to_cust_{uuid.uuid4().hex[:12]}{ext}"
        total = len(head)
        try:
            with open(target, "wb") as out:
                out.write(head)
                while True:
                    chunk = await f.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise HTTPException(status_code=413, detail=f"File exceeds {max_bytes // (1024 * 1024)} MB.")
                    out.write(chunk)
        except Exception:
            secure_delete(target)
            raise
        scan = await asyncio.to_thread(scan_file_for_malware, target)
        if not scan["clean"]:
            secure_delete(target)
            db.log_audit(_actor_label(sess), "malware_blocked", f"Blocked counter->customer file '{clean_name}' ({scan['engine']}): {scan['reason']}")
            raise HTTPException(status_code=400, detail=scan["reason"])
        item = db.create_exchange_file({
            "id": uuid.uuid4().hex[:12],
            "customer_token": ctok,
            "customer_name": cust["customer_name"],
            "direction": "to_customer",
            "filename": clean_name,
            "stored_path": str(target),
            "ext": ext,
            "file_size": total,
            "note": (note or "")[:200],
        })
        sent.append(db.public_exchange_file(item, include_token=True))
        _notify_exchange(item, event="exchange_update")
    db.log_audit(_actor_label(sess), "exchange_sent_to_customer", f"Sent {len(sent)} file(s) to {cust['customer_name']}")
    return {"ok": True, "files": sent}


def _serve_file_preserving_lock(path: Path, filename: str, source_type: str, item_id: str) -> Response:
    """Serve file for download; if a PDF was unlocked in RAM inside the app, ensure the download stays AES-256 locked with that same password."""
    safe_name = sanitize_filename(filename)
    pw = _get_pdf_pw(source_type, item_id)
    if pw and path.suffix.lower() == ".pdf":
        try:
            import fitz as _fitz
            doc = _fitz.open(str(path))
            is_enc = bool(doc.needs_pass or doc.is_encrypted)
            doc.close()
            if not is_enc:
                enc_bytes = file_tools.encrypt_pdf(path, pw)
                return Response(
                    content=enc_bytes,
                    media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{safe_name}"', "Cache-Control": "no-store"},
                )
        except Exception:
            pass
    return FileResponse(
        path,
        filename=filename,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}"', "Cache-Control": "no-store"},
    )


@app.get("/api/counter/exchange/download/{file_id}")
async def counter_exchange_download(file_id: str, _sess: dict = Depends(require_counter)):
    item = db.get_exchange_file(file_id)
    if not item or item["wiped"]:
        raise HTTPException(status_code=404, detail="File not found.")
    path = Path(item["stored_path"])
    if not path.is_file():
        raise HTTPException(status_code=404, detail="File missing or deleted.")
    return _serve_file_preserving_lock(path, item["filename"], "exchange", file_id)


@app.delete("/api/counter/exchange/{file_id}")
async def counter_exchange_delete(file_id: str, _sess: dict = Depends(require_counter)):
    item = db.get_exchange_file(file_id)
    if not item:
        raise HTTPException(status_code=404, detail="File not found.")
    allowed, _deleted = _safe_delete_in_dir(Path(item["stored_path"]), _exchange_dir(), EXCHANGE_DIR)
    if not allowed:
        raise HTTPException(
            status_code=403,
            detail="Delete is only allowed for files inside the café's default dropzone folder.",
        )
    updated = db.mark_exchange_wiped(file_id)
    if updated:
        _notify_exchange(updated, event="exchange_update")
    return {"ok": True}


@app.post("/api/counter/exchange/{file_id}/to-print")
async def counter_exchange_to_print(file_id: str, sess: dict = Depends(require_counter)):
    """Optional 1-click shortcut: copy an exchange file into the Print Approval queue."""
    item = db.get_exchange_file(file_id)
    if not item or item["wiped"]:
        raise HTTPException(status_code=404, detail="Exchange file not found.")
    src = Path(item["stored_path"])
    if not src.is_file():
        raise HTTPException(status_code=404, detail="File missing.")
    dst = _uploads_dir() / f"job_{uuid.uuid4().hex[:10]}{item['ext']}"
    dst.write_bytes(src.read_bytes())
    pdf_locked = False
    try:
        total_pages = print_engine.get_document_pages(dst)
    except PermissionError:
        # Keep encrypted PDF intact so Owner can download it, format/color-grade, OR unlock & print!
        total_pages = 0
        pdf_locked = True
    s = db.get_settings()
    price = 0.0 if pdf_locked else calculate_price(s, total_pages, 1, "bw", "A4", False, 1)
    job = db.create_job({
        "id": uuid.uuid4().hex[:12],
        "ticket_no": db.next_ticket_no(),
        "customer_name": item["customer_name"],
        "customer_token": item["customer_token"],
        "filename": item["filename"],
        "stored_path": str(dst),
        "ext": item["ext"],
        "file_size": item["file_size"],
        "total_pages": total_pages,
        "billable_pages": total_pages,
        "page_range": "all",
        "copies": 1,
        "color_mode": "bw",
        "paper_size": "A4",
        "duplex": False,
        "nup": 1,
        "orientation": "auto",
        "note": item.get("note", ""),
        "printer_name": _resolve_order_printer("bw", "A4", s),
        "price": price,
        "currency": s["currency"],
        "status": "awaiting_approval",
        "status_message": (
            "Password-protected PDF · Download or enter password to print."
            if pdf_locked
            else "Moved from File Dropzone to Print Queue."
        ),
        "source": "exchange",
    })
    if pdf_locked:
        with _pdf_mem_lock:
            LOCKED_JOB_IDS.add(job["id"])
    _notify_job(job, event="new_job")
    db.log_audit(_actor_label(sess), "exchange_to_print", f"Moved {item['filename']} to Ticket #{job['ticket_no']}")
    pub = db.public_job(job)
    pub["pdf_locked"] = pdf_locked
    return {"ok": True, "job": pub}


# ============================================================
# Phase 1 Smart Dropzone Tools (Combine / Merge / Split / Compress / Print All)
# ============================================================

def _get_exchange_item_path(file_id: str) -> tuple[dict[str, Any], Path]:
    item = db.get_exchange_file(file_id)
    if not item or item["wiped"]:
        raise HTTPException(status_code=404, detail=f"Exchange file '{file_id}' not found.")
    p = Path(item["stored_path"])
    if not p.is_file():
        raise HTTPException(status_code=404, detail=f"'{item['filename']}' is missing on disk.")
    return item, p


@app.post("/api/counter/exchange/combine-pdf")
async def counter_exchange_combine_pdf(body: ExchangeCombineBody, sess: dict = Depends(require_counter)):
    if not body.file_ids:
        raise HTTPException(status_code=400, detail="Select at least 1 image to combine.")
    pairs = [_get_exchange_item_path(fid) for fid in body.file_ids[:60]]
    img_paths = [p for it, p in pairs if it["ext"].lower() in file_tools.IMAGE_EXTS]
    if len(img_paths) != len(pairs):
        raise HTTPException(status_code=400, detail="All selected items must be images (JPG/PNG/WEBP/BMP).")
    try:
        pdf_bytes = file_tools.combine_images_to_pdf(img_paths)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Could not combine images: {e}")
    first = pairs[0][0]
    raw_name = (body.output_name.strip() or f"Combined_{len(img_paths)}p_{datetime.datetime.now().strftime('%H%M')}.pdf")
    if not raw_name.lower().endswith(".pdf"):
        raw_name += ".pdf"
    clean_name = sanitize_filename(raw_name)
    target = _exchange_dir() / f"comb_{uuid.uuid4().hex[:10]}.pdf"
    target.write_bytes(pdf_bytes)
    new_item = db.create_exchange_file({
        "id": uuid.uuid4().hex[:12],
        "customer_token": first["customer_token"],
        "customer_name": first["customer_name"],
        "direction": "to_cafe",
        "filename": clean_name,
        "stored_path": str(target),
        "ext": ".pdf",
        "file_size": len(pdf_bytes),
        "note": f"Combined from {len(img_paths)} image(s)",
    })
    _notify_exchange(new_item, event="exchange_update")
    db.log_audit(_actor_label(sess), "exchange_combine_pdf", f"Combined {len(img_paths)} images -> {clean_name}")
    return {"ok": True, "file": db.public_exchange_file(new_item, include_token=True)}


@app.post("/api/counter/exchange/merge-pdfs")
async def counter_exchange_merge_pdfs(body: ExchangeCombineBody, sess: dict = Depends(require_counter)):
    if len(body.file_ids) < 2:
        raise HTTPException(status_code=400, detail="Select at least 2 PDF files to merge.")
    pairs = [_get_exchange_item_path(fid) for fid in body.file_ids[:40]]
    pdf_paths = [p for it, p in pairs if it["ext"].lower() == ".pdf"]
    if len(pdf_paths) != len(pairs):
        raise HTTPException(status_code=400, detail="All selected items must be PDF files.")
    try:
        merged = file_tools.merge_pdfs(pdf_paths)
    except PermissionError as e:
        raise HTTPException(status_code=423, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Could not merge PDFs: {e}")
    first = pairs[0][0]
    raw_name = (body.output_name.strip() or f"Merged_{len(pdf_paths)}files_{datetime.datetime.now().strftime('%H%M')}.pdf")
    if not raw_name.lower().endswith(".pdf"):
        raw_name += ".pdf"
    clean_name = sanitize_filename(raw_name)
    target = _exchange_dir() / f"mrg_{uuid.uuid4().hex[:10]}.pdf"
    target.write_bytes(merged)
    new_item = db.create_exchange_file({
        "id": uuid.uuid4().hex[:12],
        "customer_token": first["customer_token"],
        "customer_name": first["customer_name"],
        "direction": "to_cafe",
        "filename": clean_name,
        "stored_path": str(target),
        "ext": ".pdf",
        "file_size": len(merged),
        "note": f"Merged {len(pdf_paths)} PDFs",
    })
    _notify_exchange(new_item, event="exchange_update")
    db.log_audit(_actor_label(sess), "exchange_merge_pdfs", f"Merged {len(pdf_paths)} PDFs -> {clean_name}")
    return {"ok": True, "file": db.public_exchange_file(new_item, include_token=True)}


@app.post("/api/counter/exchange/split-pdf")
async def counter_exchange_split_pdf(body: ExchangeSplitBody, sess: dict = Depends(require_counter)):
    item, path = _get_exchange_item_path(body.file_id)
    if item["ext"].lower() != ".pdf":
        raise HTTPException(status_code=400, detail="Only PDF files can be split/extracted.")
    try:
        out_bytes, count = file_tools.split_extract_pdf(path, body.page_range)
    except PermissionError:
        raise HTTPException(status_code=423, detail="This PDF is password-protected. Download & unlock it first.")
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Could not split PDF: {e}")
    stem = Path(item["filename"]).stem
    raw_name = body.output_name.strip() or f"{stem}_pages_{body.page_range.replace(',', '_').replace(' ', '')}.pdf"
    if not raw_name.lower().endswith(".pdf"):
        raw_name += ".pdf"
    clean_name = sanitize_filename(raw_name)
    target = _exchange_dir() / f"spl_{uuid.uuid4().hex[:10]}.pdf"
    target.write_bytes(out_bytes)
    new_item = db.create_exchange_file({
        "id": uuid.uuid4().hex[:12],
        "customer_token": item["customer_token"],
        "customer_name": item["customer_name"],
        "direction": "to_cafe",
        "filename": clean_name,
        "stored_path": str(target),
        "ext": ".pdf",
        "file_size": len(out_bytes),
        "note": f"Extracted {count} page(s): {body.page_range}",
    })
    _notify_exchange(new_item, event="exchange_update")
    db.log_audit(_actor_label(sess), "exchange_split_pdf", f"Extracted {count} page(s) -> {clean_name}")
    return {"ok": True, "pages": count, "file": db.public_exchange_file(new_item, include_token=True)}


@app.post("/api/counter/exchange/compress")
async def counter_exchange_compress(body: ExchangeCompressBody, sess: dict = Depends(require_counter)):
    """Universal Image/PDF Compressor supporting High/Balanced/Small OR exact CSC target KB (20/50/100/200 KB)."""
    item, path = _get_exchange_item_path(body.file_id)
    ext = item["ext"].lower()
    raw = path.read_bytes()
    try:
        if ext in file_tools.IMAGE_EXTS:
            out_bytes, meta = file_tools.compress_image_bytes(raw, preset=body.preset, target_kb=body.target_kb)
            out_ext = ".jpg"
        elif ext == ".pdf":
            out_bytes, meta = file_tools.compress_pdf_bytes(raw, preset=body.preset, target_kb=body.target_kb)
            out_ext = ".pdf"
        else:
            raise HTTPException(status_code=400, detail="Compression supports images (JPG/PNG/WEBP/BMP) and PDFs only.")
    except PermissionError:
        raise HTTPException(status_code=423, detail="This PDF is password-protected. Download & unlock it first.")
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Compression failed: {e}")

    stem = Path(item["filename"]).stem
    tag = f"{body.target_kb}kb" if (body.target_kb and body.target_kb > 0) else body.preset
    clean_name = sanitize_filename(f"{stem}_{tag}{out_ext}")
    target = _exchange_dir() / f"cmp_{uuid.uuid4().hex[:10]}{out_ext}"
    target.write_bytes(out_bytes)
    kb_out = round(len(out_bytes) / 1024, 1)
    new_item = db.create_exchange_file({
        "id": uuid.uuid4().hex[:12],
        "customer_token": item["customer_token"],
        "customer_name": item["customer_name"],
        "direction": "to_cafe",
        "filename": clean_name,
        "stored_path": str(target),
        "ext": out_ext,
        "file_size": len(out_bytes),
        "note": f"Compressed ({tag}) → {kb_out} KB",
    })
    _notify_exchange(new_item, event="exchange_update")
    db.log_audit(_actor_label(sess), "exchange_compress", f"{item['filename']} -> {clean_name} ({kb_out} KB)")
    return {"ok": True, "meta": meta, "file": db.public_exchange_file(new_item, include_token=True)}


@app.post("/api/counter/exchange/print-all")
async def counter_exchange_print_all(body: ExchangePrintAllBody, sess: dict = Depends(require_counter)):
    """Queue multiple selected exchange files into the Print Approval Queue in exact order."""
    if not body.file_ids:
        raise HTTPException(status_code=400, detail="Select at least 1 file.")
    queued = []
    for fid in body.file_ids[:30]:
        res = await counter_exchange_to_print(fid, sess)
        queued.append(res["job"])
    return {"ok": True, "count": len(queued), "jobs": queued}


# ============================================================
# Phase 3 Unified Edit / Prep File APIs (Jobs & Exchange!)
# Rotate, Delete Page, Magic Color / Crisp B&W Filter, Sign & Stamp,
# Target-KB Compress, and Local Offline Text Extract / OCR
# ============================================================

def _resolve_prep_item(source_type: str, item_id: str) -> tuple[dict[str, Any], Path, str]:
    st = (source_type or "").lower().strip()
    if st == "job":
        obj = db.get_job(item_id)
        if not obj or obj["wiped"]:
            raise HTTPException(status_code=404, detail="Order not found or already wiped.")
        p = Path(obj["stored_path"])
        if not p.is_file():
            raise HTTPException(status_code=404, detail="Order file missing on disk.")
        return obj, p, "job"
    if st == "exchange":
        obj = db.get_exchange_file(item_id)
        if not obj or obj["wiped"]:
            raise HTTPException(status_code=404, detail="Exchange file not found or already wiped.")
        p = Path(obj["stored_path"])
        if not p.is_file():
            raise HTTPException(status_code=404, detail="Exchange file missing on disk.")
        return obj, p, "exchange"
    if st == "dropzone":
        dz = _dropzone_dir()
        safe = sanitize_filename(item_id)
        p = (dz / safe).resolve()
        if not p.is_file() or dz.resolve() not in p.parents:
            raise HTTPException(status_code=404, detail="Workbench file not found.")
        return {"id": p.name, "filename": p.name, "ext": p.suffix.lower(), "stored_path": str(p)}, p, "dropzone"
    raise HTTPException(status_code=400, detail="source_type must be 'job', 'exchange', or 'dropzone'.")


def _sync_after_prep_edit(st: str, obj: dict[str, Any], p: Path, new_pages: int | None = None) -> None:
    sz = p.stat().st_size if p.is_file() else 0
    if st == "job":
        updates: dict[str, Any] = {}
        if new_pages is not None and new_pages > 0:
            s = db.get_settings()
            updates["billable_pages"] = new_pages
            updates["price"] = calculate_price(s, new_pages, obj["copies"], obj["color_mode"], obj["paper_size"], obj["duplex"], obj["nup"])
        u = db.update_job(obj["id"], **updates) if updates else db.get_job(obj["id"])
        if u:
            _notify_job(u)
    elif st == "exchange":
        with db._lock, db._conn() as conn:
            conn.execute("UPDATE exchange_files SET file_size = ? WHERE id = ?", (sz, obj["id"]))
            conn.commit()
        ref = db.get_exchange_file(obj["id"])
        if ref:
            _notify_exchange(ref, event="exchange_update")
    # 'dropzone' standalone files live directly in DROPZONE_DIR; size updates automatically on refresh.


@app.get("/api/counter/exchange/{file_id}/preview")
async def counter_exchange_preview(file_id: str, page: int = 0, _sess: dict = Depends(require_counter)):
    item = db.get_exchange_file(file_id)
    if not item or item["wiped"]:
        raise HTTPException(status_code=404, detail="Exchange file not found.")
    p = Path(item["stored_path"])
    if not p.is_file():
        return Response(content=print_engine._fallback_preview(p, "File missing"), media_type="image/png")
    png = print_engine.render_preview_png(p, page_index=page, max_width=640)
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.post("/api/counter/prep/info")
async def counter_prep_info(body: PrepOcrBody, _sess: dict = Depends(require_counter)):
    obj, p, st = _resolve_prep_item(body.source_type, body.item_id)
    # Update RAM password cache on unlock so View, Edit, Crop, Sign & Print stay unlocked in RAM
    # while keeping disk file encrypted!
    pw = _get_pdf_pw(st, obj["id"], body.pdf_password)
    if body.pdf_password:
        _set_pdf_pw(st, obj["id"], body.pdf_password)
    try:
        pages = print_engine.get_document_pages(p, pdf_password=pw)
    except PermissionError:
        pages = 0
    ocr_st = file_tools.ocr_engine_status()
    return {
        "ok": True,
        "source_type": st,
        "item_id": obj["id"],
        "filename": obj["filename"],
        "ext": obj["ext"].lower(),
        "size_bytes": p.stat().st_size,
        "pages": pages,
        "has_original": file_tools.orig_backup_path(p).is_file(),
        "ocr_available": ocr_st["ocr_ready"],
        "ocr_status": ocr_st,
    }


@app.post("/api/counter/prep/rotate")
async def counter_prep_rotate(body: PrepRotateBody, sess: dict = Depends(require_counter)):
    obj, p, st = _resolve_prep_item(body.source_type, body.item_id)
    ext = obj["ext"].lower()
    deg = int(body.degrees) % 360 or 90
    # Update RAM password cache on unlock so View, Edit, Crop, Sign & Print stay unlocked in RAM
    # while keeping disk file encrypted!
    pw = _get_pdf_pw(st, obj["id"], body.pdf_password)
    if body.pdf_password:
        _set_pdf_pw(st, obj["id"], body.pdf_password)
    try:
        if ext == ".pdf":
            new_bytes = file_tools.rotate_pdf_page(p, body.page_index, deg, pdf_password=pw)
            p.write_bytes(new_bytes)
        elif ext in file_tools.IMAGE_EXTS:
            from PIL import Image as _Im, ImageOps as _Io
            with _Im.open(p) as im:
                fixed = _Io.exif_transpose(im).convert("RGB").rotate(-deg, expand=True)
                fmt = "PNG" if ext == ".png" else "JPEG"
                fixed.save(p, format=fmt, quality=92)
        else:
            raise HTTPException(status_code=400, detail="Only PDFs and images can be rotated.")
    except PermissionError:
        raise HTTPException(status_code=423, detail="PDF is password-protected.")
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    _sync_after_prep_edit(st, obj, p)
    db.log_audit(_actor_label(sess), "prep_rotate", f"Rotated {obj['filename']} p.{body.page_index + 1} by {deg}°")
    return {"ok": True}


@app.post("/api/counter/prep/delete-page")
async def counter_prep_delete_page(body: PrepDeletePageBody, sess: dict = Depends(require_counter)):
    obj, p, st = _resolve_prep_item(body.source_type, body.item_id)
    if obj["ext"].lower() != ".pdf":
        raise HTTPException(status_code=400, detail="Page deletion applies to PDFs only.")
    # Update RAM password cache on unlock so View, Edit, Crop, Sign & Print stay unlocked in RAM
    # while keeping disk file encrypted!
    pw = _get_pdf_pw(st, obj["id"], body.pdf_password)
    if body.pdf_password:
        _set_pdf_pw(st, obj["id"], body.pdf_password)
    try:
        new_bytes, remaining = file_tools.delete_pdf_page(p, body.page_index, pdf_password=pw)
        p.write_bytes(new_bytes)
    except PermissionError:
        raise HTTPException(status_code=423, detail="PDF is password-protected.")
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    if st == "job":
        with db._lock, db._conn() as conn:
            conn.execute("UPDATE jobs SET total_pages = ? WHERE id = ?", (remaining, obj["id"]))
            conn.commit()
    _sync_after_prep_edit(st, obj, p, new_pages=remaining)
    db.log_audit(_actor_label(sess), "prep_delete_page", f"Deleted p.{body.page_index + 1} from {obj['filename']} ({remaining} left)")
    return {"ok": True, "pages": remaining}


@app.post("/api/counter/prep/filter")
async def counter_prep_filter(body: PrepFilterBody, sess: dict = Depends(require_counter)):
    obj, p, st = _resolve_prep_item(body.source_type, body.item_id)
    ext = obj["ext"].lower()
    flt = body.scan_filter if body.scan_filter in {"original", "magic_color", "crisp_bw"} else "original"
    # Update RAM password cache on unlock so View, Edit, Crop, Sign & Print stay unlocked in RAM
    # while keeping disk file encrypted!
    pw = _get_pdf_pw(st, obj["id"], body.pdf_password)
    if body.pdf_password:
        _set_pdf_pw(st, obj["id"], body.pdf_password)
    try:
        file_tools.ensure_orig_backup(p)
        src_p = file_tools.get_source_for_filter(p)
        if flt == "original":
            file_tools.restore_orig_backup(p)
        elif ext == ".pdf":
            new_bytes = await asyncio.to_thread(file_tools.filter_pdf_pages, src_p, flt, pw)
            p.write_bytes(new_bytes)
        elif ext in file_tools.IMAGE_EXTS:
            from PIL import Image as _Im
            with _Im.open(src_p) as im:
                cleaned = file_tools.apply_scan_filter(im, flt)
                cleaned.save(p, format="PNG" if ext == ".png" else "JPEG", quality=92)
        else:
            raise HTTPException(status_code=400, detail="Filters support PDFs and images only.")
    except PermissionError:
        raise HTTPException(status_code=423, detail="PDF is password-protected.")
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    _sync_after_prep_edit(st, obj, p)
    db.log_audit(_actor_label(sess), "prep_filter", f"Applied {flt} filter to {obj['filename']}")
    return {"ok": True, "filter": flt, "has_original": file_tools.orig_backup_path(p).is_file()}


@app.post("/api/counter/prep/restore-original")
async def counter_prep_restore_original(body: PrepOcrBody, sess: dict = Depends(require_counter)):
    obj, p, st = _resolve_prep_item(body.source_type, body.item_id)
    if not file_tools.restore_orig_backup(p):
        raise HTTPException(status_code=404, detail="No earlier edits to undo — this is already the original file.")
    _sync_after_prep_edit(st, obj, p)
    db.log_audit(_actor_label(sess), "prep_restore_original", f"Restored original {obj['filename']}")
    return {"ok": True}


@app.post("/api/counter/prep/stamp")
async def counter_prep_stamp(body: PrepStampBody, sess: dict = Depends(require_counter)):
    import base64 as _b64
    obj, p, st = _resolve_prep_item(body.source_type, body.item_id)
    if obj["ext"].lower() != ".pdf":
        raise HTTPException(status_code=400, detail="Quick Sign & Stamp applies to PDFs.")
    raw_url = body.sig_data_url or ""
    if "," in raw_url:
        raw_url = raw_url.split(",", 1)[1]
    try:
        sig_bytes = _b64.b64decode(raw_url)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid signature image data.")
    # Update RAM password cache on unlock so View, Edit, Crop, Sign & Print stay unlocked in RAM
    # while keeping disk file encrypted!
    pw = _get_pdf_pw(st, obj["id"], body.pdf_password)
    if body.pdf_password:
        _set_pdf_pw(st, obj["id"], body.pdf_password)
    try:
        new_bytes = file_tools.stamp_signature_on_pdf(
            p, body.page_index, sig_bytes, position=body.position, width_ratio=body.width_ratio, pdf_password=pw
        )
        p.write_bytes(new_bytes)
    except PermissionError:
        raise HTTPException(status_code=423, detail="PDF is password-protected.")
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    _sync_after_prep_edit(st, obj, p)
    db.log_audit(_actor_label(sess), "prep_stamp", f"Stamped signature on {obj['filename']} p.{body.page_index + 1}")
    return {"ok": True}


@app.post("/api/counter/prep/compress")
async def counter_prep_compress(body: PrepCompressBody, sess: dict = Depends(require_counter)):
    obj, p, st = _resolve_prep_item(body.source_type, body.item_id)
    ext = obj["ext"].lower()
    raw = p.read_bytes()
    # Update RAM password cache on unlock so View, Edit, Crop, Sign & Print stay unlocked in RAM
    # while keeping disk file encrypted!
    pw = _get_pdf_pw(st, obj["id"], body.pdf_password)
    if body.pdf_password:
        _set_pdf_pw(st, obj["id"], body.pdf_password)
    try:
        file_tools.ensure_orig_backup(p)
        if ext in file_tools.IMAGE_EXTS:
            out_bytes, meta = file_tools.compress_image_bytes(raw, preset=body.preset, target_kb=body.target_kb)
        elif ext == ".pdf":
            out_bytes, meta = file_tools.compress_pdf_bytes(raw, preset=body.preset, target_kb=body.target_kb, pdf_password=pw)
        else:
            raise HTTPException(status_code=400, detail="Compression supports images and PDFs.")
        p.write_bytes(out_bytes)
    except PermissionError:
        raise HTTPException(status_code=423, detail="PDF is password-protected.")
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    _sync_after_prep_edit(st, obj, p)
    kb = round(len(out_bytes) / 1024, 1)
    db.log_audit(_actor_label(sess), "prep_compress", f"Compressed {obj['filename']} -> {kb} KB")
    return {"ok": True, "size_kb": kb, "meta": meta}


@app.post("/api/counter/prep/ocr")
async def counter_prep_ocr(body: PrepOcrBody, _sess: dict = Depends(require_counter)):
    obj, p, st = _resolve_prep_item(body.source_type, body.item_id)
    # Update RAM password cache on unlock so View, Edit, Crop, Sign & Print stay unlocked in RAM
    # while keeping disk file encrypted!
    pw = _get_pdf_pw(st, obj["id"], body.pdf_password)
    if body.pdf_password:
        _set_pdf_pw(st, obj["id"], body.pdf_password)
    try:
        res = await asyncio.to_thread(file_tools.extract_text_local, p, pw)
    except PermissionError:
        raise HTTPException(status_code=423, detail="PDF is password-protected.")
    return res


@app.post("/api/counter/prep/searchable-pdf")
async def counter_prep_searchable_pdf(body: PrepOcrBody, sess: dict = Depends(require_counter)):
    """Adobe-style OCR: embeds invisible Ctrl+F searchable text layer directly into the ORIGINAL PDF."""
    obj, p, st = _resolve_prep_item(body.source_type, body.item_id)
    ext = obj["ext"].lower()
    # Update RAM password cache on unlock so View, Edit, Crop, Sign & Print stay unlocked in RAM
    # while keeping disk file encrypted!
    pw = _get_pdf_pw(st, obj["id"], body.pdf_password)
    if body.pdf_password:
        _set_pdf_pw(st, obj["id"], body.pdf_password)
    try:
        pdf_bytes, meta = await asyncio.to_thread(file_tools.make_searchable_pdf, p, pw)
    except PermissionError:
        raise HTTPException(status_code=423, detail="PDF is password-protected.")
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    if ext == ".pdf":
        file_tools.ensure_orig_backup(p)
        p.write_bytes(pdf_bytes)
        _sync_after_prep_edit(st, obj, p)
        db.log_audit(_actor_label(sess), "prep_searchable_pdf", f"Made original PDF searchable: {obj['filename']} ({meta.get('engine')}, {meta.get('lines')} lines)")
        return {
            "ok": True,
            "in_place": True,
            "engine": str(meta.get("engine", "rapidocr_ai")),
            "lines": int(meta.get("lines", 0)),
            "pages": int(meta.get("pages", 1)),
            "size_kb": round(len(pdf_bytes) / 1024, 1),
        }
    stem = Path(obj["filename"]).stem
    dl_name = f"{stem}_searchable.pdf"
    db.log_audit(_actor_label(sess), "prep_searchable_pdf", f"Searchable PDF created from image {obj['filename']} ({meta.get('lines')} lines)")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{dl_name}"',
            "X-OCR-Engine": str(meta.get("engine", "")),
            "X-OCR-Lines": str(meta.get("lines", 0)),
        },
    )


@app.post("/api/counter/prep/watermark")
async def counter_prep_watermark(body: PrepWatermarkBody, sess: dict = Depends(require_counter)):
    obj, p, st = _resolve_prep_item(body.source_type, body.item_id)
    if obj["ext"].lower() != ".pdf":
        raise HTTPException(status_code=400, detail="Watermark applies to PDFs.")
    # Update RAM password cache on unlock so View, Edit, Crop, Sign & Print stay unlocked in RAM
    # while keeping disk file encrypted!
    pw = _get_pdf_pw(st, obj["id"], body.pdf_password)
    if body.pdf_password:
        _set_pdf_pw(st, obj["id"], body.pdf_password)
    try:
        out = await asyncio.to_thread(file_tools.watermark_pdf, p, body.text, body.opacity, pw)
        p.write_bytes(out)
    except PermissionError:
        raise HTTPException(status_code=423, detail="PDF is password-protected.")
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    _sync_after_prep_edit(st, obj, p)
    db.log_audit(_actor_label(sess), "prep_watermark", f"Watermarked {obj['filename']} ({body.text[:24]})")
    return {"ok": True}


@app.post("/api/counter/prep/page-numbers")
async def counter_prep_page_numbers(body: PrepPageNumBody, sess: dict = Depends(require_counter)):
    obj, p, st = _resolve_prep_item(body.source_type, body.item_id)
    if obj["ext"].lower() != ".pdf":
        raise HTTPException(status_code=400, detail="Page numbering applies to PDFs.")
    # Update RAM password cache on unlock so View, Edit, Crop, Sign & Print stay unlocked in RAM
    # while keeping disk file encrypted!
    pw = _get_pdf_pw(st, obj["id"], body.pdf_password)
    if body.pdf_password:
        _set_pdf_pw(st, obj["id"], body.pdf_password)
    try:
        out = await asyncio.to_thread(file_tools.add_page_numbers_pdf, p, body.position, pw)
        p.write_bytes(out)
    except PermissionError:
        raise HTTPException(status_code=423, detail="PDF is password-protected.")
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    _sync_after_prep_edit(st, obj, p)
    db.log_audit(_actor_label(sess), "prep_page_numbers", f"Added page numbers to {obj['filename']}")
    return {"ok": True}


@app.post("/api/counter/prep/reverse")
async def counter_prep_reverse(body: PrepOcrBody, sess: dict = Depends(require_counter)):
    obj, p, st = _resolve_prep_item(body.source_type, body.item_id)
    if obj["ext"].lower() != ".pdf":
        raise HTTPException(status_code=400, detail="Reverse order applies to PDFs.")
    # Update RAM password cache on unlock so View, Edit, Crop, Sign & Print stay unlocked in RAM
    # while keeping disk file encrypted!
    pw = _get_pdf_pw(st, obj["id"], body.pdf_password)
    if body.pdf_password:
        _set_pdf_pw(st, obj["id"], body.pdf_password)
    try:
        out = await asyncio.to_thread(file_tools.reverse_pdf_pages, p, pw)
        p.write_bytes(out)
    except PermissionError:
        raise HTTPException(status_code=423, detail="PDF is password-protected.")
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    _sync_after_prep_edit(st, obj, p)
    db.log_audit(_actor_label(sess), "prep_reverse", f"Reversed page order of {obj['filename']}")
    return {"ok": True}


@app.post("/api/counter/prep/repair")
async def counter_prep_repair(body: PrepOcrBody, sess: dict = Depends(require_counter)):
    obj, p, st = _resolve_prep_item(body.source_type, body.item_id)
    if obj["ext"].lower() != ".pdf":
        raise HTTPException(status_code=400, detail="Repair/Flatten applies to PDFs.")
    # Update RAM password cache on unlock so View, Edit, Crop, Sign & Print stay unlocked in RAM
    # while keeping disk file encrypted!
    pw = _get_pdf_pw(st, obj["id"], body.pdf_password)
    if body.pdf_password:
        _set_pdf_pw(st, obj["id"], body.pdf_password)
    try:
        out = await asyncio.to_thread(file_tools.repair_flatten_pdf, p, pw)
        p.write_bytes(out)
    except PermissionError:
        raise HTTPException(status_code=423, detail="PDF is password-protected.")
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    _sync_after_prep_edit(st, obj, p)
    db.log_audit(_actor_label(sess), "prep_repair", f"Repaired/flattened {obj['filename']}")
    return {"ok": True, "size_kb": round(len(out) / 1024, 1)}


@app.post("/api/counter/prep/encrypt")
async def counter_prep_encrypt(body: PrepPasswordBody, sess: dict = Depends(require_counter)):
    obj, p, st = _resolve_prep_item(body.source_type, body.item_id)
    if obj["ext"].lower() != ".pdf":
        raise HTTPException(status_code=400, detail="AES-256 lock applies to PDFs.")
    # Update RAM password cache on unlock so View, Edit, Crop, Sign & Print stay unlocked in RAM
    # while keeping disk file encrypted!
    pw = _get_pdf_pw(st, obj["id"], body.pdf_password)
    if body.pdf_password:
        _set_pdf_pw(st, obj["id"], body.pdf_password)
    try:
        enc_bytes = await asyncio.to_thread(file_tools.encrypt_pdf, p, body.new_password, pw)
    except PermissionError:
        raise HTTPException(status_code=423, detail="Existing PDF password required.")
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    stem = Path(obj["filename"]).stem
    db.log_audit(_actor_label(sess), "prep_encrypt", f"Encrypted AES-256 copy downloaded for {obj['filename']}")
    return Response(content=enc_bytes, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{stem}_locked.pdf"'})


@app.post("/api/counter/prep/unlock-download")
async def counter_prep_unlock_download(body: PrepOcrBody, sess: dict = Depends(require_counter)):
    """Stream an unlocked copy directly in memory (zero decrypted copy written to server disk)."""
    obj, p, st = _resolve_prep_item(body.source_type, body.item_id)
    if obj["ext"].lower() != ".pdf":
        raise HTTPException(status_code=400, detail="Only PDFs can be unlocked.")
    with _pdf_mem_lock:
        pw = (JOB_PDF_PASSWORDS.get(obj["id"]) if st == "job" else None) or (body.pdf_password or "")
    try:
        out = await asyncio.to_thread(file_tools.unlock_pdf_bytes, p, pw)
    except Exception as e:
        raise HTTPException(status_code=401, detail=str(e))
    stem = Path(obj["filename"]).stem
    db.log_audit(_actor_label(sess), "prep_unlock_dl", f"In-memory unlocked PDF streamed for {obj['filename']}")
    return Response(content=out, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{stem}_unlocked.pdf"'})


@app.post("/api/counter/prep/pdf-to-images")
async def counter_prep_pdf_to_images(body: PrepPdfImagesBody, sess: dict = Depends(require_counter)):
    obj, p, st = _resolve_prep_item(body.source_type, body.item_id)
    if obj["ext"].lower() != ".pdf":
        raise HTTPException(status_code=400, detail="PDF-to-Images applies to PDFs.")
    # Update RAM password cache on unlock so View, Edit, Crop, Sign & Print stay unlocked in RAM
    # while keeping disk file encrypted!
    pw = _get_pdf_pw(st, obj["id"], body.pdf_password)
    if body.pdf_password:
        _set_pdf_pw(st, obj["id"], body.pdf_password)
    try:
        zbytes = await asyncio.to_thread(file_tools.pdf_to_images_zip, p, body.fmt, body.dpi, pw)
    except PermissionError:
        raise HTTPException(status_code=423, detail="PDF is password-protected.")
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    stem = Path(obj["filename"]).stem
    db.log_audit(_actor_label(sess), "prep_pdf_images", f"Exported {obj['filename']} pages as {body.fmt.upper()} ZIP")
    return Response(content=zbytes, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{stem}_pages.zip"'})


@app.post("/api/counter/prep/img-convert")
async def counter_prep_img_convert(body: PrepImgConvertBody, sess: dict = Depends(require_counter)):
    obj, p, st = _resolve_prep_item(body.source_type, body.item_id)
    if obj["ext"].lower() not in file_tools.IMAGE_EXTS:
        raise HTTPException(status_code=400, detail="Image convert/resize applies to images.")
    try:
        out_bytes, new_ext = await asyncio.to_thread(
            file_tools.convert_or_resize_image, p.read_bytes(), body.out_fmt, body.width, body.height, body.quality
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    stem = Path(obj["filename"]).stem
    mime = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}.get(new_ext, "application/octet-stream")
    db.log_audit(_actor_label(sess), "prep_img_convert", f"Converted {obj['filename']} -> {new_ext} ({body.width or 'auto'}x{body.height or 'auto'})")
    return Response(content=out_bytes, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{stem}_converted{new_ext}"'})


# ============================================================
# Staff & Owner Counter API
# ============================================================

def _execute_print_job_bg(job_id: str, printer_name: str, actor_role: str, actor_ip: str) -> None:
    job = db.get_job(job_id)
    if not job:
        return
    file_path = Path(job["stored_path"])
    if not file_path.exists():
        u = db.update_job(job_id, status="failed", status_message="File already deleted or missing.", wiped=True)
        if u:
            _notify_job(u)
        return
    u = db.update_job(job_id, status="printing", printer_name=printer_name, status_message=f"Printing on {printer_name}...")
    if u:
        _notify_job(u)
    with _pdf_mem_lock:
        pdf_pw = JOB_PDF_PASSWORDS.get(job_id)
    # Save single-job safety cache in RAM so staff can hit "Repeat Last Job" after a paper jam
    # even when auto_delete_after_print shreds the disk file right after spooling!
    try:
        if file_path.stat().st_size <= 30 * 1024 * 1024:
            with LAST_PRINTED_LOCK:
                LAST_PRINTED_CACHE.clear()
                LAST_PRINTED_CACHE.update({
                    "job_id": job_id,
                    "ticket_no": job["ticket_no"],
                    "customer_name": job["customer_name"],
                    "filename": job["filename"],
                    "ext": job["ext"],
                    "raw_bytes": file_path.read_bytes(),
                    "pdf_password": pdf_pw,
                    "printer_name": printer_name,
                    "copies": job["copies"],
                    "color_mode": job["color_mode"],
                    "page_range": job["page_range"],
                    "orientation": job["orientation"],
                    "duplex": job["duplex"],
                    "nup": job["nup"],
                    "ts": time.time(),
                })
    except Exception:
        pass
    try:
        s_cur = db.get_settings()
        sheets, is_virtual = print_engine.print_job_silent(
            file_path=file_path,
            job_title=f"#{job['ticket_no']} {job['filename']}",
            printer_name=printer_name,
            copies=job["copies"],
            color_mode=job["color_mode"],
            page_range=job["page_range"],
            orientation=job["orientation"],
            duplex=job["duplex"],
            nup=job["nup"],
            temp_dir=TEMP_DIR,
            pdf_password=pdf_pw,
            scale_mode=str(s_cur.get("print_scale_mode") or "fit"),
            base_dir=BASE_DIR,
        )
        msg = (
            f"Sent {sheets} sheet(s) to virtual printer (check PC screen)."
            if is_virtual
            else f"Printed {sheets} sheet(s) × {job['copies']} on {printer_name}!"
        )
        wiped = False
        if db.get_settings().get("auto_delete_after_print", True):
            _allowed, wiped = _safe_delete_in_dir(file_path, _uploads_dir(), UPLOADS_DIR)
        _clear_job_pdf_password(job_id)
        done = db.update_job(job_id, status="completed", status_message=msg, completed_at=time.time(), wiped=wiped)
        db.log_audit(actor_role, "print_completed", f"Ticket #{job['ticket_no']} printed on {printer_name}", actor_ip)
        if done:
            _notify_job(done)
    except Exception as e:
        fail = db.update_job(job_id, status="failed", status_message=f"Print error: {e}")
        db.log_audit(actor_role, "print_failed", f"Ticket #{job['ticket_no']}: {e}", actor_ip)
        if fail:
            _notify_job(fail)
    finally:
        pdf_pw = None


@app.get("/api/counter/jobs")
async def counter_jobs(status: str | None = None, _sess: dict = Depends(require_counter)):
    jobs = db.list_jobs(status=status, limit=150)
    out = []
    for j in jobs:
        pub = db.public_job(j)
        pub["pdf_locked"] = _is_job_pdf_locked(j)
        out.append(pub)
    with LAST_PRINTED_LOCK:
        last_meta = (
            {
                "ticket_no": LAST_PRINTED_CACHE["ticket_no"],
                "filename": LAST_PRINTED_CACHE["filename"],
                "printer_name": LAST_PRINTED_CACHE["printer_name"],
            }
            if LAST_PRINTED_CACHE.get("raw_bytes")
            else None
        )
    s_cur = db.get_settings()
    return {"jobs": out, "last_job": last_meta, "upi_configured": bool(str(s_cur.get("upi_id") or "").strip())}


@app.post("/api/counter/jobs/repeat-last")
async def counter_repeat_last_job(request: Request, sess: dict = Depends(require_counter)):
    """One-Click 'Repeat Last Job': reprints the most recent printed job after a paper jam — zero re-upload!"""
    with LAST_PRINTED_LOCK:
        snap = dict(LAST_PRINTED_CACHE) if LAST_PRINTED_CACHE.get("raw_bytes") else None
    if not snap:
        raise HTTPException(status_code=404, detail="No recent printed job in RAM cache yet.")
    target = _uploads_dir() / f"rpt_{uuid.uuid4().hex[:10]}{snap['ext']}"
    target.write_bytes(snap["raw_bytes"])
    ip = request.client.host if request.client else ""
    new_job = db.create_job({
        "id": uuid.uuid4().hex[:12],
        "ticket_no": db.next_ticket_no(),
        "customer_name": snap["customer_name"],
        "customer_token": "repeat_cache",
        "filename": snap["filename"],
        "stored_path": str(target),
        "ext": snap["ext"],
        "file_size": len(snap["raw_bytes"]),
        "total_pages": 1,
        "billable_pages": 1,
        "page_range": snap["page_range"],
        "copies": snap["copies"],
        "color_mode": snap["color_mode"],
        "paper_size": "A4",
        "duplex": snap["duplex"],
        "nup": snap["nup"],
        "orientation": snap["orientation"],
        "note": f"Repeat of #{snap['ticket_no']}",
        "printer_name": snap["printer_name"],
        "price": 0.0,
        "currency": db.get_settings()["currency"],
        "status": "awaiting_approval",
        "status_message": f"Reprinting #{snap['ticket_no']} ({snap['filename']})...",
        "source": "repeat",
    })
    if snap.get("pdf_password"):
        with _pdf_mem_lock:
            JOB_PDF_PASSWORDS[new_job["id"]] = snap["pdf_password"]
    db.log_audit(_actor_label(sess), "repeat_last_job", f"Repeated #{snap['ticket_no']} -> #{new_job['ticket_no']}", ip)
    threading.Thread(target=_execute_print_job_bg, args=(new_job["id"], snap["printer_name"], sess["role"], ip), daemon=True).start()
    return {"ok": True, "ticket_no": new_job["ticket_no"], "filename": snap["filename"]}


@app.post("/api/counter/jobs/{job_id}/analyze-color")
async def counter_analyze_color(job_id: str, body: dict[str, Any] | None = None, _sess: dict = Depends(require_counter)):
    """Detect exact Color vs B&W pages in a PDF order and calculate split pricing."""
    job = db.get_job(job_id)
    if not job or job["wiped"]:
        raise HTTPException(status_code=404, detail="Job not found or already wiped.")
    p = Path(job["stored_path"])
    if not p.is_file() or job["ext"].lower() != ".pdf":
        raise HTTPException(status_code=400, detail="Color/B&W auto-split works on active PDF orders.")
    with _pdf_mem_lock:
        pw = JOB_PDF_PASSWORDS.get(job_id) or ((body or {}).get("pdf_password") or None)
    try:
        info = file_tools.analyze_pdf_color_pages(p, pdf_password=pw)
    except PermissionError:
        raise HTTPException(status_code=423, detail="This PDF is password-protected. Enter the PDF password to analyze.")
    except ValueError:
        raise HTTPException(status_code=401, detail="Incorrect PDF password.")
    s = db.get_settings()
    bw_price = calculate_price(s, len(info["bw_pages"]), job["copies"], "bw", job["paper_size"], job["duplex"], job["nup"]) if info["bw_pages"] else 0.0
    color_price = calculate_price(s, len(info["color_pages"]), job["copies"], "color", job["paper_size"], job["duplex"], job["nup"]) if info["color_pages"] else 0.0
    return {
        **info,
        "bw_price": bw_price,
        "color_price": color_price,
        "split_total": round(bw_price + color_price, 2),
        "currency": s["currency"],
        "default_bw_printer": _resolve_order_printer("bw", job["paper_size"], s),
        "default_color_printer": _resolve_order_printer("color", job["paper_size"], s),
    }


@app.post("/api/counter/jobs/{job_id}/split-print")
async def counter_split_print(job_id: str, body: SplitPrintBody, request: Request, sess: dict = Depends(require_counter)):
    """Smart Mixed-PDF Auto-Splitter: routes B&W pages to B&W printer & Color pages to Color printer with exact split price."""
    job = db.get_job(job_id)
    if not job or job["wiped"]:
        raise HTTPException(status_code=404, detail="Job not found or already wiped.")
    p = Path(job["stored_path"])
    if not p.is_file() or job["ext"].lower() != ".pdf":
        raise HTTPException(status_code=400, detail="Auto-split works on active PDF orders.")
    with _pdf_mem_lock:
        pw = JOB_PDF_PASSWORDS.get(job_id) or (body.pdf_password or None)
    try:
        info = file_tools.analyze_pdf_color_pages(p, pdf_password=pw)
    except PermissionError:
        raise HTTPException(status_code=423, detail="PDF is password-protected. Provide pdf_password to split & print.")
    except ValueError:
        raise HTTPException(status_code=401, detail="Incorrect PDF password.")

    s = db.get_settings()
    bw_prn = body.bw_printer.strip() or _resolve_order_printer("bw", job["paper_size"], s)
    col_prn = body.color_printer.strip() or _resolve_order_printer("color", job["paper_size"], s)
    bw_price = calculate_price(s, len(info["bw_pages"]), job["copies"], "bw", job["paper_size"], job["duplex"], job["nup"]) if info["bw_pages"] else 0.0
    col_price = calculate_price(s, len(info["color_pages"]), job["copies"], "color", job["paper_size"], job["duplex"], job["nup"]) if info["color_pages"] else 0.0
    split_total = round(bw_price + col_price, 2)
    raw = p.read_bytes()
    ip = request.client.host if request.client else ""
    spawned: list[dict[str, Any]] = []

    for mode, rng, prn, part_price, cnt in (
        ("bw", info["bw_range"], bw_prn, bw_price, len(info["bw_pages"])),
        ("color", info["color_range"], col_prn, col_price, len(info["color_pages"])),
    ):
        if not rng or cnt <= 0:
            continue
        sub_path = _uploads_dir() / f"spl_{mode}_{uuid.uuid4().hex[:8]}.pdf"
        sub_path.write_bytes(raw)
        sub_job = db.create_job({
            "id": uuid.uuid4().hex[:12],
            "ticket_no": job["ticket_no"],
            "customer_name": job["customer_name"],
            "customer_token": job["customer_token"],
            "filename": f"{Path(job['filename']).stem} [{mode.upper()} p.{rng}].pdf",
            "stored_path": str(sub_path),
            "ext": ".pdf",
            "file_size": len(raw),
            "total_pages": info["total_pages"],
            "billable_pages": cnt,
            "page_range": rng,
            "copies": job["copies"],
            "color_mode": mode,
            "paper_size": job["paper_size"],
            "duplex": job["duplex"],
            "nup": job["nup"],
            "orientation": job["orientation"],
            "note": f"Auto-split {mode.upper()} from #{job['ticket_no']}",
            "printer_name": prn,
            "price": part_price,
            "currency": s["currency"],
            "status": "awaiting_approval",
            "status_message": f"Auto-split {mode.upper()} ({cnt} pg) -> {prn}",
            "source": "auto_split",
        })
        if pw:
            with _pdf_mem_lock:
                JOB_PDF_PASSWORDS[sub_job["id"]] = pw
        threading.Thread(target=_execute_print_job_bg, args=(sub_job["id"], prn, sess["role"], ip), daemon=True).start()
        spawned.append({"id": sub_job["id"], "mode": mode, "pages": rng, "printer": prn, "price": part_price})

    db.update_job(job_id, status="completed", status_message=f"Auto-split: B&W [{info['bw_range'] or '-'}] + Color [{info['color_range'] or '-'}] = {s['currency']}{split_total:.2f}", price=split_total)
    db.log_audit(_actor_label(sess), "split_print", f"Split #{job['ticket_no']}: BW={info['bw_range']} COL={info['color_range']} total={split_total}", ip)
    return {"ok": True, "split_total": split_total, "currency": s["currency"], "parts": spawned}


@app.get("/api/counter/jobs/{job_id}/download")
async def counter_job_download(job_id: str, _sess: dict = Depends(require_counter)):
    """Download the exact customer order file to the counter PC (keeps encrypted PDFs encrypted on disk!)."""
    job = db.get_job(job_id)
    if not job or job["wiped"]:
        raise HTTPException(status_code=404, detail="Order file not found or already wiped.")
    path = Path(job["stored_path"])
    if not path.is_file():
        raise HTTPException(status_code=404, detail="File no longer available on disk.")
    return _serve_file_preserving_lock(path, job["filename"], "job", job_id)


@app.get("/api/counter/jobs/{job_id}/preview")
async def counter_preview(job_id: str, page: int = 0, _sess: dict = Depends(require_counter)):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    p = Path(job["stored_path"])
    if not p.exists():
        png = print_engine._fallback_preview(p, "File already wiped for privacy")
        return Response(content=png, media_type="image/png")
    with _pdf_mem_lock:
        pdf_pw = JOB_PDF_PASSWORDS.get(job_id)
    png = print_engine.render_preview_png(p, page_index=page, max_width=560, pdf_password=pdf_pw)
    pdf_pw = None
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.post("/api/counter/jobs/{job_id}/approve")
async def counter_approve(job_id: str, body: ApproveBody, request: Request, sess: dict = Depends(require_counter)):
    _require_active_license()
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    file_path = Path(job["stored_path"])
    if job["wiped"] or not file_path.exists():
        raise HTTPException(status_code=400, detail="Customer file was already wiped.")

    # Handle locked PDFs: accept temporary in-RAM password to unlock & print THAT SAME file
    if file_path.suffix.lower() == ".pdf":
        with _pdf_mem_lock:
            existing_pw = JOB_PDF_PASSWORDS.get(job_id)
        try:
            total_pages = print_engine.get_document_pages(file_path, pdf_password=existing_pw or (body.pdf_password or None))
            if body.pdf_password and not existing_pw:
                with _pdf_mem_lock:
                    JOB_PDF_PASSWORDS[job_id] = body.pdf_password
                    LOCKED_JOB_IDS.discard(job_id)
                idxs = print_engine.parse_page_range(job["page_range"], total_pages)
                billable = len(idxs)
                price = calculate_price(db.get_settings(), billable, job["copies"], job["color_mode"], job["paper_size"], job["duplex"], job["nup"])
                db.update_job(job_id, billable_pages=billable, price=price)
        except PermissionError:
            with _pdf_mem_lock:
                LOCKED_JOB_IDS.add(job_id)
            raise HTTPException(status_code=423, detail="This PDF is password-protected. Enter the PDF password to print, or click Download to open it on the PC.")
        except ValueError:
            raise HTTPException(status_code=401, detail="Incorrect PDF password.")

    s_cur = db.get_settings()
    # Owner can ALWAYS print immediately (even if Cash / UPI / mode not chosen yet)
    # so the counter can inspect, set price, and print smoothly when needed.
    printer = body.printer_name.strip() or job["printer_name"] or _resolve_order_printer(
        job["color_mode"], job["paper_size"], s_cur
    )
    if body.paid is not None:
        db.update_job(job_id, paid=body.paid)
    ip = request.client.host if request.client else ""
    db.log_audit(sess["role"], "approve_print", f"Approved ticket #{job['ticket_no']} -> {printer}", ip)
    threading.Thread(target=_execute_print_job_bg, args=(job_id, printer, sess["role"], ip), daemon=True).start()
    return {"ok": True, "printer": printer}


@app.post("/api/counter/batch-print")
async def counter_batch_print(body: BatchPrintBody, request: Request, sess: dict = Depends(require_counter)):
    _require_active_license()
    ip = request.client.host if request.client else ""
    s_cur = db.get_settings()
    started = 0
    for jid in body.job_ids[:25]:
        job = db.get_job(jid)
        if not job or job["wiped"] or not Path(job["stored_path"]).exists():
            continue
        printer = body.printer_name.strip() or job["printer_name"] or _resolve_order_printer(
            job["color_mode"], job["paper_size"], s_cur
        )
        threading.Thread(target=_execute_print_job_bg, args=(jid, printer, sess["role"], ip), daemon=True).start()
        started += 1
    db.log_audit(sess["role"], "batch_print", f"Batch printed {started} job(s)", ip)
    return {"ok": True, "started": started}


@app.post("/api/counter/jobs/{job_id}/reject")
async def counter_reject(job_id: str, body: RejectBody, request: Request, sess: dict = Depends(require_counter)):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    allowed, wiped = _safe_delete_in_dir(Path(job["stored_path"]), _uploads_dir(), UPLOADS_DIR)
    if not allowed:
        raise HTTPException(
            status_code=403,
            detail="Delete is only allowed for files inside the café's default uploads folder.",
        )
    _clear_job_pdf_password(job_id)
    updated = db.update_job(job_id, status="rejected", status_message=body.reason[:180], wiped=wiped)
    db.log_audit(sess["role"], "reject_job", f"Rejected ticket #{job['ticket_no']}: {body.reason}", request.client.host if request.client else "")
    if updated:
        _notify_job(updated)
    return {"ok": True}


@app.post("/api/counter/jobs/{job_id}/paid")
async def counter_paid(job_id: str, body: PaidBody, request: Request, sess: dict = Depends(require_counter)):
    pm = str(body.payment_method or "").strip().lower()
    if not body.paid:
        pm = ""
    elif pm not in ("cash", "upi"):
        pm = "cash"
    updated = db.update_job(job_id, paid=body.paid, payment_method=pm, payment_claimed=False)
    if not updated:
        raise HTTPException(status_code=404, detail="Job not found.")
    label = f"PAID ({pm.upper()})" if body.paid else "UNPAID"
    db.log_audit(sess["role"], "payment_update", f"Ticket #{updated['ticket_no']} marked {label}", request.client.host if request.client else "")
    _notify_job(updated)
    return {"ok": True, "job": db.public_job(updated)}


@app.post("/api/counter/jobs/{job_id}/price")
async def counter_override_price(job_id: str, body: PriceOverrideBody, request: Request, sess: dict = Depends(require_counter)):
    """Live Price Override (bargaining/bulk discount) — pushes updated amount + UPI QR to phone immediately!"""
    new_price = round(max(0.0, min(500000.0, float(body.price))), 2)
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    old_price = float(job.get("price") or 0.0)
    updated = db.update_job(job_id, price=new_price, payment_claimed=False)
    if not updated:
        raise HTTPException(status_code=404, detail="Job not found.")
    db.log_audit(
        sess["role"],
        "price_override",
        f"Ticket #{updated['ticket_no']} price changed {updated['currency']}{old_price:.2f} -> {updated['currency']}{new_price:.2f}",
        request.client.host if request.client else "",
    )
    _notify_job(updated)
    return {"ok": True, "job": db.public_job(updated)}


@app.get("/api/counter/upi-qr")
async def counter_upi_qr(
    amount: float = Query(..., gt=0, le=500000),
    ref: str = Query("COUNTER"),
    tag: str = Query("Service"),
    _sess: dict = Depends(require_counter),
):
    s = db.get_settings()
    links = _build_upi_links(s, amount, ref[:16], tag[:16])
    if not links:
        raise HTTPException(status_code=400, detail="Set your Merchant UPI ID in 09 Pricing & Staff first.")
    png = _make_qr_png(links["qr_string"])
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.get("/api/counter/quick-collect")
async def counter_quick_collect_list(_sess: dict = Depends(require_counter)):
    s = db.get_settings()
    return {
        "items": db.list_quick_collects(40),
        "upi_id": str(s.get("upi_id") or "").strip(),
        "upi_payee_name": str(s.get("upi_payee_name") or s.get("shop_name") or "").strip(),
        "currency": str(s.get("currency") or "₹"),
        "customers": db.list_recent_customers(20),
    }


@app.post("/api/counter/quick-collect")
async def counter_quick_collect_create(body: QuickCollectBody, request: Request, sess: dict = Depends(require_counter)):
    amt = round(float(body.amount or 0.0), 2)
    if amt <= 0 or amt > 500000:
        raise HTTPException(status_code=400, detail="Enter a valid amount between ₹1 and ₹5,00,000.")
    s = db.get_settings()
    ctok = (body.customer_token or "").strip()
    cname = (body.customer_name or "Walk-In Customer").strip()[:48] or "Walk-In Customer"
    if ctok and cname == "Walk-In Customer":
        cs = db.get_customer_session(ctok)
        if cs and cs.get("customer_name"):
            cname = str(cs["customer_name"])
    item = db.create_quick_collect(
        {
            "id": uuid.uuid4().hex[:12],
            "receipt_no": db.next_qc_no(),
            "customer_token": ctok,
            "customer_name": cname,
            "service_tag": (body.service_tag or "Custom").strip()[:32] or "Custom",
            "amount": amt,
            "currency": str(s.get("currency") or "₹"),
            "note": (body.note or "").strip()[:160],
        }
    )
    links = _build_upi_links(s, amt, f"QC{item['receipt_no']}", item["service_tag"])
    db.log_audit(
        sess["role"],
        "quick_collect_create",
        f"QC #{item['receipt_no']} {item['service_tag']} {item['currency']}{amt:.2f} ({cname})",
        request.client.host if request.client else "",
    )
    _notify_quick_collect(item)
    return {"ok": True, "item": item, "upi": links}


@app.post("/api/counter/quick-collect/{qc_id}/paid")
async def counter_quick_collect_paid(qc_id: str, body: PaidBody, request: Request, sess: dict = Depends(require_counter)):
    pm = str(body.payment_method or "").strip().lower()
    if not body.paid:
        pm = ""
    elif pm not in ("cash", "upi"):
        pm = "upi"
    updated = db.update_quick_collect(
        qc_id,
        paid=body.paid,
        payment_method=pm,
        payment_claimed=False,
        status="paid" if body.paid else "pending",
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Quick Collect entry not found.")
    lbl = f"PAID ({pm.upper()})" if body.paid else "PENDING"
    db.log_audit(
        sess["role"],
        "quick_collect_paid",
        f"QC #{updated['receipt_no']} {updated['service_tag']} {updated['currency']}{updated['amount']:.2f} -> {lbl}",
        request.client.host if request.client else "",
    )
    _notify_quick_collect(updated)
    return {"ok": True, "item": updated}


@app.delete("/api/counter/quick-collect/{qc_id}")
async def counter_quick_collect_cancel(qc_id: str, request: Request, sess: dict = Depends(require_counter)):
    updated = db.update_quick_collect(qc_id, status="cancelled", payment_claimed=False)
    if not updated:
        raise HTTPException(status_code=404, detail="Quick Collect entry not found.")
    db.log_audit(sess["role"], "quick_collect_cancel", f"Cancelled QC #{updated['receipt_no']}", request.client.host if request.client else "")
    _notify_quick_collect(updated)
    return {"ok": True}


@app.post("/api/counter/jobs/{job_id}/wipe")
async def counter_wipe_job(job_id: str, request: Request, sess: dict = Depends(require_counter)):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    allowed, wiped = _safe_delete_in_dir(Path(job["stored_path"]), _uploads_dir(), UPLOADS_DIR)
    if not allowed:
        raise HTTPException(
            status_code=403,
            detail="Delete is only allowed for files inside the café's default uploads folder.",
        )
    _clear_job_pdf_password(job_id)
    updated = db.update_job(job_id, wiped=True)
    db.log_audit(sess["role"], "manual_wipe", f"Shredded file for ticket #{job['ticket_no']}", request.client.host if request.client else "")
    if updated:
        _notify_job(updated)
    return {"ok": True, "wiped": wiped}


@app.get("/api/counter/receipt/{job_id}", response_class=HTMLResponse)
async def counter_receipt(job_id: str, _sess: dict = Depends(require_counter)):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    return HTMLResponse(_render_receipt_html(job, db.get_settings()))


@app.get("/api/counter/printers")
async def counter_printers(_sess: dict = Depends(require_counter)):
    s = db.get_settings()
    sumatra = print_engine.find_sumatra_pdf(BASE_DIR)
    return {
        "printers": print_engine.list_printers(db.get_printer_configs()),
        "spooler": print_engine.get_spooler_jobs(),
        "defaults": {
            "use_default_printers": bool(s.get("use_default_printers", True)),
            "default_printer_bw": str(s.get("default_printer_bw", "")),
            "default_printer_color": str(s.get("default_printer_color", "")),
            "default_printer_other": str(s.get("default_printer_other", "")),
            "print_scale_mode": "actual" if str(s.get("print_scale_mode") or "fit").lower() == "actual" else "fit",
            "prompt_dismissed": bool(s.get("default_printer_prompt_dismissed", False)),
        },
        "engine": {
            "a4_dpi": print_engine.A4_DPI,
            "a4_size": f"{print_engine.A4_W}×{print_engine.A4_H}",
            "sumatra_installed": bool(sumatra),
            "sumatra_path": str(sumatra) if sumatra else "",
        },
    }


@app.get("/api/admin/print-engine/status")
async def admin_print_engine_status(_sess: dict = Depends(require_counter)):
    s = db.get_settings()
    sumatra = print_engine.find_sumatra_pdf(BASE_DIR)
    return {
        "ok": True,
        "a4_dpi": print_engine.A4_DPI,
        "a4_size": f"{print_engine.A4_W}×{print_engine.A4_H}",
        "print_scale_mode": "actual" if str(s.get("print_scale_mode") or "fit").lower() == "actual" else "fit",
        "sumatra_installed": bool(sumatra),
        "sumatra_path": str(sumatra) if sumatra else "",
    }


@app.post("/api/admin/print-engine/install-sumatra")
async def admin_install_sumatra(request: Request, sess: dict = Depends(require_owner)):
    dest = BASE_DIR / "bin"
    try:
        res = await asyncio.to_thread(print_engine.download_sumatra_pdf, dest)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Could not install SumatraPDF: {e}")
    db.log_audit(sess["role"], "install_sumatra", f"Installed SumatraPDF CLI ({res.get('size_mb')} MB) to {res.get('path')}", request.client.host if request.client else "")
    return res


@app.post("/api/counter/default-printers")
async def counter_save_default_printers(body: DefaultPrintersBody, request: Request, sess: dict = Depends(require_counter)):
    """Save default B&W / Color / Other printers, A4 scale mode, and permanently dismiss the one-time setup prompt."""
    scale_clean = "actual" if str(body.print_scale_mode or "").strip().lower() == "actual" else "fit"
    updated = db.update_settings(
        {
            "use_default_printers": bool(body.use_default_printers),
            "default_printer_bw": body.default_printer_bw.strip(),
            "default_printer_color": body.default_printer_color.strip(),
            "default_printer_other": body.default_printer_other.strip(),
            "print_scale_mode": scale_clean,
            "default_printer_prompt_dismissed": bool(body.dismiss_prompt),
        }
    )
    db.log_audit(
        sess["role"],
        "default_printers_updated",
        f"auto={body.use_default_printers}, bw={body.default_printer_bw or 'auto'}, color={body.default_printer_color or 'auto'}, other={body.default_printer_other or 'auto'}, scale={scale_clean}",
        request.client.host if request.client else "",
    )
    return {
        "ok": True,
        "defaults": {
            "use_default_printers": bool(updated.get("use_default_printers", True)),
            "default_printer_bw": str(updated.get("default_printer_bw", "")),
            "default_printer_color": str(updated.get("default_printer_color", "")),
            "default_printer_other": str(updated.get("default_printer_other", "")),
            "print_scale_mode": str(updated.get("print_scale_mode", "fit")),
            "prompt_dismissed": bool(updated.get("default_printer_prompt_dismissed", False)),
        },
    }


@app.post("/api/counter/spooler/cancel")
async def counter_cancel_spooler(body: CancelSpoolerBody, _sess: dict = Depends(require_counter)):
    ok, msg = print_engine.cancel_spooler_job(body.printer, body.job_id)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"ok": True, "message": msg}


@app.get("/api/counter/kiosk-info")
async def counter_kiosk_info(_sess: dict = Depends(require_owner)):
    s = db.get_settings()
    perm_base = str(s.get("permanent_base_url") or "").strip().rstrip("/")
    is_perm = bool(perm_base.startswith("https://"))
    pub_url = _public_kiosk_url()
    return {
        "kiosk_url": _kiosk_url(),
        "tunnel_url": pub_url if (is_perm or _active_tunnel_url) else "",
        "public_url": pub_url,
        "is_permanent_qr": is_perm,
        "store_slug": _store_slug(s),
        "tunnel_live": bool(is_perm or _active_tunnel_url),
        "staff_url": _staff_url(),
        "shop_name": s["shop_name"],
        "org_id": s.get("org_id", ""),
        "cafe_pin": _cafe_pin(),
        "pwa_app_url": _pwa_app_url(),
        "default_mode": s.get("default_mode", "5g_drop"),
    }


@app.get("/api/counter/kiosk-qr")
async def counter_kiosk_qr(_sess: dict = Depends(require_owner)):
    png = _make_qr_png(_public_kiosk_url())
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.get("/api/counter/tunnel-qr")
async def counter_tunnel_qr(_sess: dict = Depends(require_owner)):
    url = f"{_active_tunnel_url.rstrip('/')}/k/{auth.get_kiosk_secret()}" if _active_tunnel_url else _kiosk_url()
    png = _make_qr_png(url)
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})


# ---------- Configurable Storage Folders & Plain-English Guide ----------
@app.get("/api/counter/storage")
async def counter_storage_get(_sess: dict = Depends(require_counter)):
    s = db.get_settings()
    return {
        "org_id": s.get("org_id", ""),
        "uploads_dir": str(_uploads_dir()),
        "uploads_default": str(UPLOADS_DIR),
        "uploads_custom": str(s.get("uploads_dir") or ""),
        "exchange_dir": str(_exchange_dir()),
        "exchange_default": str(EXCHANGE_DIR),
        "exchange_custom": str(s.get("exchange_dir") or ""),
        "dropzone_dir": str(_dropzone_dir()),
        "dropzone_default": str(DROPZONE_DIR),
        "dropzone_custom": str(s.get("dropzone_dir") or ""),
        "temp_dir": str(TEMP_DIR),
        "db_path": str(DATA_DIR / "cafe.db"),
    }


@app.put("/api/counter/storage")
async def counter_storage_update(body: StorageUpdateBody, request: Request, sess: dict = Depends(require_counter)):
    updates: dict[str, str] = {}
    for key, val in (
        ("uploads_dir", body.uploads_dir.strip()),
        ("exchange_dir", body.exchange_dir.strip()),
        ("dropzone_dir", body.dropzone_dir.strip()),
    ):
        if not val:
            updates[key] = ""
            continue
        p = Path(val).expanduser()
        if not p.is_absolute():
            raise HTTPException(status_code=400, detail=f"Please enter a full folder path for {key} (e.g. D:\\CafeFiles\\Uploads).")
        try:
            p.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Cannot create folder '{val}': {e}")
        updates[key] = str(p)
    db.update_settings(updates)
    db.log_audit(_actor_label(sess), "storage_paths_updated", f"Updated save folders: {updates}", request.client.host if request.client else "")
    return await counter_storage_get(sess)


@app.post("/api/counter/storage/open")
async def counter_storage_open(body: StorageOpenBody, _sess: dict = Depends(require_counter)):
    import os
    mapping = {
        "uploads": _uploads_dir(),
        "exchange": _exchange_dir(),
        "dropzone": _dropzone_dir(),
        "temp": TEMP_DIR,
        "data": DATA_DIR,
    }
    if body.folder == "watch":
        wf = str(db.get_settings().get("watch_folder") or "").strip()
        if not wf:
            raise HTTPException(status_code=400, detail="Set a Watched Folder path first.")
        mapping["watch"] = Path(wf).expanduser()
    target = mapping.get(body.folder)
    if target is None:
        raise HTTPException(status_code=400, detail="Unknown folder.")
    target.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        try:
            os.startfile(str(target))  # type: ignore[attr-defined]
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Could not open Explorer: {e}")
    return {"ok": True, "path": str(target)}


# ---------- Watched Folder Auto-Print (CorelDRAW / Photoshop / External Exports) ----------
@app.get("/api/counter/watched-folder")
async def counter_watch_get(_sess: dict = Depends(require_counter)):
    s = db.get_settings()
    return {
        "watch_folder": str(s.get("watch_folder") or ""),
        "watch_enabled": bool(s.get("watch_enabled", False)),
        "watch_auto_print": bool(s.get("watch_auto_print", False)),
        "watch_color_mode": str(s.get("watch_color_mode") or "bw"),
    }


@app.put("/api/counter/watched-folder")
async def counter_watch_update(body: WatchedFolderBody, request: Request, sess: dict = Depends(require_counter)):
    folder = body.watch_folder.strip()
    if folder:
        p = Path(folder).expanduser()
        if not p.is_absolute():
            raise HTTPException(status_code=400, detail="Enter a full folder path (e.g. D:\\CorelExports).")
        try:
            p.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Cannot access/create folder: {e}")
        folder = str(p)
    elif body.watch_enabled:
        raise HTTPException(status_code=400, detail="Enter a folder path before enabling Watched Folder.")
    db.update_settings({
        "watch_folder": folder,
        "watch_enabled": bool(body.watch_enabled),
        "watch_auto_print": bool(body.watch_auto_print),
        "watch_color_mode": "color" if body.watch_color_mode == "color" else "bw",
    })
    db.log_audit(_actor_label(sess), "watched_folder_updated", f"enabled={body.watch_enabled} auto_print={body.watch_auto_print} dir={folder}", request.client.host if request.client else "")
    return await counter_watch_get(sess)


@app.get("/api/counter/staff-qr")
async def counter_staff_qr(_sess: dict = Depends(require_owner)):
    png = _make_qr_png(_staff_url())
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.get("/api/counter/kiosk-qr-wifi")
async def counter_kiosk_qr_wifi(_sess: dict = Depends(require_owner)):
    png = _make_qr_png(_kiosk_url())
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.get("/api/counter/viewer/page/{source_type}/{item_id}")
async def counter_viewer_page(
    source_type: str,
    item_id: str,
    page: int = 0,
    max_width: int = Query(1800, ge=400, le=2600),
    rotate: int = Query(0),
    format: str = Query("png"),
    _sess: dict = Depends(require_counter),
):
    import base64
    from PIL import Image
    obj, p, st = _resolve_prep_item(source_type, item_id)
    if not p.is_file():
        raise HTTPException(status_code=404, detail="This file was already deleted or wiped for privacy.")
    pw = _get_pdf_pw(st, obj["id"])
    png = await asyncio.to_thread(print_engine.render_preview_png, p, page, max_width, pw)
    im = Image.open(io.BytesIO(png)).convert("RGB")
    deg = int(rotate or 0) % 360
    if deg in (90, 180, 270):
        im = im.rotate(-deg, expand=True)
    w, h = im.size
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    out_bytes = buf.getvalue()
    if str(format or "").lower() == "json":
        b64 = base64.b64encode(out_bytes).decode("ascii")
        return JSONResponse(
            {
                "ok": True,
                "data_url": f"data:image/png;base64,{b64}",
                "width": w,
                "height": h,
                "page": int(page),
                "rotate": deg,
            },
            headers={"Cache-Control": "no-store"},
        )
    return Response(content=out_bytes, media_type="image/png", headers={"Cache-Control": "no-store"})


class ViewerUnlockBody(BaseModel):
    source_type: str
    item_id: str
    password: str


@app.post("/api/counter/viewer/unlock")
async def counter_viewer_unlock(body: ViewerUnlockBody, _sess: dict = Depends(require_counter)):
    """Unlock any password-protected PDF strictly in RAM (disk file stays encrypted!)."""
    obj, p, st = _resolve_prep_item(body.source_type, body.item_id)
    try:
        pages = print_engine.get_document_pages(p, pdf_password=body.password)
    except PermissionError:
        raise HTTPException(status_code=401, detail="Wrong PDF password.")
    _set_pdf_pw(st, obj["id"], body.password)
    return {"ok": True, "pages": pages, "locked_on_disk": True}


class ViewerPrintAreaBody(BaseModel):
    source_type: str
    item_id: str
    page: int = 0
    crop: dict[str, float] | None = None  # normalized {x0,y0,x1,y1} in 0..1
    layout: dict[str, Any] | None = None  # {paper_size, orientation, x_norm, y_norm, w_norm, h_norm, cut_border, rotate_deg}
    printer_name: str = ""
    color_mode: str = "color"
    copies: int = 1
    scale_mode: str = ""
    rotate_deg: int = 0
    pdf_password: str = ""


@app.post("/api/counter/viewer/print-area")
async def counter_viewer_print_area(body: ViewerPrintAreaBody, request: Request, sess: dict = Depends(require_counter)):
    """Print full page OR exact WYSIWYG Crop-to-A4 placed layout at 300 DPI.
    For 'job' items, AUTOMATICALLY approves & marks the order printed/completed!"""
    from PIL import Image
    obj, p, st = _resolve_prep_item(body.source_type, body.item_id)
    pw = _get_pdf_pw(st, obj["id"], body.pdf_password)
    s = db.get_settings()
    chosen_printer = (body.printer_name or "").strip()
    if not chosen_printer:
        if body.color_mode == "color":
            chosen_printer = s.get("default_printer_color") or print_engine.get_default_printer()
        else:
            chosen_printer = s.get("default_printer_bw") or print_engine.get_default_printer()
    if not chosen_printer:
        raise HTTPException(status_code=400, detail="No printer configured. Pick a default printer in 02 PRINTERS.")

    # Render high-res image in RAM (300 DPI target width ~2480px)
    png_bytes = await asyncio.to_thread(print_engine.render_preview_png, p, body.page, 2480, pw)
    im = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    rot = int((body.layout or {}).get("rotate_deg", body.rotate_deg) or 0) % 360
    if rot in (90, 180, 270):
        im = im.rotate(-rot, expand=True)

    area_note = "full page"
    if body.crop and isinstance(body.crop, dict):
        x0 = max(0.0, min(1.0, float(body.crop.get("x0", 0.0))))
        y0 = max(0.0, min(1.0, float(body.crop.get("y0", 0.0))))
        x1 = max(0.0, min(1.0, float(body.crop.get("x1", 1.0))))
        y1 = max(0.0, min(1.0, float(body.crop.get("y1", 1.0))))
        if (x1 - x0) > 0.02 and (y1 - y0) > 0.02:
            iw, ih = im.size
            im = im.crop((int(x0 * iw), int(y0 * ih), int(x1 * iw), int(y1 * ih)))
            area_note = f"crop ({int((x1-x0)*100)}%×{int((y1-y0)*100)}%)"

    eff_color = body.color_mode if body.color_mode in ("bw", "color") else "color"
    copies = max(1, min(50, int(body.copies or 1)))
    tmp_img: Path | None = None
    try:
        if body.layout and isinstance(body.layout, dict):
            lay = body.layout
            paper_size = str(lay.get("paper_size") or "A4").upper()
            orient = "landscape" if str(lay.get("orientation") or "portrait").lower() == "landscape" else "portrait"
            sheet = await asyncio.to_thread(
                print_engine.compose_layout_sheet,
                im,
                paper_size,
                orient,
                float(lay.get("x_norm", 0.05)),
                float(lay.get("y_norm", 0.05)),
                float(lay.get("w_norm", 0.90)),
                float(lay.get("h_norm", 0.90)),
                bool(lay.get("cut_border", False)),
                eff_color,
            )
            area_note = f"{paper_size} {orient} layout"
            sheets, _is_virt = await asyncio.to_thread(
                print_engine.print_composed_sheet_silent,
                sheet,
                f"TrayBeam - {obj['filename'][:28]} (p{body.page + 1})",
                chosen_printer,
                copies,
                eff_color,
                TEMP_DIR,
                BASE_DIR,
            )
        else:
            tmp_img = TEMP_DIR / f"crop_{uuid.uuid4().hex}.png"
            im.save(tmp_img, format="PNG")
            eff_scale = (
                "actual"
                if str(body.scale_mode or s.get("print_scale_mode") or "fit").strip().lower() == "actual"
                else "fit"
            )
            sheets, _is_virt = await asyncio.to_thread(
                print_engine.print_job_silent,
                tmp_img,
                f"TrayBeam - {obj['filename'][:28]} (p{body.page + 1})",
                chosen_printer,
                copies,
                eff_color,
                "all",
                "auto",
                False,
                1,
                TEMP_DIR,
                None,
                eff_scale,
                BASE_DIR,
            )
        ok, msg = True, f"Sent {sheets} sheet(s) to {chosen_printer}"
    except Exception as e:
        ok, msg = False, str(e)
    finally:
        if tmp_img is not None:
            secure_delete(tmp_img)

    if not ok:
        raise HTTPException(status_code=500, detail=msg)

    # AUTO-APPROVE job directly when printed from Viewer!
    updated_job = None
    if st == "job":
        updated_job = db.update_job(
            obj["id"],
            status="completed",
            printer_name=chosen_printer,
            approved_by=_actor_label(sess),
            status_message=f"Printed {area_note} (page {body.page + 1}) directly from Viewer.",
        )
        if updated_job:
            _notify_job(updated_job)

    db.log_audit(
        _actor_label(sess),
        "viewer_print_area",
        f"Printed {area_note} of {obj['filename']} (p{body.page + 1}) on {chosen_printer}",
        request.client.host if request and request.client else "",
    )
    return {"ok": True, "message": f"Sent {area_note} to {chosen_printer}!", "job": updated_job}


@app.get("/s/{store_slug}", include_in_schema=False)
async def serve_store_slug_main(store_slug: str, request: Request, t: str = Query("")):
    """Permanent branded store URL on main app (/s/<store_slug>?t=<secret>)."""
    return await _handle_store_slug(store_slug, request, t)


async def _handle_store_slug(store_slug: str, request: Request, t: str = ""):
    expected = auth.get_kiosk_secret()
    cur_slug = _store_slug()
    if store_slug.strip().lower() not in {cur_slug, expected.lower()}:
        return HTMLResponse("<h2>Store QR not found. Please scan the latest QR at the counter.</h2>", status_code=404)
    if t and t != expected:
        return HTMLResponse("<h2>Counter QR was reset. Please scan the new QR at the print counter.</h2>", status_code=403)
    if not t:
        return HTMLResponse("<h2>Scan the counter QR code to start printing securely.</h2>", status_code=403)
    resp = RedirectResponse(url="/kiosk", status_code=302)
    resp.set_cookie("traybeam_kiosk_ok", expected, max_age=86400 * 30, httponly=True, samesite="lax", secure=_is_request_https(request))
    return resp


def _render_poster_html() -> str:
    import base64
    s = db.get_settings()
    url = _public_kiosk_url()
    wifi_url = _kiosk_url()
    qr_b64 = base64.b64encode(_make_qr_png(url)).decode("ascii")
    wifi_qr_html = ""
    if wifi_url and wifi_url != url:
        w_b64 = base64.b64encode(_make_qr_png(wifi_url)).decode("ascii")
        wifi_label = f"Wi-Fi: <strong>{html.escape(s['wifi_name'])}</strong>" if s.get("wifi_name") else "Local Café Wi-Fi"
        wifi_qr_html = (
            f"<div class='alt-qr'>"
            f"<img src='data:image/png;base64,{w_b64}' alt='Wi-Fi QR' />"
            f"<div><div class='alt-tag'>LARGE FILES / NO 4G?</div>"
            f"<div class='alt-sub'>{wifi_label}</div>"
            f"<div class='alt-url'>{html.escape(wifi_url)}</div></div></div>"
        )
    elif s.get("wifi_name"):
        wifi_qr_html = f"<div class='wifi'>Wi-Fi: <strong>{html.escape(s['wifi_name'])}</strong></div>"
    cur = html.escape(s["currency"])
    shop = html.escape(s.get("shop_name") or "Print & Cyber Cafe")
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Counter QR Poster - {shop} | TrayBeam</title>
<style>
*{{box-sizing:border-box}}
body{{margin:0;font-family:"Segoe UI",Arial,sans-serif;background:#e8e6e1;color:#14171c;display:flex;justify-content:center;padding:24px}}
.poster{{width:620px;background:#fff;border:6px solid #14171c;padding:0;overflow:hidden;box-shadow:0 18px 46px rgba(0,0,0,.18)}}
.topbar{{background:#14171c;color:#fff;padding:16px 28px;display:flex;justify-content:space-between;align-items:center;border-bottom:5px solid #e04f00}}
.brand{{display:flex;align-items:center;gap:10px}}
.logo-sq{{width:34px;height:34px;background:#e04f00;display:grid;place-items:center;font-weight:900;font-size:17px;letter-spacing:-1px;color:#fff}}
.brand-txt{{line-height:1.1}}
.brand-name{{font-size:17px;font-weight:900;letter-spacing:.08em}}
.brand-sub{{font-size:10px;letter-spacing:.12em;color:#d0d4dc;text-transform:uppercase}}
.badge{{background:#e04f00;color:#fff;font-size:10px;font-weight:800;letter-spacing:1.6px;padding:6px 11px;text-transform:uppercase}}
.body{{padding:28px 34px 24px;text-align:center}}
.eyebrow{{font-size:11px;font-weight:800;letter-spacing:2px;color:#e04f00;text-transform:uppercase;margin-bottom:6px}}
h1{{margin:0;font-size:32px;line-height:1.1;letter-spacing:-0.6px;color:#14171c}}
.sub{{color:#4b5563;font-size:14px;margin:7px 0 18px}}
.qr-frame{{display:inline-block;border:4px solid #14171c;padding:12px;background:#fff;margin-bottom:10px}}
.qr{{width:260px;height:260px;display:block}}
.url{{font-family:Consolas,monospace;font-size:12px;font-weight:700;background:#f3f1ec;border:1px solid #d5d0c6;padding:6px 11px;display:inline-block;word-break:break-all;margin-bottom:14px}}
.steps{{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin:6px 0 16px;text-align:left}}
.step{{background:#f6f4ef;border-top:3px solid #e04f00;padding:9px 10px}}
.step b{{display:block;font-size:11px;color:#e04f00;letter-spacing:.08em;margin-bottom:2px}}
.step span{{font-size:11.5px;font-weight:700;color:#14171c}}
.alt-qr{{display:flex;align-items:center;gap:12px;text-align:left;background:#f6f4ef;border:1px solid #d5d0c6;padding:10px 14px;margin:0 0 14px}}
.alt-qr img{{width:72px;height:72px;border:2px solid #14171c;background:#fff;padding:3px;flex-shrink:0}}
.alt-tag{{font-size:10px;font-weight:800;letter-spacing:.08em;color:#e04f00}}
.alt-sub{{font-size:12px;font-weight:700;margin:2px 0}}
.alt-url{{font-family:Consolas,monospace;font-size:10px;color:#4b5563;word-break:break-all}}
.wifi{{font-size:13px;margin:4px 0 14px}}
.rates{{display:grid;grid-template-columns:1fr 1fr;gap:8px;border-top:2px solid #14171c;padding-top:14px;text-align:left}}
.rc{{background:#f3f1ec;padding:10px 12px;display:flex;justify-content:space-between;font-size:13px;font-weight:700}}
.foot{{background:#f3f1ec;border-top:1px solid #d5d0c6;padding:11px 28px;display:flex;justify-content:space-between;align-items:center;font-size:11px;color:#4b5563;font-weight:600}}
.pbtn{{display:block;width:100%;margin-top:16px;padding:12px;background:#14171c;color:#fff;border:none;font-size:14px;font-weight:800;cursor:pointer;letter-spacing:.04em}}
@media print{{body{{background:#fff;padding:0}}.poster{{box-shadow:none;width:100%;max-width:680px}}.pbtn{{display:none}}}}
</style></head><body><div class="poster">
<div class="topbar">
  <div class="brand">
    <div class="logo-sq">TB</div>
    <div class="brand-txt">
      <div class="brand-name">TRAYBEAM</div>
      <div class="brand-sub">Silent Print · Drop Zone · UPI</div>
    </div>
  </div>
  <div class="badge">No App Needed</div>
</div>
<div class="body">
  <div class="eyebrow">Welcome to</div>
  <h1>{shop}</h1>
  <div class="sub">Scan using your phone camera on <strong>4G / 5G</strong> or Café Wi-Fi to print &amp; pay instantly</div>
  <div class="qr-frame"><img class="qr" src="data:image/png;base64,{qr_b64}" alt="Counter QR Code"/></div>
  <div><span class="url">{html.escape(url)}</span></div>
  <div style="margin:-6px 0 14px;display:inline-flex;align-items:center;gap:8px;background:#14171c;color:#fff;padding:7px 14px;border-radius:4px;font-size:12px;font-weight:800;letter-spacing:.04em">
    <span>WhatsApp App: <span style="color:#ff7a52">traybeam.in/app</span></span>
    <span style="opacity:.4">|</span>
    <span>CAFÉ PIN: <span style="font-family:Consolas,monospace;font-size:14px;letter-spacing:2px;color:#34d399">{html.escape(_cafe_pin())}</span></span>
  </div>
  <div class="steps">
    <div class="step"><b>STEP 01</b><span>Scan QR &amp; pick PDF or Photo</span></div>
    <div class="step"><b>STEP 02</b><span>Choose B&amp;W / Color &amp; copies</span></div>
    <div class="step"><b>STEP 03</b><span>Pay UPI / Cash &amp; collect print</span></div>
  </div>
  {wifi_qr_html}
  <div class="rates">
    <div class="rc"><span>A4 Black &amp; White</span><span>{cur}{s['rate_bw_a4']:.2f}</span></div>
    <div class="rc"><span>A4 Color</span><span>{cur}{s['rate_color_a4']:.2f}</span></div>
    <div class="rc"><span>A3 Black &amp; White</span><span>{cur}{s['rate_bw_a3']:.2f}</span></div>
    <div class="rc"><span>A3 Color</span><span>{cur}{s['rate_color_a3']:.2f}</span></div>
  </div>
  <div style="margin-top:10px;font-size:11.5px;color:#4b5563">Double-sided discount: <strong>{s['duplex_discount_pct']}%</strong> · Encrypted HTTPS · Files auto-shredded after printing</div>
  <button class="pbtn" onclick="window.print()">🖨 Print Counter Poster (A4)</button>
</div>
<div class="foot">
  <span>Powered by <strong>TrayBeam</strong> · traybeam.in</span>
  <span>Private &amp; Zero Cloud Storage</span>
</div>
</div></body></html>"""


@app.get("/api/launcher/poster", response_class=HTMLResponse)
async def launcher_poster(request: Request):
    _require_loopback(request)
    return HTMLResponse(_render_poster_html(), headers={"Cache-Control": "no-store"})


@app.get("/api/counter/poster", response_class=HTMLResponse)
async def counter_poster(_sess: dict = Depends(require_owner)):
    return HTMLResponse(_render_poster_html(), headers={"Cache-Control": "no-store"})


# ============================================================
# Owner-Only Admin API (Staff blocked with 403!)
# ============================================================

# Revenue & Reports: now accessible to BOTH Owner & Staff per request!
@app.get("/api/admin/stats")
async def admin_stats(_sess: dict = Depends(require_counter)):
    s = db.get_settings()
    return {"currency": s["currency"], "stats": db.get_revenue_stats()}


@app.get("/api/admin/settings")
async def admin_get_settings(_sess: dict = Depends(require_owner)):
    return {
        "settings": db.get_settings(),
        "kiosk_url": _kiosk_url(),
        "sessions": auth.list_sessions(),
    }


@app.patch("/api/admin/settings")
async def admin_update_settings(request: Request, sess: dict = Depends(require_owner)):
    body = await request.json()
    updated = db.update_settings(body if isinstance(body, dict) else {})
    db.log_audit(sess["role"], "settings_updated", f"Updated keys: {', '.join(list(body.keys())[:8])}", request.client.host if request.client else "")
    return {"ok": True, "settings": updated}


@app.put("/api/admin/printers")
async def admin_save_printer(body: PrinterConfigBody, request: Request, sess: dict = Depends(require_counter)):
    db.upsert_printer_config(body.name, body.role, body.enabled, body.paper_sizes)
    db.log_audit(_actor_label(sess), "printer_config", f"Set {body.name} role={body.role} enabled={body.enabled}", request.client.host if request.client else "")
    return {"ok": True, "printers": print_engine.list_printers(db.get_printer_configs())}


# ---------- Encrypted One-Click Settings Backup & Restore (Owner Only) ----------
@app.post("/api/admin/backup/export")
async def admin_backup_export(body: BackupExportBody, request: Request, sess: dict = Depends(require_owner)):
    payload = {
        "exported_at": time.time(),
        "org_id": db.get_org_id(),
        "settings": db.get_settings(),
        "printers": db.export_printers_raw(),
        "staff_accounts": db.export_staff_raw(),
    }
    try:
        blob = file_tools.create_encrypted_backup(payload, body.password)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    db.log_audit(_actor_label(sess), "backup_exported", "Exported encrypted settings backup (.lpbackup)", request.client.host if request.client else "")
    fname = f"traybeam_cafe_backup_{datetime.datetime.now().strftime('%Y%m%d_%H%M')}.lpbackup"
    return Response(
        content=blob,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{fname}"', "Cache-Control": "no-store"},
    )


@app.post("/api/admin/backup/restore")
async def admin_backup_restore(
    request: Request,
    file: UploadFile = File(...),
    password: str = Form(...),
    sess: dict = Depends(require_owner),
):
    raw = await file.read(5 * 1024 * 1024)
    try:
        data = file_tools.decrypt_encrypted_backup(raw, password)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    restored = {"settings": 0, "printers": 0, "staff": 0}
    if isinstance(data.get("settings"), dict):
        db.update_settings(data["settings"])
        restored["settings"] = len(data["settings"])
    for pr in (data.get("printers") or []):
        if isinstance(pr, dict) and pr.get("name"):
            sizes = [s.strip() for s in str(pr.get("paper_sizes", "A4,Letter,Legal")).split(",") if s.strip()]
            db.upsert_printer_config(str(pr["name"]), str(pr.get("role", "both")), bool(pr.get("enabled", True)), sizes)
            restored["printers"] += 1
    for st in (data.get("staff_accounts") or []):
        if isinstance(st, dict) and st.get("staff_id") and st.get("pin_hash") and st.get("pin_salt"):
            db.create_or_update_staff(
                str(st["staff_id"]),
                str(st.get("display_name", st["staff_id"])),
                str(st["pin_salt"]),
                str(st["pin_hash"]),
                allow_remote=bool(st.get("allow_remote", False)),
                active=bool(st.get("active", True)),
            )
            restored["staff"] += 1
    db.log_audit(_actor_label(sess), "backup_restored", f"Restored settings/printers/staff: {restored}", request.client.host if request.client else "")
    return {"ok": True, "restored": restored}


# ---------- Multi-Staff Account Management (OWNER ONLY!) ----------
@app.get("/api/admin/staff")
async def admin_list_staff(_sess: dict = Depends(require_owner)):
    return {"staff": db.list_staff()}


@app.post("/api/admin/staff")
async def admin_create_staff(body: StaffCreateBody, request: Request, sess: dict = Depends(require_owner)):
    lst = _require_active_license()
    if not lst.get("allow_staff"):
        raise HTTPException(status_code=403, detail="Staff IDs are not included in the 1-PC Solo plan. Upgrade to 3-PC or 5-PC.")
    sid = body.staff_id.strip().upper()
    existing_staff = db.list_staff()
    is_new = not any(x["staff_id"].upper() == sid for x in existing_staff)
    if is_new and len(existing_staff) >= int(lst.get("max_staff", 0)):
        raise HTTPException(
            status_code=403,
            detail=f"Your {lst.get('plan_name')} plan allows up to {lst.get('max_staff')} Staff ID(s). Upgrade to 5-PC to add more.",
        )
    if not sid or len(sid) < 2:
        raise HTTPException(status_code=400, detail="Staff ID must be at least 2 characters (e.g. S101 or RAHUL).")
    pin = body.pin.strip()
    if not pin.isdigit() or not (4 <= len(pin) <= 8):
        raise HTTPException(status_code=400, detail="PIN must be 4 to 8 digits.")
    salt, h = auth.hash_new_pin(pin)
    created = db.create_or_update_staff(sid, body.display_name, salt, h, allow_remote=body.allow_remote, active=True)
    created.pop("pin_salt", None)
    created.pop("pin_hash", None)
    db.log_audit(_actor_label(sess), "staff_created", f"Created/updated Staff ID {sid} ({body.display_name}) remote={body.allow_remote}", request.client.host if request.client else "")
    return {"ok": True, "staff": created}


@app.patch("/api/admin/staff/{staff_id}")
async def admin_update_staff(staff_id: str, body: StaffUpdateBody, request: Request, sess: dict = Depends(require_owner)):
    existing = db.get_staff(staff_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Staff ID not found.")
    if body.new_pin:
        pin = body.new_pin.strip()
        if not pin.isdigit() or not (4 <= len(pin) <= 8):
            raise HTTPException(status_code=400, detail="PIN must be 4 to 8 digits.")
        salt, h = auth.hash_new_pin(pin)
        db.create_or_update_staff(
            staff_id,
            body.display_name or existing["display_name"],
            salt,
            h,
            allow_remote=existing["allow_remote"] if body.allow_remote is None else body.allow_remote,
            active=existing["active"] if body.active is None else body.active,
        )
    else:
        db.update_staff_flags(staff_id, allow_remote=body.allow_remote, active=body.active, display_name=body.display_name)
    if body.allow_remote is not None:
        auth.update_live_staff_remote(staff_id, body.allow_remote)
    if body.active is False:
        auth.revoke_staff_sessions(staff_id)
    db.log_audit(_actor_label(sess), "staff_updated", f"Updated {staff_id} (remote={body.allow_remote}, active={body.active})", request.client.host if request.client else "")
    return {"ok": True, "staff": db.list_staff()}


@app.delete("/api/admin/staff/{staff_id}")
async def admin_delete_staff(staff_id: str, request: Request, sess: dict = Depends(require_owner)):
    auth.revoke_staff_sessions(staff_id)
    db.delete_staff(staff_id)
    db.log_audit(_actor_label(sess), "staff_deleted", f"Deleted Staff ID {staff_id}", request.client.host if request.client else "")
    return {"ok": True, "staff": db.list_staff()}


@app.post("/api/admin/pin")
async def admin_change_pin(body: PinChangeBody, request: Request, sess: dict = Depends(require_owner)):
    ok, msg = auth.change_pin(body.role, body.new_pin)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    db.log_audit(sess["role"], "pin_changed", f"Changed {body.role} PIN", request.client.host if request.client else "")
    return {"ok": True, "message": msg}


@app.post("/api/admin/rotate-kiosk-qr")
async def admin_rotate_qr(request: Request, sess: dict = Depends(require_owner)):
    auth.rotate_kiosk_secret()
    db.log_audit(sess["role"], "qr_rotated", "Rotated permanent counter QR link", request.client.host if request.client else "")
    return {"ok": True, "kiosk_url": _kiosk_url()}


@app.post("/api/admin/wipe-expired")
async def admin_wipe_expired(request: Request, sess: dict = Depends(require_owner)):
    expired = db.list_unwiped_expired(0.0)
    count = 0
    for job in expired:
        allowed, deleted = _safe_delete_in_dir(Path(job["stored_path"]), _uploads_dir(), UPLOADS_DIR)
        if allowed and deleted:
            _clear_job_pdf_password(job["id"])
            db.update_job(job["id"], wiped=True)
            count += 1
    for ex in db.list_expired_exchange(0.0):
        allowed, deleted = _safe_delete_in_dir(Path(ex["stored_path"]), _exchange_dir(), EXCHANGE_DIR)
        if allowed and deleted:
            db.mark_exchange_wiped(ex["id"])
            count += 1
    db.log_audit(sess["role"], "wipe_completed", f"Manually shredded {count} finished customer file(s)", request.client.host if request.client else "")
    return {"ok": True, "wiped": count}


@app.get("/api/admin/audit")
async def admin_audit(_sess: dict = Depends(require_owner)):
    return {"logs": db.list_audit_logs(120)}


# ============================================================
# Software & Website Update System (Owner Only)
# Server-controlled notice_id anti-nag + HTTPS static UI updater
# ============================================================

def _make_ssl_ctx() -> ssl.SSLContext:
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def _parse_version_tuple(ver: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", str(ver or ""))
    return tuple(int(x) for x in nums[:4]) if nums else (0,)


def _https_fetch_bytes(url: str, timeout: float = 8.0, max_bytes: int = 2_500_000) -> bytes:
    clean = str(url or "").strip()
    if not clean.startswith("https://"):
        raise ValueError("Update URL must use HTTPS.")
    req = urllib.request.Request(
        clean,
        headers={"User-Agent": f"TrayBeam-Cafe/{APP_VERSION}", "Cache-Control": "no-cache"},
    )
    with urllib.request.urlopen(req, timeout=timeout, context=_make_ssl_ctx()) as resp:
        data = resp.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError("Update payload exceeded safety size limit.")
    return data


def _fetch_update_manifest(force: bool = False) -> tuple[dict[str, Any] | None, str, str]:
    s = db.get_settings()
    feed_url = str(s.get("update_feed_url") or "").strip() or DEFAULT_UPDATE_FEED_URL
    now = time.time()
    if (
        not force
        and _update_cache["manifest"] is not None
        and _update_cache["feed_url"] == feed_url
        and (now - _update_cache["ts"]) < 600
    ):
        return _update_cache["manifest"], feed_url, ""
    try:
        raw = _https_fetch_bytes(feed_url, timeout=8.0, max_bytes=100_000)
        manifest = json.loads(raw.decode("utf-8"))
        if not isinstance(manifest, dict):
            raise ValueError("Invalid update manifest format.")
        _update_cache.update({"ts": now, "feed_url": feed_url, "manifest": manifest, "error": ""})
        if isinstance(manifest.get("plans"), dict):
            lic.set_remote_plans(manifest["plans"])
        db.update_settings({"last_update_check": now})
        return manifest, feed_url, ""
    except Exception as exc:
        err = f"Could not reach update server: {exc}"
        _update_cache.update({"ts": now, "feed_url": feed_url, "error": err})
        return _update_cache["manifest"], feed_url, err


def _build_update_status(manifest: dict[str, Any] | None, feed_url: str, err: str) -> dict[str, Any]:
    s = db.get_settings()
    dismissed_id = str(s.get("dismissed_update_notice") or "").strip()
    applied_web_notice = str(s.get("applied_web_notice") or "").strip()
    last_check = float(s.get("last_update_check") or 0.0)
    msix_mode = is_msix()
    store_id = get_store_product_id()
    store_url = f"ms-windows-store://pdp/?productid={store_id}" if store_id else ""
    if msix_mode:
        # Microsoft Store owns binary updates automatically (Store certification forbids
        # external EXE installers or self-modifying package code inside MSIX installs).
        latest_ver = str((manifest or {}).get("version") or APP_VERSION).strip()
        notice_id = str((manifest or {}).get("notice_id") or "").strip()[:80]
        return {
            "install_mode": "msix",
            "is_msix": True,
            "store_product_id": store_id,
            "store_url": store_url,
            "current_version": APP_VERSION,
            "latest_version": latest_ver,
            "notice_id": notice_id,
            "released_at": str((manifest or {}).get("released_at") or "").strip(),
            "notes": str((manifest or {}).get("notes") or "").strip()[:800],
            "download_url": "",
            "virustotal_url": "",
            "web_base_url": "",
            "web_files": [],
            "app_update_available": False,
            "web_update_available": False,
            "update_available": False,
            "should_notify": False,
            "dismissed": False,
            "dismissed_notice_id": dismissed_id,
            "applied_web_notice": applied_web_notice,
            "feed_url": feed_url,
            "last_check": last_check,
            "error": err,
        }
    if not manifest:
        return {
            "install_mode": "standalone",
            "is_msix": False,
            "store_product_id": store_id,
            "store_url": store_url,
            "current_version": APP_VERSION,
            "latest_version": APP_VERSION,
            "notice_id": "",
            "released_at": "",
            "notes": "",
            "download_url": "",
            "web_base_url": "",
            "web_files": [],
            "app_update_available": False,
            "web_update_available": False,
            "update_available": False,
            "should_notify": False,
            "dismissed": False,
            "dismissed_notice_id": dismissed_id,
            "applied_web_notice": applied_web_notice,
            "feed_url": feed_url,
            "last_check": last_check,
            "error": err,
        }
    latest_ver = str(manifest.get("version") or APP_VERSION).strip()
    notice_id = str(manifest.get("notice_id") or latest_ver).strip()[:80]
    ver_newer = _parse_version_tuple(latest_ver) > _parse_version_tuple(APP_VERSION)
    web_newer = (
        (not ver_newer)
        and bool(notice_id)
        and (notice_id != f"{APP_VERSION}-r1")
        and (notice_id != applied_web_notice)
    )
    has_push = ver_newer or web_newer
    dismissed = bool(notice_id) and (notice_id == dismissed_id)
    should_notify = has_push and not dismissed
    web_files = [
        f for f in (manifest.get("web_files") or [])
        if isinstance(f, str) and f in ALLOWED_WEB_UPDATE_FILES
    ]
    dl_url = str(manifest.get("download_url") or "").strip()
    if dl_url and not dl_url.startswith("https://"):
        dl_url = ""
    wb_url = str(manifest.get("web_base_url") or "").strip().rstrip("/")
    if wb_url and not wb_url.startswith("https://"):
        wb_url = ""
    vt_url = str(manifest.get("virustotal_url") or "").strip()
    if vt_url and not vt_url.startswith("https://"):
        vt_url = ""
    return {
        "install_mode": "standalone",
        "is_msix": False,
        "store_product_id": store_id,
        "store_url": store_url,
        "current_version": APP_VERSION,
        "latest_version": latest_ver,
        "notice_id": notice_id,
        "released_at": str(manifest.get("released_at") or "").strip(),
        "notes": str(manifest.get("notes") or "").strip()[:800],
        "download_url": dl_url,
        "virustotal_url": vt_url,
        "web_base_url": wb_url,
        "web_files": web_files,
        "app_update_available": bool(ver_newer),
        "web_update_available": bool(web_newer),
        "update_available": bool(has_push),
        "should_notify": bool(should_notify),
        "dismissed": dismissed,
        "dismissed_notice_id": dismissed_id,
        "applied_web_notice": applied_web_notice,
        "feed_url": feed_url,
        "last_check": last_check,
        "error": err,
    }


class UpdateDismissBody(BaseModel):
    notice_id: str


class UpdateFeedBody(BaseModel):
    feed_url: str = ""


@app.get("/api/admin/updates/status")
async def admin_updates_status(check: int = Query(0, ge=0, le=1), _sess: dict = Depends(require_owner)):
    manifest, feed_url, err = await asyncio.to_thread(_fetch_update_manifest, bool(check))
    return _build_update_status(manifest, feed_url, err)


@app.post("/api/admin/updates/dismiss")
async def admin_updates_dismiss(body: UpdateDismissBody, request: Request, sess: dict = Depends(require_owner)):
    nid = str(body.notice_id or "").strip()[:80]
    if not nid:
        raise HTTPException(status_code=400, detail="Missing notice_id.")
    db.update_settings({"dismissed_update_notice": nid})
    db.log_audit(sess["role"], "update_dismissed", f"Dismissed update notice '{nid}' (will not prompt until next server push)", request.client.host if request.client else "")
    return {"ok": True, "dismissed_notice_id": nid}


@app.put("/api/admin/updates/feed")
async def admin_updates_feed(body: UpdateFeedBody, request: Request, sess: dict = Depends(require_owner)):
    raw = str(body.feed_url or "").strip()
    if raw and not raw.startswith("https://"):
        raise HTTPException(status_code=400, detail="Update feed URL must start with https://")
    db.update_settings({"update_feed_url": raw})
    _update_cache.update({"ts": 0.0, "feed_url": "", "manifest": None, "error": ""})
    db.log_audit(sess["role"], "update_feed_changed", f"Set update feed to {raw or 'default'}", request.client.host if request.client else "")
    return {"ok": True, "feed_url": raw or DEFAULT_UPDATE_FEED_URL}


@app.post("/api/admin/updates/open-store")
async def admin_updates_open_store(_sess: dict = Depends(require_owner)):
    store_id = get_store_product_id()
    if not store_id:
        return {
            "ok": False,
            "configured": False,
            "message": "Microsoft Store Product ID is not configured yet (set store_product_id in store_config.json after reserving TrayBeam in Partner Center).",
        }
    uri = f"ms-windows-store://pdp/?productid={store_id}"
    try:
        if os.name == "nt":
            os.startfile(uri)  # type: ignore[attr-defined]
        else:
            import webbrowser
            webbrowser.open(uri)
        return {"ok": True, "configured": True, "store_url": uri, "message": "Opened Microsoft Store page for TrayBeam."}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not open Microsoft Store: {exc}")


@app.get("/api/admin/third-party-notices")
async def admin_third_party_notices(_sess: dict = Depends(require_counter)):
    for root in (RESOURCE_DIR, get_app_dir(), BASE_DIR):
        p = root / "licenses" / "THIRD_PARTY_NOTICES.txt"
        if p.is_file():
            return {"ok": True, "text": p.read_text(encoding="utf-8", errors="replace")}
    return {
        "ok": True,
        "text": "TrayBeam Cyber Café is proprietary commercial software.\nThird-party components: see https://traybeam.in/notices",
    }


@app.post("/api/admin/updates/apply-web")
async def admin_updates_apply_web(request: Request, sess: dict = Depends(require_owner)):
    if is_msix():
        raise HTTPException(
            status_code=403,
            detail="Updates for the Microsoft Store edition are managed automatically by the Microsoft Store.",
        )

    def _do_apply() -> dict[str, Any]:
        manifest, _feed_url, err = _fetch_update_manifest(True)
        if not manifest:
            raise ValueError(err or "Could not load update manifest.")
        wb_url = str(manifest.get("web_base_url") or "").strip().rstrip("/")
        if not wb_url.startswith("https://"):
            raise ValueError("Manifest web_base_url must use HTTPS.")
        files = [
            f for f in (manifest.get("web_files") or [])
            if isinstance(f, str) and f in ALLOWED_WEB_UPDATE_FILES
        ]
        if not files:
            raise ValueError("No valid web UI files listed in update manifest.")
        staged: list[tuple[str, bytes]] = []
        for fname in files:
            data = _https_fetch_bytes(f"{wb_url}/{fname}", timeout=12.0, max_bytes=2_000_000)
            if len(data) < 64:
                raise ValueError(f"Downloaded file '{fname}' is unexpectedly small or empty.")
            text_head = data[:512].decode("utf-8", errors="ignore").lower()
            if fname.endswith(".html") and "<html" not in text_head and "<!doctype" not in text_head:
                raise ValueError(f"File '{fname}' failed HTML validation.")
            staged.append((fname, data))
        updated: list[str] = []
        for fname, data in staged:
            dest = (STATIC_DIR / fname).resolve()
            if dest.parent != STATIC_DIR.resolve():
                raise ValueError(f"Refused invalid destination path for '{fname}'.")
            tmp = dest.with_suffix(dest.suffix + ".upd_tmp")
            tmp.write_bytes(data)
            os.replace(tmp, dest)
            updated.append(fname)
        return {
            "ok": True,
            "version": str(manifest.get("version") or APP_VERSION),
            "notice_id": str(manifest.get("notice_id") or ""),
            "updated": updated,
        }

    try:
        res = await asyncio.to_thread(_do_apply)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    applied_nid = str(res.get("notice_id") or "").strip()[:80]
    if applied_nid:
        db.update_settings({"applied_web_notice": applied_nid, "dismissed_update_notice": applied_nid})
    _update_cache.update({"ts": 0.0, "feed_url": "", "manifest": None, "error": ""})
    db.log_audit(
        sess["role"],
        "web_ui_updated",
        f"Updated {len(res['updated'])} web UI file(s) from feed (v{res['version']}): {', '.join(res['updated'])}",
        request.client.host if request.client else "",
    )
    return res


@app.get("/api/admin/report.csv")
async def admin_report_csv(days: int = Query(30, ge=1, le=365), _sess: dict = Depends(require_counter)):
    jobs = db.export_jobs_range(days)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Ticket", "Date", "Customer", "File", "Pages", "Copies", "Color", "Size", "Duplex", "N-Up", "Printer", "Status", "Paid", "Price", "Currency", "Wiped"])
    for j in jobs:
        dt = datetime.datetime.fromtimestamp(j["created_at"]).strftime("%Y-%m-%d %H:%M")
        w.writerow([j["ticket_no"], dt, j["customer_name"], j["filename"], j["billable_pages"], j["copies"], j["color_mode"], j["paper_size"], j["duplex"], j["nup"], j["printer_name"], j["status"], j["paid"], f"{j['price']:.2f}", j["currency"], j["wiped"]])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="traybeam_cafe_report_{days}d.csv"'},
    )


@app.get("/api/admin/report.html", response_class=HTMLResponse)
async def admin_report_html(days: int = Query(30, ge=1, le=365), _sess: dict = Depends(require_counter)):
    s = db.get_settings()
    stats = db.get_revenue_stats()
    jobs = db.export_jobs_range(days)[:100]
    cur = html.escape(s["currency"])
    rows_html = "".join(
        f"<tr><td>#{j['ticket_no']}</td><td>{datetime.datetime.fromtimestamp(j['created_at']).strftime('%m-%d %H:%M')}</td>"
        f"<td>{html.escape(j['customer_name'])}</td><td>{html.escape(j['filename'][:28])}</td>"
        f"<td>{j['billable_pages']}×{j['copies']} ({j['color_mode'].upper()})</td><td>{j['status']}</td>"
        f"<td>{'Yes' if j['paid'] else 'No'}</td><td style='text-align:right'>{cur}{j['price']:.2f}</td></tr>"
        for j in jobs
    )
    return HTMLResponse(f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>{html.escape(s['shop_name'])} - Print Report</title>
<style>
body{{font-family:"Segoe UI",Arial,sans-serif;padding:28px;color:#111;max-width:960px;margin:auto}}
.kpis{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:18px 0}}
.kpi{{border:1px solid #ddd;padding:14px;background:#f8f6f2}}
.kpi span{{font-size:11px;color:#555;display:block}}.kpi strong{{font-size:22px}}
table{{width:100%;border-collapse:collapse;font-size:12px}}
th,td{{border-bottom:1px solid #ddd;padding:8px;text-align:left}}
@media print{{.pbtn{{display:none}}}}
</style></head><body>
<h1>{html.escape(s['shop_name'])} — Print Revenue Report ({days}d)</h1>
<div class="kpis">
  <div class="kpi"><span>Today Revenue</span><strong>{cur}{stats['today']['total_revenue']:.2f}</strong></div>
  <div class="kpi"><span>7-Day Revenue</span><strong>{cur}{stats['week']['total_revenue']:.2f}</strong></div>
  <div class="kpi"><span>Month Revenue</span><strong>{cur}{stats['month']['total_revenue']:.2f}</strong></div>
  <div class="kpi"><span>Unpaid Completed</span><strong>{cur}{stats['month']['unpaid_revenue']:.2f}</strong></div>
</div>
<table><thead><tr><th>Ticket</th><th>Time</th><th>Customer</th><th>File</th><th>Details</th><th>Status</th><th>Paid</th><th style="text-align:right">Price</th></tr></thead>
<tbody>{rows_html}</tbody></table>
<button class="pbtn" style="margin-top:18px;padding:10px 20px" onclick="window.print()">Print / Save as PDF</button>
</body></html>""")


# ============================================================
# Owner-Only Core PC Features (Telemetry, Remote, Dropzone, Clipboard)
# Strictly blocked for Customers (401) & Staff (403)!
# ============================================================

class OwnerRemoteActionBody(BaseModel):
    type: str
    button: str = "left"
    double: bool = False
    nx: float | None = None
    ny: float | None = None
    dx: float = 0.0
    dy: float = 0.0
    down: bool | None = None
    text: str = ""
    press_enter: bool = False
    key: str = ""
    hotkey: str = ""
    ctrl: bool = False
    shift: bool = False
    alt: bool = False
    meta: bool = False
    action: str = ""
    volume: int = 50
    app: str = ""
    confirm: bool = False


class OwnerClipBody(BaseModel):
    text: str


class OwnerClipPeerBody(BaseModel):
    target_ip: str
    text: str


class KillProcessBody(BaseModel):
    pid: int


def _exec_owner_remote(body: OwnerRemoteActionBody) -> tuple[bool, str]:
    t = body.type.lower().strip()
    if t == "move_rel":
        remote_control.mouse_move_relative(body.dx, body.dy)
        return True, "ok"
    if t == "move_abs" and body.nx is not None and body.ny is not None:
        remote_control.mouse_move_normalized(body.nx, body.ny)
        return True, "ok"
    if t == "click":
        remote_control.mouse_click(button=body.button, double=body.double, nx=body.nx, ny=body.ny)
        return True, "ok"
    if t == "mouse_state" and body.down is not None:
        remote_control.mouse_button_state(body.button, body.down)
        return True, "ok"
    if t == "scroll":
        remote_control.mouse_scroll(body.dy, body.dx)
        return True, "ok"
    if t == "text":
        remote_control.keyboard_type(body.text, press_enter=body.press_enter)
        return True, "typed"
    if t == "key":
        ok = remote_control.keyboard_press(body.key)
        return ok, "ok" if ok else "Unsupported key"
    if t == "hotkey":
        ok = remote_control.keyboard_hotkey(body.hotkey)
        return ok, "ok" if ok else "Unsupported hotkey"
    if t == "raw_key":
        ok = remote_control.keyboard_send_raw_key(body.key, body.ctrl, body.shift, body.alt, body.meta)
        return ok, "ok"
    if t == "media":
        return remote_control.media_action(body.action)
    if t == "volume":
        return remote_control.set_system_volume_percent(body.volume)
    if t == "launch":
        return remote_control.launch_app(body.app)
    if t == "power":
        if body.action in {"shutdown", "restart", "sleep"} and not body.confirm:
            return False, "Confirmation required."
        return remote_control.system_power_action(body.action)
    return False, f"Unknown action: {t}"


@app.get("/api/owner/telemetry")
async def owner_telemetry(_sess: dict = Depends(require_owner)):
    return remote_control.get_system_telemetry()


@app.get("/api/owner/processes")
async def owner_processes(_sess: dict = Depends(require_owner)):
    return {"processes": remote_control.list_top_processes(18)}


@app.post("/api/owner/processes/kill")
async def owner_kill_process(body: KillProcessBody, request: Request, _sess: dict = Depends(require_owner)):
    ok, msg = remote_control.terminate_process(body.pid)
    db.log_audit("owner", "kill_process", msg, request.client.host if request.client else "")
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"ok": True, "message": msg}


@app.post("/api/owner/remote/action")
async def owner_remote_action(body: OwnerRemoteActionBody, _sess: dict = Depends(require_remote)):
    ok, msg = await asyncio.to_thread(_exec_owner_remote, body)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"ok": True, "message": msg}


@app.get("/api/owner/remote/screenshot")
async def owner_remote_screenshot(width: int = 1280, quality: int = 75, _sess: dict = Depends(require_remote)):
    try:
        jpeg = await asyncio.to_thread(remote_control.capture_screen_jpeg, width, quality, True)
        return Response(content=jpeg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"PC screen unavailable (is it locked?): {e}")


@app.get("/api/owner/peers")
async def owner_peers(_sess: dict = Depends(require_counter)):
    return {"peers": discovery.list_peers()}


def _owner_dropzone_list() -> list[dict[str, Any]]:
    dz = _dropzone_dir()
    items = []
    for p in dz.iterdir():
        if p.is_file() and not p.name.startswith("."):
            st = p.stat()
            items.append({"name": p.name, "size": st.st_size, "modified": st.st_mtime})
    items.sort(key=lambda x: x["modified"], reverse=True)
    return items


@app.get("/api/owner/dropzone")
async def owner_dropzone_get(_sess: dict = Depends(require_counter)):
    return {"files": _owner_dropzone_list(), "folder": str(_dropzone_dir())}


@app.get("/api/security/scanner-status")
async def api_scanner_status(request: Request):
    ip = request.client.host if request.client else ""
    sess = _get_session(request)
    if ip not in {"127.0.0.1", "::1", "localhost"} and (not sess or sess["role"] not in {"owner", "staff"}):
        raise HTTPException(status_code=401, detail="Authentication required.")
    return malware_scanner_status()


@app.post("/api/owner/dropzone/upload")
async def owner_dropzone_upload(files: list[UploadFile] = File(...), request: Request = None, sess: dict = Depends(require_counter)):
    dz = _dropzone_dir()
    uploaded = []
    errors = []
    scan_engines: set[str] = set()
    for f in files:
        head = await f.read(4096)
        ok, res = validate_upload(f.filename or "", head)
        if not ok:
            errors.append(f"{f.filename}: {res}")
            continue
        target = dz / res
        if target.exists():
            stem, suf = Path(res).stem, Path(res).suffix
            i = 1
            while target.exists():
                target = dz / f"{stem} ({i}){suf}"
                i += 1
        with open(target, "wb") as out:
            out.write(head)
            while True:
                chunk = await f.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
        scan = await asyncio.to_thread(scan_file_for_malware, target)
        if not scan["clean"]:
            secure_delete(target)
            errors.append(f"{f.filename}: {scan['reason']}")
            db.log_audit(_actor_label(sess), "malware_blocked", f"Blocked PC dropzone file '{f.filename}' ({scan['engine']}): {scan['reason']}", request.client.host if request and request.client else "")
            continue
        scan_engines.add(scan["engine"])
        uploaded.append(target.name)
    return {
        "ok": bool(uploaded),
        "uploaded": uploaded,
        "errors": errors,
        "scan_engine": ", ".join(sorted(scan_engines)) or "Windows Defender + Heuristics",
        "files": _owner_dropzone_list(),
    }


@app.post("/api/owner/dropzone/upload-folder")
async def owner_dropzone_upload_folder(
    files: list[UploadFile] = File(...),
    folder_name: str = Form("Folder"),
    rel_paths: list[str] = Form([]),
    request: Request = None,
    sess: dict = Depends(require_counter),
):
    """Instantly zip an uploaded folder (preserving nested subfolder paths) into ONE 1-click downloadable .zip."""
    import tempfile
    import zipfile

    dz = _dropzone_dir()
    safe_folder = sanitize_filename(Path(folder_name or "Folder").name).strip(" .") or "Folder"
    if safe_folder.lower().endswith(".zip"):
        safe_folder = safe_folder[:-4] or "Folder"
    zip_target = dz / f"{safe_folder}.zip"
    if zip_target.exists():
        i = 1
        while zip_target.exists():
            zip_target = dz / f"{safe_folder} ({i}).zip"
            i += 1

    def _clean_rel(raw_rel: str, fallback: str) -> str:
        norm = (raw_rel or fallback).replace("\\", "/").lstrip("/")
        parts = [p for p in norm.split("/") if p and p not in (".", "..") and ":" not in p]
        if not parts:
            parts = [sanitize_filename(fallback)]
        else:
            parts = [sanitize_filename(p) if i == len(parts) - 1 else re.sub(r"[^A-Za-z0-9._ -]", "_", p).strip(" .") or "sub" for i, p in enumerate(parts)]
        return "/".join(parts)

    packed = 0
    blocked: list[str] = []
    with tempfile.TemporaryDirectory() as tmpd:
        tmp_root = Path(tmpd)
        tmp_zip = tmp_root / "bundle.zip"
        with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as zf:
            for idx, f in enumerate(files):
                raw_name = f.filename or f"file_{idx}"
                rel_raw = rel_paths[idx] if idx < len(rel_paths) else raw_name
                arc_name = _clean_rel(rel_raw, raw_name)
                tmp_file = tmp_root / f"item_{idx}"
                with open(tmp_file, "wb") as out:
                    while True:
                        chunk = await f.read(1024 * 1024)
                        if not chunk:
                            break
                        out.write(chunk)
                scan = await asyncio.to_thread(scan_file_for_malware, tmp_file)
                if not scan["clean"]:
                    blocked.append(f"{arc_name}: {scan['reason']}")
                    db.log_audit(_actor_label(sess), "malware_blocked", f"Blocked folder item '{arc_name}' ({scan['engine']}): {scan['reason']}", request.client.host if request and request.client else "")
                    tmp_file.unlink(missing_ok=True)
                    continue
                zf.write(tmp_file, arcname=arc_name)
                tmp_file.unlink(missing_ok=True)
                packed += 1
        if packed == 0:
            raise HTTPException(status_code=400, detail=blocked[0] if blocked else "Folder had no valid files.")
        shutil.move(str(tmp_zip), str(zip_target))

    db.log_audit(_actor_label(sess), "dropzone_folder_zip", f"Zipped folder '{safe_folder}' ({packed} files) -> {zip_target.name}", request.client.host if request and request.client else "")
    return {
        "ok": True,
        "zip_name": zip_target.name,
        "file_count": packed,
        "size_bytes": zip_target.stat().st_size,
        "blocked": blocked,
        "files": _owner_dropzone_list(),
    }


@app.get("/api/owner/dropzone/preview/{filename}")
async def owner_dropzone_preview(filename: str, page: int = 0, _sess: dict = Depends(require_counter)):
    dz = _dropzone_dir()
    safe = sanitize_filename(filename)
    path = (dz / safe).resolve()
    if not path.is_file() or dz.resolve() not in path.parents:
        return Response(content=print_engine._fallback_preview(dz / safe, "File missing"), media_type="image/png")
    png = print_engine.render_preview_png(path, page_index=page, max_width=640)
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.get("/api/owner/dropzone/download/{filename}")
async def owner_dropzone_download(filename: str, _sess: dict = Depends(require_counter)):
    dz = _dropzone_dir()
    safe = sanitize_filename(filename)
    path = (dz / safe).resolve()
    if not path.is_file() or dz.resolve() not in path.parents:
        raise HTTPException(status_code=404, detail="File not found.")
    return _serve_file_preserving_lock(path, path.name, "dropzone", path.name)


@app.delete("/api/owner/dropzone/{filename}")
async def owner_dropzone_delete(filename: str, _sess: dict = Depends(require_counter)):
    dz = _dropzone_dir()
    safe = sanitize_filename(filename)
    path = (dz / safe).resolve()
    if not path.is_file() or dz.resolve() not in path.parents:
        raise HTTPException(status_code=404, detail="File not found.")
    secure_delete(path)
    return {"ok": True, "files": _owner_dropzone_list()}


@app.get("/api/owner/clipboard")
async def owner_clipboard_get(_sess: dict = Depends(require_counter)):
    cur = remote_control.read_clipboard()
    if cur:
        _record_owner_clip(cur, "host_pc")
    with _owner_clip_lock:
        hist = list(_owner_clip_history)
    return {"current": cur, "history": hist, "peers": discovery.list_peers()}


@app.post("/api/owner/clipboard")
async def owner_clipboard_set(body: OwnerClipBody, sess: dict = Depends(require_counter)):
    ok = remote_control.write_clipboard(body.text[:32000])
    if not ok:
        raise HTTPException(status_code=500, detail="Could not write PC clipboard.")
    _record_owner_clip(body.text, _actor_label(sess))
    return {"ok": True, "current": body.text}


@app.post("/api/owner/clipboard/send-peer")
async def owner_clipboard_send_peer(body: OwnerClipPeerBody, request: Request, sess: dict = Depends(require_counter)):
    shop = db.get_settings().get("shop_name", "TrayBeam Cafe")
    ok = discovery.send_clipboard_to_peer(body.target_ip.strip(), body.text, shop)
    if not ok:
        raise HTTPException(status_code=400, detail=f"Could not send clipboard to {body.target_ip}.")
    db.log_audit(_actor_label(sess), "clipboard_peer_push", f"Sent clipboard ({len(body.text)} chars) to {body.target_ip}", request.client.host if request.client else "")
    return {"ok": True, "message": f"Clipboard beamed to {body.target_ip}!"}


@app.delete("/api/owner/clipboard")
async def owner_clipboard_clear(_sess: dict = Depends(require_counter)):
    remote_control.write_clipboard("")
    with _owner_clip_lock:
        _owner_clip_history.clear()
    return {"ok": True}


@app.get("/api/owner/staff-screens")
async def owner_staff_screens(_sess: dict = Depends(require_owner)):
    """List online staff screens (Browser Share + full-control Staff Agents) selectable by Owner."""
    return {"screens": await screen_hub.list_online()}


@app.websocket("/ws/staff-share")
async def ws_staff_share(ws: WebSocket):
    """Staff browser streams JPEG frames from navigator.mediaDevices.getDisplayMedia() to Owner."""
    sess = auth.get_session(ws.cookies.get(ADMIN_COOKIE))
    if not sess or sess["role"] not in {"staff", "owner"}:
        await ws.close(code=4401)
        return
    await ws.accept()
    sid = sess.get("staff_id") or ("OWNER" if sess["role"] == "owner" else "STAFF")
    # Make unique if multiple shared staff tabs connect
    if sid == "STAFF":
        sid = f"STAFF-{ws.client.host if ws.client else uuid.uuid4().hex[:4]}"
    await screen_hub.register(
        sid,
        {
            "staff_name": sess.get("staff_name") or sid,
            "device": sess.get("device") or "Browser",
            "ip": ws.client.host if ws.client else "",
            "mode": "browser",
        },
        ws,
    )
    try:
        while True:
            frame = await ws.receive_bytes()
            if len(frame) <= 3 * 1024 * 1024:
                await screen_hub.push_frame(sid, frame)
    except (WebSocketDisconnect, Exception):
        pass
    finally:
        await screen_hub.unregister(sid, ws)


@app.websocket("/ws/staff-agent")
async def ws_staff_agent(ws: WebSocket):
    """Optional Windows staff_agent.py: streams full desktop + executes Owner mouse/keyboard commands."""
    staff_id = (ws.query_params.get("staff_id") or "").strip().upper()
    pin = (ws.query_params.get("pin") or "").strip()
    if not staff_id or not pin:
        await ws.close(code=4401)
        return
    acc = db.get_staff(staff_id)
    if not acc or not acc["active"] or not auth.verify_staff_account(pin, acc["pin_salt"], acc["pin_hash"]):
        await ws.close(code=4401)
        return
    await ws.accept()
    await screen_hub.register(
        staff_id,
        {
            "staff_name": acc["display_name"],
            "device": f"{ws.query_params.get('hostname') or 'Staff PC'} (Agent)",
            "ip": ws.client.host if ws.client else "",
            "mode": "agent",
        },
        ws,
    )
    try:
        while True:
            frame = await ws.receive_bytes()
            if len(frame) <= 4 * 1024 * 1024:
                await screen_hub.push_frame(staff_id, frame)
    except (WebSocketDisconnect, Exception):
        pass
    finally:
        await screen_hub.unregister(staff_id, ws)


@app.websocket("/ws/owner/watch/{target_id}")
async def ws_owner_watch(ws: WebSocket, target_id: str):
    """Owner watches ANY selected online Staff screen (browser or agent) or explicitly 'host'."""
    sess = auth.get_session(ws.cookies.get(ADMIN_COOKIE))
    allowed = False
    if sess:
        if sess["role"] == "owner":
            allowed = True
        elif sess["role"] == "staff" and target_id == "host":
            sid = sess.get("staff_id", "")
            acc = db.get_staff(sid) if sid and sid != "STAFF" else None
            allowed = bool(acc and acc["active"] and acc["allow_remote"])
    if not allowed:
        await ws.close(code=4403)
        return

    await ws.accept()
    if target_id == "host":
        # Fast Win32 BitBlt stream (15 FPS default + unchanged-frame skip + live config!)
        state = {"fps": 15.0, "width": 1120, "quality": 54, "running": True}

        async def host_sender() -> None:
            prev_sig: bytes | None = None
            last_sent = 0.0
            while state["running"]:
                t0 = time.perf_counter()
                try:
                    force = (time.monotonic() - last_sent) >= 1.2
                    frame, prev_sig = await asyncio.to_thread(
                        remote_control.capture_screen_jpeg_with_sig,
                        int(state["width"]),
                        int(state["quality"]),
                        True,
                        None if force else prev_sig,
                    )
                    if frame is not None:
                        await ws.send_bytes(frame)
                        last_sent = time.monotonic()
                except Exception as e:
                    try:
                        await ws.send_json({"event": "screen_error", "detail": f"Host display unavailable: {e}"})
                    except Exception:
                        break
                    await asyncio.sleep(0.8)
                    continue
                await asyncio.sleep(max(0.008, (1.0 / max(1.0, float(state["fps"]))) - (time.perf_counter() - t0)))

        async def host_recv() -> None:
            try:
                while state["running"]:
                    msg = await ws.receive_json()
                    if msg.get("type") == "config":
                        for k in ("fps", "width", "quality"):
                            if k in msg:
                                state[k] = msg[k]
                        continue
                    body = OwnerRemoteActionBody(**{k: v for k, v in msg.items() if k in OwnerRemoteActionBody.model_fields})
                    await asyncio.to_thread(_exec_owner_remote, body)
            except Exception:
                state["running"] = False

        t1 = asyncio.create_task(host_sender())
        t2 = asyncio.create_task(host_recv())
        try:
            await asyncio.wait([t1, t2], return_when=asyncio.FIRST_COMPLETED)
        finally:
            state["running"] = False
            t1.cancel()
            t2.cancel()
        return

    # Watching a STAFF screen (relayed from browser or full-control agent)
    await screen_hub.add_watcher(target_id, ws)
    try:
        while True:
            msg = await ws.receive_json()
            sent = await screen_hub.send_command_to_agent(target_id, msg)
            if not sent:
                await ws.send_json({"event": "view_only", "detail": "Browser share is view-only. Run staff_agent.py on that PC for mouse & keyboard control."})
    except (WebSocketDisconnect, Exception):
        pass
    finally:
        await screen_hub.remove_watcher(target_id, ws)


@app.websocket("/ws/owner/screen")
async def ws_owner_screen(ws: WebSocket):
    sess = auth.get_session(ws.cookies.get(ADMIN_COOKIE))
    allowed = False
    if sess:
        if sess["role"] == "owner":
            allowed = True
        elif sess["role"] == "staff":
            sid = sess.get("staff_id", "")
            if sid and sid != "STAFF":
                acc = db.get_staff(sid)
                allowed = bool(acc and acc["active"] and acc["allow_remote"])
    if not allowed:
        await ws.close(code=4403)
        return
    await ws.accept()
    state = {"fps": 15.0, "width": 1120, "quality": 54, "paused": False, "running": True}

    async def sender() -> None:
        fails = 0
        prev_sig: bytes | None = None
        last_sent = 0.0
        while state["running"]:
            if state["paused"]:
                await asyncio.sleep(0.15)
                continue
            t0 = time.perf_counter()
            try:
                force = (time.monotonic() - last_sent) >= 1.2
                frame, prev_sig = await asyncio.to_thread(
                    remote_control.capture_screen_jpeg_with_sig,
                    int(state["width"]),
                    int(state["quality"]),
                    True,
                    None if force else prev_sig,
                )
                fails = 0
                if frame is not None:
                    await ws.send_bytes(frame)
                    last_sent = time.monotonic()
            except Exception as e:
                fails += 1
                if fails == 1:
                    try:
                        await ws.send_json({"event": "screen_error", "detail": f"PC screen unavailable: {e}"})
                    except Exception:
                        break
                if fails >= 5:
                    break
                await asyncio.sleep(0.8)
                continue
            await asyncio.sleep(max(0.008, (1.0 / max(1.0, float(state["fps"]))) - (time.perf_counter() - t0)))

    async def receiver() -> None:
        try:
            while state["running"]:
                msg = await ws.receive_json()
                if msg.get("type") == "config":
                    for k in ("fps", "width", "quality", "paused"):
                        if k in msg:
                            state[k] = msg[k]
                else:
                    body = OwnerRemoteActionBody(**{k: v for k, v in msg.items() if k in OwnerRemoteActionBody.model_fields})
                    await asyncio.to_thread(_exec_owner_remote, body)
        except Exception:
            state["running"] = False

    st = asyncio.create_task(sender())
    rt = asyncio.create_task(receiver())
    try:
        await asyncio.wait([st, rt], return_when=asyncio.FIRST_COMPLETED)
    finally:
        state["running"] = False
        st.cancel()
        rt.cancel()


# ============================================================
# WebSockets (Real-Time Order Updates!)
# ============================================================

@app.websocket("/ws/counter")
async def ws_counter(ws: WebSocket):
    sess = auth.get_session(ws.cookies.get(ADMIN_COOKIE))
    if not sess or sess["role"] not in {"owner", "staff"}:
        await ws.close(code=4401)
        return
    await ws.accept()
    async with hub._lock:
        hub.counter_clients.add(ws)
    try:
        while True:
            await ws.receive_text()
    except (WebSocketDisconnect, Exception):
        pass
    finally:
        async with hub._lock:
            hub.counter_clients.discard(ws)


@app.websocket("/ws/kiosk")
async def ws_kiosk(ws: WebSocket):
    ctok = ws.cookies.get(CUSTOMER_COOKIE)
    if not ctok:
        await ws.close(code=4401)
        return
    await ws.accept()
    async with hub._lock:
        hub.customer_clients.setdefault(ctok, set()).add(ws)
    try:
        while True:
            await ws.receive_text()
    except (WebSocketDisconnect, Exception):
        pass
    finally:
        async with hub._lock:
            bucket = hub.customer_clients.get(ctok)
            if bucket:
                bucket.discard(ws)


# ============================================================
# Physically Isolated Kiosk-Only App (Loopback :8445 for Cloudflare Tunnel)
# Owner /, Staff /staff, Remote PC, Telemetry & Counter APIs DO NOT EXIST here!
# ============================================================

kiosk_app = FastAPI(title="TrayBeam Kiosk Only", docs_url=None, redoc_url=None, openapi_url=None)

_KIOSK_CORS_ORIGINS = {
    "https://traybeam.in",
    "https://www.traybeam.in",
    "https://traybeamcafe.netlify.app",
}


@kiosk_app.middleware("http")
async def kiosk_only_headers(request: Request, call_next):
    origin = (request.headers.get("origin") or "").strip().rstrip("/")
    allow_cors = origin in _KIOSK_CORS_ORIGINS
    if request.method == "OPTIONS" and allow_cors:
        preflight = Response(status_code=204)
        preflight.headers["Access-Control-Allow-Origin"] = origin
        preflight.headers["Access-Control-Allow-Methods"] = "GET, POST, DELETE, OPTIONS"
        preflight.headers["Access-Control-Allow-Headers"] = "Content-Type, Accept"
        preflight.headers["Access-Control-Max-Age"] = "86400"
        preflight.headers["Vary"] = "Origin"
        return preflight
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    if allow_cors:
        resp.headers["Access-Control-Allow-Origin"] = origin
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, DELETE, OPTIONS"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Accept"
        resp.headers["Vary"] = "Origin"
    return resp


@kiosk_app.get("/", include_in_schema=False)
async def _k_root():
    return HTMLResponse("<h2>Scan the counter QR code to open the Print Kiosk.</h2>", status_code=403)


_KIOSK_STATIC_ALLOW = {"kiosk.css", "kiosk.js", "kiosk-icon-192.png", "kiosk-icon-512.png"}


@kiosk_app.get("/static/{fname}", include_in_schema=False)
async def _k_static(fname: str):
    if fname not in _KIOSK_STATIC_ALLOW:
        raise HTTPException(status_code=404, detail="Not found.")
    return FileResponse(STATIC_DIR / fname, headers={"Cache-Control": "no-store"})


kiosk_app.add_api_route("/k/{secret}", serve_kiosk_qr, methods=["GET"], include_in_schema=False)
kiosk_app.add_api_route("/kiosk", serve_kiosk, methods=["GET"], include_in_schema=False)
kiosk_app.add_api_route("/s/{store_slug}", serve_store_slug_main, methods=["GET"], include_in_schema=False)
kiosk_app.add_api_route("/{store_slug}", serve_store_slug_main, methods=["GET"], include_in_schema=False)
kiosk_app.add_api_route("/manifest.webmanifest", kiosk_manifest, methods=["GET"], include_in_schema=False)
kiosk_app.add_api_route("/sw.js", kiosk_service_worker, methods=["GET"], include_in_schema=False)
kiosk_app.add_api_route("/api/kiosk/info", kiosk_info, methods=["GET"])
kiosk_app.add_api_route("/api/kiosk/name", kiosk_set_name, methods=["POST"])
kiosk_app.add_api_route("/api/kiosk/quote", kiosk_quote, methods=["POST"])
kiosk_app.add_api_route("/api/kiosk/upload", kiosk_upload, methods=["POST"])
kiosk_app.add_api_route("/api/kiosk/unlock", kiosk_unlock_pdf, methods=["POST"])
kiosk_app.add_api_route("/api/kiosk/send-locked", kiosk_send_locked_pdf, methods=["POST"])
kiosk_app.add_api_route("/api/kiosk/my-jobs", kiosk_my_jobs, methods=["GET"])
kiosk_app.add_api_route("/api/kiosk/my-jobs/{job_id}", kiosk_cancel_my_job, methods=["DELETE"])
kiosk_app.add_api_route("/api/kiosk/receipt/{job_id}", kiosk_receipt, methods=["GET"], response_class=HTMLResponse)
kiosk_app.add_api_route("/api/kiosk/upi-qr", kiosk_upi_qr, methods=["GET"])
kiosk_app.add_api_route("/api/kiosk/my-jobs/{job_id}/upi-qr", kiosk_job_upi_qr, methods=["GET"])
kiosk_app.add_api_route("/api/kiosk/my-jobs/{job_id}/payment-choice", kiosk_set_payment_choice, methods=["POST"])
kiosk_app.add_api_route("/api/kiosk/my-jobs/{job_id}/claim-paid", kiosk_claim_job_paid, methods=["POST"])
kiosk_app.add_api_route("/api/kiosk/quick-collect", kiosk_quick_collect_list, methods=["GET"])
kiosk_app.add_api_route("/api/kiosk/pay-counter", kiosk_pay_counter, methods=["POST"])
kiosk_app.add_api_route("/api/kiosk/quick-collect/{qc_id}/upi-qr", kiosk_qc_upi_qr, methods=["GET"])
kiosk_app.add_api_route("/api/kiosk/quick-collect/{qc_id}/claim-paid", kiosk_quick_collect_claim, methods=["POST"])
kiosk_app.add_api_route("/api/kiosk/exchange", kiosk_exchange_list, methods=["GET"])
kiosk_app.add_api_route("/api/kiosk/exchange/upload", kiosk_exchange_upload, methods=["POST"])
kiosk_app.add_api_route("/api/kiosk/exchange/download/{file_id}", kiosk_exchange_download, methods=["GET"])
kiosk_app.add_api_route("/api/kiosk/exchange/{file_id}", kiosk_exchange_delete, methods=["DELETE"])
kiosk_app.add_api_websocket_route("/ws/kiosk", ws_kiosk)


class EmbeddedCafeController:
    """Start / stop the Cyber Cafe server + isolated loopback Kiosk server (:8445) inside the PyQt5 GUI."""

    def __init__(self, callbacks: dict[str, Any] | None = None) -> None:
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None
        self._kiosk_server: uvicorn.Server | None = None
        self._kiosk_thread: threading.Thread | None = None
        self.running = False
        self.https = True
        self.port = 8444
        self.kiosk_port = 8445
        if callbacks:
            _gui_callbacks.update(callbacks)

    def start(self, https: bool = True, port: int = 8444, kiosk_port: int = 8445) -> tuple[bool, str]:
        global _active_https, _active_port, _active_kiosk_port
        if self.running:
            return True, self.admin_url()

        # Check if another instance is already holding the port so we fail loudly & clearly!
        import socket
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(("0.0.0.0", int(port)))
        except OSError:
            probe.close()
            return False, (
                f"Port {port} is already in use!\n\n"
                "Close any open 'TrayBeam Cyber Cafe' black terminal window (start_cafe_cli.bat) "
                "or duplicate GUI window, then click Start again."
            )
        finally:
            try:
                probe.close()
            except Exception:
                pass

        _active_https = bool(https)
        _active_port = int(port)
        _active_kiosk_port = int(kiosk_port)
        self.https = _active_https
        self.port = _active_port
        self.kiosk_port = _active_kiosk_port
        ips = get_local_ips()
        ssl_kwargs: dict[str, Any] = {}
        if _active_https:
            c, k = ensure_self_signed_cert(ips)
            ssl_kwargs = {"ssl_certfile": str(c), "ssl_keyfile": str(k)}
        uv_cfg = uvicorn.Config(
            app,
            host="0.0.0.0",
            port=_active_port,
            log_level="warning",
            log_config=None,  # Safe under pythonw.exe (no TTY/stdout required!)
            use_colors=False,
            **ssl_kwargs,
        )
        self._server = uvicorn.Server(uv_cfg)

        # Dedicated loopback-only kiosk server for Cloudflare Quick Tunnel (:8445)
        k_cfg = uvicorn.Config(
            kiosk_app,
            host="127.0.0.1",
            port=_active_kiosk_port,
            log_level="warning",
            log_config=None,
            use_colors=False,
            proxy_headers=True,
        )
        self._kiosk_server = uvicorn.Server(k_cfg)
        self.running = True

        def _run() -> None:
            try:
                self._server.run()
            except Exception as e:
                _notify_gui("server_error", str(e))
            finally:
                self.running = False
                _notify_gui("server_stopped", None)

        def _run_kiosk() -> None:
            try:
                self._kiosk_server.run()
            except Exception:
                pass

        self._thread = threading.Thread(target=_run, daemon=True)
        self._thread.start()
        self._kiosk_thread = threading.Thread(target=_run_kiosk, daemon=True)
        self._kiosk_thread.start()
        return True, self.admin_url()

    def stop(self) -> None:
        if self._server:
            self._server.should_exit = True
        if self._kiosk_server:
            self._kiosk_server.should_exit = True
        self.running = False

    def kiosk_secret(self) -> str:
        return auth.get_kiosk_secret()

    def set_tunnel_url(self, tunnel_base: str) -> None:
        global _active_tunnel_url
        _active_tunnel_url = (tunnel_base or "").strip()

    def get_org_id(self) -> str:
        return db.get_org_id()

    def exchange_count(self) -> int:
        return len(db.list_exchange_all(200))

    def kiosk_url(self) -> str:
        return _kiosk_url()

    def kiosk_tunnel_url(self, tunnel_base: str) -> str:
        return f"{tunnel_base.rstrip('/')}/k/{auth.get_kiosk_secret()}"

    def staff_url(self) -> str:
        return _staff_url()

    def admin_url(self) -> str:
        ip = get_local_ips()[0]
        scheme = "https" if _active_https else "http"
        return f"{scheme}://{ip}:{_active_port}/"

    def admin_sso_url(self) -> str:
        """Open on the host PC already logged in as Owner (zero PIN re-typing on the desk PC!)."""
        scheme = "https" if _active_https else "http"
        tok = auth.create_desktop_owner_token()
        return f"{scheme}://127.0.0.1:{_active_port}/admin-sso/{tok}"

    def poster_url(self) -> str:
        scheme = "https" if _active_https else "http"
        return f"{scheme}://127.0.0.1:{_active_port}/api/counter/poster"

    def pending_count(self) -> int:
        return len(db.list_jobs(status="awaiting_approval", limit=200))

    def rotate_kiosk_qr(self) -> str:
        auth.rotate_kiosk_secret()
        return _kiosk_url()

    def qr_png_pil(self, url: str | None = None):
        import qrcode

        qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=2)
        qr.add_data(url or _kiosk_url())
        qr.make(fit=True)
        return qr.make_image(fill_color="#111113", back_color="#FFFFFF").convert("RGB")


def main() -> None:
    global _active_https, _active_port
    parser = argparse.ArgumentParser(description="TrayBeam Cyber Cafe Edition")
    parser.add_argument("--port", type=int, default=8444)
    parser.add_argument("--http", action="store_true", help="Run unencrypted HTTP instead of default HTTPS")
    args = parser.parse_args()

    _active_https = not args.http
    _active_port = args.port
    ips = get_local_ips()
    scheme = "https" if _active_https else "http"

    ssl_kwargs: dict[str, Any] = {}
    if _active_https:
        c, k = ensure_self_signed_cert(ips)
        ssl_kwargs = {"ssl_certfile": str(c), "ssl_keyfile": str(k)}

    print("\n" + "=" * 64)
    print("  TrayBeam Cyber Cafe & Print Shop Edition")
    print("=" * 64)
    print(f"  Owner / Staff Counter : {scheme}://{ips[0]}:{_active_port}/")
    print(f"  Customer QR Kiosk     : {_kiosk_url()}")
    if auth.initial_owner_pin:
        print(f"  FIRST OWNER PIN       : >>> {auth.initial_owner_pin} <<<")
    if auth.initial_staff_pin:
        print(f"  FIRST STAFF PIN       : >>> {auth.initial_staff_pin} <<<")
    print("=" * 64 + "\n")
    sys.stdout.flush()

    uvicorn.run(app, host="0.0.0.0", port=_active_port, log_level="warning", use_colors=False, **ssl_kwargs)


if __name__ == "__main__":
    main()
