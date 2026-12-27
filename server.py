"""
LANPulse — Local Wi-Fi Print Hub, File Dropzone, Clipboard Sync & Remote PC Control Server
Runs 100% locally on your LAN with zero internet reliance and zero cloud leaks.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import mimetypes
import os
import secrets
import sys
import threading
import time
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
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import diagnostics
import peer_discovery
import print_engine
import remote_control
from security import (
    BASE_DIR,
    BUNDLE_DIR,
    DROPZONE_ALLOWED_EXTENSIONS,
    PRINT_ALLOWED_EXTENSIONS,
    ConfigManager,
    ensure_self_signed_cert,
    get_local_ips,
    sanitize_filename,
    secure_delete,
    validate_upload,
)

DATA_DIR = BASE_DIR / "data"
DROPZONE_DIR = DATA_DIR / "dropzone"
TEMP_PRINT_DIR = DATA_DIR / "temp_print"
STATIC_DIR = BUNDLE_DIR / "static"

for _d in (DROPZONE_DIR, TEMP_PRINT_DIR, STATIC_DIR):
    _d.mkdir(parents=True, exist_ok=True)

COOKIE_NAME = "lanpulse_session"

config = ConfigManager()

# In-memory ephemeral clipboard history (never persisted to disk)
CLIPBOARD_HISTORY: list[dict[str, Any]] = []
_clip_history_lock = threading.Lock()
_last_seen_clipboard_hash = ""

# Active staged print files (id -> metadata) so user can preview before hitting Print
STAGED_PRINTS: dict[str, dict[str, Any]] = {}
# Ephemeral in-RAM PDF passwords (never persisted to disk or logged!)
STAGED_PDF_PASSWORDS: dict[str, str] = {}
_staged_lock = threading.Lock()

# Async event loop reference for broadcasting from background threads
_main_loop: asyncio.AbstractEventLoop | None = None
_active_https = False
_active_port = 5050
_server_running = False
_gui_callbacks: dict[str, Any] = {}


def _notify_gui(event: str, payload: Any = None) -> None:
    cb = _gui_callbacks.get(event)
    if cb:
        try:
            cb(payload)
        except Exception:
            pass


def _primary_url() -> str:
    ips = get_local_ips()
    scheme = "https" if _active_https else "http"
    return f"{scheme}://{ips[0]}:{_active_port}"


def _pairing_url() -> str:
    p = config.get_pairing_info()
    return f"{_primary_url()}/?pair={p['pair_token']}"


def _announce_info() -> dict[str, Any]:
    return {
        "active": _server_running,
        "device_name": config.data.get("device_name", "PC"),
        "port": _active_port,
        "https": _active_https,
        "url": _primary_url(),
    }


def _on_reverse_offer(offer: dict[str, Any]) -> None:
    broadcast_threadsafe("reverse_offer", offer)
    _notify_gui("reverse_offer", offer)


discovery = peer_discovery.PeerDiscovery(
    get_announce_info=_announce_info,
    on_reverse_request=_on_reverse_offer,
)


class ConnectionHub:
    """Broadcast real-time JSON events over WebSocket to all authenticated clients."""

    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        async with self._lock:
            self.clients.add(ws)
            count = len(self.clients)
        _notify_gui("clients_changed", count)

    async def disconnect(self, ws: WebSocket) -> None:
        async with self._lock:
            self.clients.discard(ws)
            count = len(self.clients)
        _notify_gui("clients_changed", count)

    async def broadcast(self, event: str, payload: Any) -> None:
        async with self._lock:
            targets = list(self.clients)
        if not targets:
            return
        message = {"event": event, "data": payload, "ts": time.time()}
        dead: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        if dead:
            async with self._lock:
                for ws in dead:
                    self.clients.discard(ws)


hub = ConnectionHub()


def broadcast_threadsafe(event: str, payload: Any) -> None:
    if _main_loop and _main_loop.is_running():
        asyncio.run_coroutine_threadsafe(hub.broadcast(event, payload), _main_loop)


def _record_clipboard(text: str, source: str) -> dict[str, Any] | None:
    global _last_seen_clipboard_hash
    cleaned = (text or "")
    if not cleaned:
        return None
    digest = hashlib.sha256(cleaned.encode("utf-8", errors="ignore")).hexdigest()[:16]
    with _clip_history_lock:
        if digest == _last_seen_clipboard_hash:
            return None
        _last_seen_clipboard_hash = digest
        entry = {
            "id": uuid.uuid4().hex[:8],
            "text": cleaned[:20000],
            "preview": cleaned[:220],
            "length": len(cleaned),
            "source": source,
            "ts": time.time(),
        }
        CLIPBOARD_HISTORY.insert(0, entry)
        del CLIPBOARD_HISTORY[25:]
        return entry


def _on_print_update(job_dict: dict[str, Any]) -> None:
    broadcast_threadsafe("print_job", job_dict)


printer_engine = print_engine.PrintEngine(TEMP_PRINT_DIR, on_update=_on_print_update)


def _dropzone_snapshot() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if not DROPZONE_DIR.exists():
        return items
    for p in DROPZONE_DIR.iterdir():
        if not p.is_file() or p.name.startswith("."):
            continue
        try:
            stat = p.stat()
            ext = p.suffix.lower()
            items.append(
                {
                    "name": p.name,
                    "size": stat.st_size,
                    "ext": ext,
                    "modified": stat.st_mtime,
                    "is_image": ext in {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif"},
                    "is_printable": ext in PRINT_ALLOWED_EXTENSIONS,
                }
            )
        except OSError:
            continue
    items.sort(key=lambda x: x["modified"], reverse=True)
    return items


def _background_watcher(stop_event: threading.Event) -> None:
    """Monitors laptop clipboard & dropzone folder for instant phone sync."""
    global _last_seen_clipboard_hash
    last_dropzone_sig = ""
    tick = 0

    # Prime initial clipboard hash without broadcasting noise
    init_clip = remote_control.read_clipboard()
    if init_clip:
        _record_clipboard(init_clip, "laptop")

    while not stop_event.is_set():
        time.sleep(1.2)
        tick += 1

        # 1. Auto-push laptop clipboard changes to connected phones
        if config.data.get("clipboard_auto_push", True):
            current = remote_control.read_clipboard()
            if current:
                entry = _record_clipboard(current, "laptop")
                if entry:
                    broadcast_threadsafe("clipboard", entry)

        # 2. Detect files dropped directly into data/dropzone/ on PC
        try:
            entries = sorted(
                (p.name, p.stat().st_size, int(p.stat().st_mtime))
                for p in DROPZONE_DIR.iterdir()
                if p.is_file() and not p.name.startswith(".")
            )
            sig = str(entries)
            if sig != last_dropzone_sig:
                last_dropzone_sig = sig
                broadcast_threadsafe("dropzone", _dropzone_snapshot())
        except OSError:
            pass

        # 3. Clean up stale staged print files older than 30 minutes
        if tick % 30 == 0:
            now = time.time()
            with _staged_lock:
                expired = [sid for sid, meta in STAGED_PRINTS.items() if now - meta["created_at"] > 1800]
                for sid in expired:
                    meta = STAGED_PRINTS.pop(sid)
                    STAGED_PDF_PASSWORDS.pop(sid, None)
                    secure_delete(Path(meta["path"]))

        # 4. Push lightweight telemetry every ~3.6 seconds
        if tick % 3 == 0 and hub.clients:
            broadcast_threadsafe("telemetry", remote_control.get_system_telemetry())


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global _main_loop, _server_running
    _main_loop = asyncio.get_running_loop()
    _server_running = True
    discovery.start()
    stop_event = threading.Event()
    watcher = threading.Thread(target=_background_watcher, args=(stop_event,), daemon=True)
    watcher.start()
    _notify_gui("server_started", _primary_url())
    yield
    _server_running = False
    stop_event.set()
    discovery.stop()
    _notify_gui("server_stopped", None)


app = FastAPI(title="LANPulse Local Hub", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    client_ip = request.client.host if request.client else ""
    if not config.is_ip_allowed(client_ip):
        return JSONResponse(
            status_code=403,
            content={"detail": f"Access denied for IP {client_ip}. Not on the allowed device list."},
        )

    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "img-src 'self' data: blob:; "
        "style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; "
        "connect-src 'self' ws: wss:; "
        "font-src 'self' data:; "
        "frame-ancestors 'none';"
    )
    return response


def _extract_token(request: Request) -> str | None:
    token = request.cookies.get(COOKIE_NAME)
    if token:
        return token
    header = request.headers.get("X-Auth-Token")
    if header:
        return header.strip()
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return None


def require_auth(request: Request) -> str:
    if not config.data.get("auth_enabled", True):
        return "auth-disabled"
    token = _extract_token(request)
    client_ip = request.client.host if request.client else ""
    if not config.validate_session(token, client_ip):
        raise HTTPException(status_code=401, detail="Authentication required.")
    return token or ""


def _require_ws_auth(ws: WebSocket) -> bool:
    client_ip = ws.client.host if ws.client else ""
    if not config.is_ip_allowed(client_ip):
        return False
    if not config.data.get("auth_enabled", True):
        return True
    token = ws.cookies.get(COOKIE_NAME) or ws.query_params.get("token")
    return config.validate_session(token, client_ip)


# ============================================================
# Pydantic Request Models
# ============================================================

class LoginBody(BaseModel):
    pin: str


class ChangePinBody(BaseModel):
    current_pin: str = ""
    new_pin: str


class ClipboardBody(BaseModel):
    text: str


class UnlockPrintPdfBody(BaseModel):
    staged_id: str
    password: str


class PrintSubmitBody(BaseModel):
    staged_id: str | None = None
    dropzone_name: str | None = None
    printer: str = ""
    copies: int = 1
    color_mode: str = "color"
    page_range: str = ""
    orientation: str = "auto"
    fit_to_page: bool = True
    auto_delete: bool = True


class CancelJobBody(BaseModel):
    printer: str
    job_id: int


class RemoteActionBody(BaseModel):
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


class DiagnosticFixBody(BaseModel):
    action: str
    interface: str | None = None


class ReverseOfferBody(BaseModel):
    target_ip: str


class SettingsUpdateBody(BaseModel):
    auth_enabled: bool | None = None
    ip_filter_enabled: bool | None = None
    allowed_ips: list[str] | None = None
    auto_delete_printed: bool | None = None
    max_print_mb: int | None = None
    max_dropzone_mb: int | None = None
    default_printer: str | None = None
    clipboard_auto_push: bool | None = None
    allow_remote_control: bool | None = None
    device_name: str | None = None


# ============================================================
# Static / PWA Routes
# ============================================================

@app.get("/", include_in_schema=False)
async def serve_index():
    return FileResponse(STATIC_DIR / "index.html", media_type="text/html")


@app.get("/sw.js", include_in_schema=False)
async def serve_sw():
    return FileResponse(
        STATIC_DIR / "sw.js",
        media_type="application/javascript",
        headers={"Service-Worker-Allowed": "/"},
    )


@app.get("/manifest.json", include_in_schema=False)
async def serve_manifest():
    return FileResponse(STATIC_DIR / "manifest.json", media_type="application/manifest+json")


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# ============================================================
# Public Auth & Discovery Routes
# ============================================================

@app.get("/api/auth/status")
async def auth_status(request: Request):
    client_ip = request.client.host if request.client else ""
    token = _extract_token(request)
    authenticated = config.validate_session(token, client_ip)
    ips = get_local_ips()
    scheme = "https" if _active_https else "http"
    return {
        "authenticated": authenticated,
        "auth_enabled": bool(config.data.get("auth_enabled", True)),
        "pin_length": int(config.data.get("pin_length", 6)),
        "client_ip": client_ip,
        "device_name": config.data.get("device_name", "PC"),
        "urls": [f"{scheme}://{ip}:{_active_port}" for ip in ips],
        "https": _active_https,
    }


@app.post("/api/auth/login")
async def auth_login(body: LoginBody, request: Request, response: Response):
    client_ip = request.client.host if request.client else "unknown"
    allowed, wait_sec = config.check_rate_limit(client_ip)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Too many wrong PIN attempts. Try again in {wait_sec}s.",
        )

    if not config.verify_pin(body.pin):
        config.record_auth_result(client_ip, False)
        raise HTTPException(status_code=401, detail="Invalid PIN. Check the LANPulse desktop window.")

    config.record_auth_result(client_ip, True)
    token = config.create_session(client_ip, request.headers.get("User-Agent", ""))
    max_age = int(config.data.get("session_ttl_hours", 168)) * 3600
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=_active_https,
        path="/",
    )
    _notify_gui("session_changed", len(config.list_sessions()))
    return {"ok": True, "token": token, "client_ip": client_ip}


class PairTokenBody(BaseModel):
    token: str


@app.post("/api/auth/pair")
async def auth_pair(body: PairTokenBody, request: Request, response: Response):
    """Consume a one-time QR pairing token for zero-typing instant login."""
    client_ip = request.client.host if request.client else "unknown"
    if not config.consume_pair_token(body.token):
        raise HTTPException(status_code=401, detail="QR pairing code expired or already used. Refresh the QR code on the PC.")
    token = config.create_session(client_ip, request.headers.get("User-Agent", ""))
    max_age = int(config.data.get("session_ttl_hours", 168)) * 3600
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=_active_https,
        path="/",
    )
    _notify_gui("pair_consumed", len(config.list_sessions()))
    return {"ok": True, "token": token, "client_ip": client_ip}


@app.get("/api/qr")
async def api_qr_png(url: str = Query(""), _tok: str = Depends(require_auth)):
    """Serve an offline QR code PNG (for adding another device or peer link)."""
    target = url.strip() or _pairing_url()
    # Allow only http(s) local URLs to prevent abuse
    if not (target.startswith("http://") or target.startswith("https://")):
        raise HTTPException(status_code=400, detail="Invalid URL.")
    try:
        png = diagnostics.generate_qr_png_bytes(target, box_size=7)
        return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"QR generation failed: {e}")


@app.get("/api/diagnostics")
async def api_diagnostics(_tok: str = Depends(require_auth)):
    return diagnostics.run_all_diagnostics(
        http_port=int(config.data.get("port", 5050)),
        https_port=int(config.data.get("https_port", 8443)),
    )


@app.post("/api/diagnostics/fix")
async def api_diagnostics_fix(body: DiagnosticFixBody, _tok: str = Depends(require_auth)):
    act = body.action.lower().strip()
    if act == "fix_firewall":
        ok, msg = diagnostics.fix_firewall_rules(
            http_port=int(config.data.get("port", 5050)),
            https_port=int(config.data.get("https_port", 8443)),
        )
    elif act == "fix_wifi_private":
        ok, msg = diagnostics.fix_wifi_private(body.interface)
    elif act == "regen_cert":
        try:
            ensure_self_signed_cert(get_local_ips())
            ok, msg = True, "Local HTTPS certificate regenerated."
        except Exception as e:
            ok, msg = False, str(e)
    elif act.startswith("open_"):
        ok, msg = diagnostics.open_windows_setting(act[5:])
    else:
        raise HTTPException(status_code=400, detail=f"Unknown fix action: {act}")
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"ok": True, "message": msg}


@app.get("/api/peers")
async def api_peers(_tok: str = Depends(require_auth)):
    return {
        "self": {
            "name": config.data.get("device_name", "PC"),
            "url": _primary_url(),
            "https": _active_https,
            "port": _active_port,
        },
        "peers": discovery.list_peers(),
    }


@app.post("/api/peers/reverse-request")
async def api_reverse_request(body: ReverseOfferBody, _tok: str = Depends(require_auth)):
    ok = discovery.send_reverse_offer(
        target_ip=body.target_ip.strip(),
        url=_pairing_url(),
        sender_name=str(config.data.get("device_name", "PC")),
    )
    if not ok:
        raise HTTPException(status_code=400, detail="Could not send reverse control request.")
    return {"ok": True, "message": f"Sent reverse control link to {body.target_ip}."}


@app.post("/api/auth/logout")
async def auth_logout(request: Request, response: Response):
    token = _extract_token(request)
    if token:
        config.revoke_session(token)
    response.delete_cookie(COOKIE_NAME, path="/")
    _notify_gui("session_changed", len(config.list_sessions()))
    return {"ok": True}


# ============================================================
# System & Settings Routes
# ============================================================

@app.get("/api/overview")
async def api_overview(request: Request, _tok: str = Depends(require_auth)):
    ips = get_local_ips()
    scheme = "https" if _active_https else "http"
    printers = print_engine.list_printers()
    return {
        "device_name": config.data.get("device_name", "PC"),
        "client_ip": request.client.host if request.client else "",
        "lan_ips": ips,
        "urls": [f"{scheme}://{ip}:{_active_port}" for ip in ips],
        "https": _active_https,
        "port": _active_port,
        "engine": printer_engine.engine_info(),
        "telemetry": remote_control.get_system_telemetry(),
        "printers": printers,
        "dropzone_count": len(_dropzone_snapshot()),
        "clipboard_latest": CLIPBOARD_HISTORY[0] if CLIPBOARD_HISTORY else None,
        "print_jobs": printer_engine.get_history()[:6],
        "settings": config.public_settings(),
    }


@app.get("/api/settings")
async def get_settings(request: Request, _tok: str = Depends(require_auth)):
    return {
        "settings": config.public_settings(),
        "sessions": config.list_sessions(),
        "client_ip": request.client.host if request.client else "",
        "lan_ips": get_local_ips(),
        "https": _active_https,
        "port": _active_port,
        "allowed_print_exts": sorted(PRINT_ALLOWED_EXTENSIONS),
        "allowed_dropzone_exts": sorted(DROPZONE_ALLOWED_EXTENSIONS),
    }


@app.patch("/api/settings")
async def update_settings(body: SettingsUpdateBody, _tok: str = Depends(require_auth)):
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    updated = config.update_settings(updates)
    return {"ok": True, "settings": updated}


@app.post("/api/settings/pin")
async def change_pin(body: ChangePinBody, request: Request, _tok: str = Depends(require_auth)):
    if config.data.get("auth_enabled", True) and body.current_pin:
        if not config.verify_pin(body.current_pin):
            raise HTTPException(status_code=400, detail="Current PIN is incorrect.")
    ok, msg = config.change_pin(body.new_pin)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"ok": True, "message": msg, "pin_length": len(body.new_pin.strip())}


@app.post("/api/sessions/revoke-all")
async def revoke_all_sessions(request: Request, _tok: str = Depends(require_auth)):
    current = _extract_token(request)
    removed = config.revoke_all_sessions(keep_token=current)
    _notify_gui("session_changed", len(config.list_sessions()))
    return {"ok": True, "removed": removed}


# ============================================================
# Printer & Silent Print Routes
# ============================================================

@app.get("/api/printers")
async def api_printers(_tok: str = Depends(require_auth)):
    return {
        "printers": print_engine.list_printers(),
        "spooler_jobs": print_engine.get_spooler_jobs(),
        "history": printer_engine.get_history(),
        "engine": printer_engine.engine_info(),
        "default_printer": config.data.get("default_printer", ""),
    }


@app.post("/api/print/stage")
async def stage_print_file(file: UploadFile = File(...), _tok: str = Depends(require_auth)):
    """Upload a document into the sandboxed ephemeral queue for preview & preset selection."""
    max_bytes = int(config.data.get("max_print_mb", 50)) * 1024 * 1024
    head = await file.read(4096)
    ok, result = validate_upload(file.filename or "", head, for_print=True)
    if not ok:
        raise HTTPException(status_code=400, detail=result)

    clean_name = result
    staged_id = uuid.uuid4().hex[:12]
    ext = Path(clean_name).suffix.lower()
    target_path = TEMP_PRINT_DIR / f"stage_{staged_id}{ext}"

    total = len(head)
    try:
        with open(target_path, "wb") as out:
            out.write(head)
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"File exceeds {config.data.get('max_print_mb', 50)} MB print limit.",
                    )
                out.write(chunk)
    except HTTPException:
        secure_delete(target_path)
        raise
    except Exception as e:
        secure_delete(target_path)
        raise HTTPException(status_code=500, detail=f"Upload failed: {e}")

    try:
        info = print_engine.get_document_info(target_path)
    except Exception as e:
        secure_delete(target_path)
        raise HTTPException(status_code=400, detail=f"Could not read document: {e}")

    pw_required = bool(info.get("password_required", False))
    meta = {
        "id": staged_id,
        "filename": clean_name,
        "path": str(target_path),
        "size": total,
        "ext": ext,
        "pages": info.get("pages", 1),
        "type": info.get("type", ext.lstrip(".")),
        "password_required": pw_required,
        "status": "password_required" if pw_required else "ready",
        "created_at": time.time(),
    }
    with _staged_lock:
        STAGED_PRINTS[staged_id] = meta

    return {k: v for k, v in meta.items() if k != "path"}


@app.post("/api/print/unlock")
async def unlock_staged_pdf(body: UnlockPrintPdfBody, _tok: str = Depends(require_auth)):
    """Unlock an encrypted PDF strictly in RAM (zero decrypted copy written to disk!)."""
    with _staged_lock:
        meta = STAGED_PRINTS.get(body.staged_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Staged PDF expired. Please re-upload.")
    try:
        info = print_engine.get_document_info(Path(meta["path"]), pdf_password=body.password)
    except ValueError:
        raise HTTPException(status_code=401, detail="Incorrect PDF password. Try again.")
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Could not unlock PDF: {e}")

    with _staged_lock:
        STAGED_PDF_PASSWORDS[body.staged_id] = body.password
        meta["pages"] = info.get("pages", 1)
        meta["password_required"] = False
        meta["status"] = "ready"
        pub = {k: v for k, v in meta.items() if k != "path"}
    body.password = ""
    return pub


@app.get("/api/print/preview/{staged_id}")
async def preview_staged_print(staged_id: str, page: int = 0, _tok: str = Depends(require_auth)):
    with _staged_lock:
        meta = STAGED_PRINTS.get(staged_id)
        pwd = STAGED_PDF_PASSWORDS.get(staged_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Staged file not found or already printed/wiped.")
    try:
        png = print_engine.render_preview_png(Path(meta["path"]), page_index=page, max_width=520, pdf_password=pwd)
        return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})
    except Exception as e:
        png = print_engine._fallback_preview_png(Path(meta["path"]), meta.get("ext", ""), f"Preview error: {e}")
        return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.delete("/api/print/stage/{staged_id}")
async def delete_staged_print(staged_id: str, _tok: str = Depends(require_auth)):
    with _staged_lock:
        meta = STAGED_PRINTS.pop(staged_id, None)
        STAGED_PDF_PASSWORDS.pop(staged_id, None)
    if meta:
        secure_delete(Path(meta["path"]))
    return {"ok": True}


@app.post("/api/print/submit")
async def submit_print_job(body: PrintSubmitBody, _tok: str = Depends(require_auth)):
    printer_name = body.printer.strip() or str(config.data.get("default_printer", "")).strip()
    auto_delete = bool(body.auto_delete)
    pdf_password: str | None = None

    if body.staged_id:
        with _staged_lock:
            meta = STAGED_PRINTS.pop(body.staged_id, None)
            pdf_password = STAGED_PDF_PASSWORDS.pop(body.staged_id, None)
        if not meta:
            raise HTTPException(status_code=404, detail="Staged document expired or already submitted.")
        if meta.get("password_required") and not pdf_password:
            with _staged_lock:
                STAGED_PRINTS[body.staged_id] = meta
            raise HTTPException(status_code=423, detail="This PDF is password-protected. Please unlock it first.")
        source_path = Path(meta["path"])
        display_name = meta["filename"]
        is_temp = True
    elif body.dropzone_name:
        safe = sanitize_filename(body.dropzone_name)
        source_path = (DROPZONE_DIR / safe).resolve()
        if not source_path.is_file() or DROPZONE_DIR.resolve() not in source_path.parents:
            raise HTTPException(status_code=404, detail="Dropzone file not found.")
        display_name = safe
        is_temp = False
        auto_delete = False  # Never wipe user's shared dropzone file on print!
    else:
        raise HTTPException(status_code=400, detail="Provide either staged_id or dropzone_name.")

    try:
        job = printer_engine.submit_job(
            file_path=source_path,
            display_name=display_name,
            printer_name=printer_name,
            copies=body.copies,
            color_mode=body.color_mode,
            page_range=body.page_range,
            orientation=body.orientation,
            fit_to_page=body.fit_to_page,
            auto_delete=auto_delete,
            is_temp_file=is_temp,
            pdf_password=pdf_password,
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        pdf_password = None

    return {"ok": True, "job": job.to_dict()}


@app.post("/api/print/quick")
async def quick_print_upload(
    file: UploadFile = File(...),
    printer: str = Form(""),
    copies: int = Form(1),
    color_mode: str = Form("color"),
    page_range: str = Form(""),
    orientation: str = Form("auto"),
    fit_to_page: bool = Form(True),
    auto_delete: bool = Form(True),
    _tok: str = Depends(require_auth),
):
    """One-shot upload & immediate silent print endpoint."""
    staged = await stage_print_file(file=file, _tok=_tok)
    body = PrintSubmitBody(
        staged_id=staged["id"],
        printer=printer,
        copies=copies,
        color_mode=color_mode,
        page_range=page_range,
        orientation=orientation,
        fit_to_page=fit_to_page,
        auto_delete=auto_delete,
    )
    return await submit_print_job(body=body, _tok=_tok)


@app.post("/api/print/cancel")
async def cancel_print_job(body: CancelJobBody, _tok: str = Depends(require_auth)):
    ok, msg = print_engine.cancel_spooler_job(body.printer, body.job_id)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"ok": True, "message": msg}


@app.post("/api/print/wipe-temp")
async def wipe_temp_folder(_tok: str = Depends(require_auth)):
    count = 0
    with _staged_lock:
        STAGED_PRINTS.clear()
        STAGED_PDF_PASSWORDS.clear()
    for p in TEMP_PRINT_DIR.iterdir():
        if p.is_file() and secure_delete(p):
            count += 1
    return {"ok": True, "wiped": count}


@app.delete("/api/print/history")
async def clear_print_history(_tok: str = Depends(require_auth)):
    printer_engine.clear_history()
    return {"ok": True}


# ============================================================
# Bidirectional File Dropzone Routes
# ============================================================

@app.get("/api/dropzone")
async def list_dropzone(_tok: str = Depends(require_auth)):
    return {"files": _dropzone_snapshot()}


@app.post("/api/dropzone/upload")
async def upload_dropzone(files: list[UploadFile] = File(...), _tok: str = Depends(require_auth)):
    max_bytes = int(config.data.get("max_dropzone_mb", 250)) * 1024 * 1024
    uploaded: list[dict[str, Any]] = []
    errors: list[str] = []

    for f in files:
        head = await f.read(4096)
        ok, result = validate_upload(f.filename or "", head, for_print=False)
        if not ok:
            errors.append(f"{f.filename}: {result}")
            continue

        clean_name = result
        target = DROPZONE_DIR / clean_name
        # Avoid silent overwrite by numbering duplicates
        if target.exists():
            stem = Path(clean_name).stem
            suffix = Path(clean_name).suffix
            counter = 1
            while target.exists():
                target = DROPZONE_DIR / f"{stem} ({counter}){suffix}"
                counter += 1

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
                        raise ValueError(f"Exceeds {config.data.get('max_dropzone_mb', 250)} MB limit.")
                    out.write(chunk)
            uploaded.append({"name": target.name, "size": total})
        except Exception as e:
            secure_delete(target)
            errors.append(f"{f.filename}: {e}")

    snapshot = _dropzone_snapshot()
    await hub.broadcast("dropzone", snapshot)
    return {"ok": len(uploaded) > 0, "uploaded": uploaded, "errors": errors, "files": snapshot}


def _resolve_dropzone_file(filename: str) -> Path:
    safe = sanitize_filename(filename)
    path = (DROPZONE_DIR / safe).resolve()
    if not path.is_file() or DROPZONE_DIR.resolve() not in path.parents:
        raise HTTPException(status_code=404, detail="File not found.")
    return path


@app.get("/api/dropzone/download/{filename}")
async def download_dropzone(filename: str, inline: bool = False, _tok: str = Depends(require_auth)):
    path = _resolve_dropzone_file(filename)
    media, _ = mimetypes.guess_type(str(path))
    if inline:
        return FileResponse(path, media_type=media or "application/octet-stream")
    return FileResponse(path, filename=path.name, media_type=media or "application/octet-stream")


@app.get("/api/dropzone/preview/{filename}")
async def preview_dropzone(filename: str, _tok: str = Depends(require_auth)):
    path = _resolve_dropzone_file(filename)
    try:
        png = print_engine.render_preview_png(path, page_index=0, max_width=360)
        return Response(content=png, media_type="image/png")
    except Exception:
        raise HTTPException(status_code=404, detail="No preview available.")


@app.delete("/api/dropzone/{filename}")
async def delete_dropzone(filename: str, _tok: str = Depends(require_auth)):
    path = _resolve_dropzone_file(filename)
    secure_delete(path)
    snapshot = _dropzone_snapshot()
    await hub.broadcast("dropzone", snapshot)
    return {"ok": True, "files": snapshot}


# ============================================================
# Instant Two-Way Clipboard Sync Routes
# ============================================================

@app.get("/api/clipboard")
async def get_clipboard(_tok: str = Depends(require_auth)):
    current = remote_control.read_clipboard()
    if current:
        _record_clipboard(current, "laptop")
    with _clip_history_lock:
        hist = list(CLIPBOARD_HISTORY)
    return {"current": current, "history": hist}


@app.post("/api/clipboard")
async def set_clipboard(body: ClipboardBody, _tok: str = Depends(require_auth)):
    text = body.text[:50000]
    ok = remote_control.write_clipboard(text)
    if not ok:
        raise HTTPException(status_code=500, detail="Could not write to PC clipboard.")
    entry = _record_clipboard(text, "phone")
    if entry:
        await hub.broadcast("clipboard", entry)
    with _clip_history_lock:
        hist = list(CLIPBOARD_HISTORY)
    return {"ok": True, "current": text, "history": hist}


@app.delete("/api/clipboard")
async def clear_clipboard(_tok: str = Depends(require_auth)):
    global _last_seen_clipboard_hash
    with _clip_history_lock:
        CLIPBOARD_HISTORY.clear()
        _last_seen_clipboard_hash = ""
    remote_control.write_clipboard("")
    await hub.broadcast("clipboard_cleared", {})
    return {"ok": True}


# ============================================================
# Remote PC Control Routes
# ============================================================

def _execute_remote_action(body: RemoteActionBody) -> tuple[bool, str]:
    if not config.data.get("allow_remote_control", True):
        return False, "Remote PC control is disabled in Security Settings."

    t = body.type.lower().strip()
    if t == "move_rel":
        remote_control.mouse_move_relative(body.dx, body.dy)
        return True, "ok"
    if t == "move_abs" and body.nx is not None and body.ny is not None:
        remote_control.mouse_move_normalized(body.nx, body.ny)
        return True, "ok"
    if t == "click":
        remote_control.mouse_click(button=body.button, double=body.double, nx=body.nx, ny=body.ny)
        return True, "clicked"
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
        return ok, f"Pressed {body.key}" if ok else f"Unsupported key: {body.key}"
    if t == "hotkey":
        ok = remote_control.keyboard_hotkey(body.hotkey)
        return ok, f"Triggered {body.hotkey}" if ok else f"Unsupported hotkey: {body.hotkey}"
    if t == "raw_key":
        ok = remote_control.keyboard_send_raw_key(
            body.key, ctrl=body.ctrl, shift=body.shift, alt=body.alt, meta=body.meta
        )
        return ok, f"Key {body.key}" if ok else f"Ignored key: {body.key}"
    if t == "media":
        return remote_control.media_action(body.action)
    if t == "volume":
        return remote_control.set_system_volume_percent(body.volume)
    if t == "launch":
        return remote_control.launch_app(body.app)
    if t == "power":
        if body.action in {"shutdown", "restart", "sleep"} and not body.confirm:
            return False, "Confirmation required for this power action."
        return remote_control.system_power_action(body.action)
    return False, f"Unknown remote action: {body.type}"


@app.post("/api/remote/action")
async def api_remote_action(body: RemoteActionBody, _tok: str = Depends(require_auth)):
    ok, msg = await asyncio.to_thread(_execute_remote_action, body)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"ok": True, "message": msg}


@app.get("/api/remote/screenshot")
async def api_remote_screenshot(
    width: int = Query(1280, ge=320, le=2560),
    quality: int = Query(75, ge=30, le=95),
    cursor: bool = True,
    download: bool = False,
    _tok: str = Depends(require_auth),
):
    if not config.data.get("allow_remote_control", True):
        raise HTTPException(status_code=403, detail="Remote PC control is disabled.")
    try:
        jpeg = await asyncio.to_thread(remote_control.capture_screen_jpeg, width, quality, cursor)
    except Exception as e:
        raise HTTPException(
            status_code=503,
            detail=f"PC screen capture unavailable right now (is the desktop locked?). {e}",
        )
    headers = {"Cache-Control": "no-store"}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="pc_screenshot_{int(time.time())}.jpg"'
    return Response(content=jpeg, media_type="image/jpeg", headers=headers)


# ============================================================
# WebSockets (Live Sync Hub + Ultra-Fast Screen Stream)
# ============================================================

@app.websocket("/ws/events")
async def ws_events(ws: WebSocket):
    if not _require_ws_auth(ws):
        await ws.close(code=4401)
        return
    await hub.connect(ws)
    try:
        # Send immediate initial snapshot
        await ws.send_json(
            {
                "event": "hello",
                "data": {
                    "telemetry": remote_control.get_system_telemetry(),
                    "printers": print_engine.list_printers(),
                },
                "ts": time.time(),
            }
        )
        while True:
            msg = await ws.receive_json()
            if msg.get("type") == "ping":
                await ws.send_json({"event": "pong", "ts": time.time()})
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        await hub.disconnect(ws)


@app.websocket("/ws/screen")
async def ws_screen(ws: WebSocket):
    """High-speed live screen stream + ultra-low-latency mouse/keyboard control socket."""
    if not _require_ws_auth(ws):
        await ws.close(code=4401)
        return
    if not config.data.get("allow_remote_control", True):
        await ws.close(code=4403)
        return

    await ws.accept()
    state = {
        "fps": 6.0,
        "width": 1024,
        "quality": 58,
        "cursor": True,
        "paused": False,
        "running": True,
    }

    async def sender_loop() -> None:
        fail_count = 0
        while state["running"]:
            if state["paused"]:
                await asyncio.sleep(0.2)
                continue
            t0 = time.perf_counter()
            try:
                frame = await asyncio.to_thread(
                    remote_control.capture_screen_jpeg,
                    state["width"],
                    state["quality"],
                    state["cursor"],
                )
                fail_count = 0
                await ws.send_bytes(frame)
            except Exception as e:
                fail_count += 1
                if fail_count == 1:
                    try:
                        await ws.send_json({"event": "screen_error", "detail": f"Display unavailable (is PC locked?): {e}"})
                    except Exception:
                        state["running"] = False
                        break
                if fail_count >= 5:
                    state["running"] = False
                    break
                await asyncio.sleep(0.8)
                continue
            elapsed = time.perf_counter() - t0
            interval = 1.0 / max(1.0, min(18.0, float(state["fps"])))
            sleep_for = max(0.02, interval - elapsed)
            await asyncio.sleep(sleep_for)

    async def receiver_loop() -> None:
        try:
            while state["running"]:
                msg = await ws.receive_json()
                t = msg.get("type")
                if t == "config":
                    if "fps" in msg:
                        state["fps"] = max(1.0, min(15.0, float(msg["fps"])))
                    if "width" in msg:
                        state["width"] = max(480, min(1920, int(msg["width"])))
                    if "quality" in msg:
                        state["quality"] = max(30, min(88, int(msg["quality"])))
                    if "cursor" in msg:
                        state["cursor"] = bool(msg["cursor"])
                    if "paused" in msg:
                        state["paused"] = bool(msg["paused"])
                else:
                    body = RemoteActionBody(**{k: v for k, v in msg.items() if k in RemoteActionBody.model_fields})
                    await asyncio.to_thread(_execute_remote_action, body)
        except Exception:
            state["running"] = False

    send_task = asyncio.create_task(sender_loop())
    recv_task = asyncio.create_task(receiver_loop())
    try:
        await asyncio.wait([send_task, recv_task], return_when=asyncio.FIRST_COMPLETED)
    finally:
        state["running"] = False
        send_task.cancel()
        recv_task.cancel()


def _print_banner(host_ips: list[str], port: int, https: bool) -> None:
    scheme = "https" if https else "http"
    line = "=" * 62
    print(f"\n{line}")
    print("  LANPulse — Local Wi-Fi Print & Remote PC Control Hub")
    print(f"{line}")
    print(f"  Status   : Running 100% locally (Zero internet / cloud)")
    print(f"  Security : {'HTTPS (Encrypted TLS - DEFAULT)' if https else 'HTTP (Unencrypted LAN)'} | Dynamic PIN Auth ON")
    dyn_pin = config.get_pairing_info().get("dynamic_pin")
    if dyn_pin:
        print(f"  LIVE PIN : >>> {dyn_pin} <<<   (Changes on every restart)")
    elif config.initial_pin:
        print(f"  FIRST PIN: >>> {config.initial_pin} <<<   (Change anytime in Settings)")
    else:
        print(f"  PIN      : Custom static PIN ({config.data.get('pin_length', 6)} digits) in config.json")
    print(f"  QR URL   : {_pairing_url()}")
    print(f"  Engine   : {printer_engine.engine_info()['engine']}")
    print("\n  Open on your PHONE (same Wi-Fi or hotspot):")
    for ip in host_ips:
        print(f"    ->  {scheme}://{ip}:{port}")
    print(f"\n  Open on THIS LAPTOP:")
    print(f"    ->  {scheme}://127.0.0.1:{port}")
    print(f"{line}\n")
    sys.stdout.flush()


class EmbeddedServerController:
    """Start / stop LANPulse cleanly from the PyQt5 desktop launcher GUI."""

    def __init__(self, callbacks: dict[str, Any] | None = None) -> None:
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None
        self.running = False
        self.https = True
        self.port = 8443
        if callbacks:
            _gui_callbacks.update(callbacks)

    def start(self, https: bool = True, port: int | None = None) -> tuple[bool, str]:
        global _active_https, _active_port
        if self.running:
            return True, _primary_url()

        # Rotate dynamic pairing code fresh on every Start Sharing click!
        config.rotate_pairing(keep_static_pin=True)
        ips = get_local_ips()
        _active_https = bool(https)
        _active_port = port or (
            int(config.data.get("https_port", 8443)) if _active_https else int(config.data.get("port", 5050))
        )
        self.https = _active_https
        self.port = _active_port

        ssl_kwargs: dict[str, Any] = {}
        if _active_https:
            cert_file, key_file = ensure_self_signed_cert(ips)
            ssl_kwargs = {"ssl_certfile": str(cert_file), "ssl_keyfile": str(key_file)}

        uv_config = uvicorn.Config(
            app,
            host="0.0.0.0",
            port=_active_port,
            log_level="warning",
            use_colors=False,
            ws_ping_interval=20,
            ws_ping_timeout=20,
            **ssl_kwargs,
        )
        self._server = uvicorn.Server(uv_config)
        self.running = True

        def _runner() -> None:
            try:
                self._server.run()
            except Exception as e:
                _notify_gui("server_error", str(e))
            finally:
                self.running = False
                _notify_gui("server_stopped", None)

        self._thread = threading.Thread(target=_runner, daemon=True)
        self._thread.start()
        return True, _primary_url()

    def stop(self) -> None:
        if self._server:
            self._server.should_exit = True
        self.running = False
        discovery.stop()

    def disconnect_all_devices(self) -> int:
        removed = config.revoke_all_sessions(keep_token=None)
        # Rotate QR pairing token & dynamic PIN immediately
        config.rotate_pairing(keep_static_pin=True)
        _notify_gui("session_changed", 0)
        return removed

    def rotate_pairing(self) -> dict[str, Any]:
        info = config.rotate_pairing(keep_static_pin=True)
        info["pairing_url"] = _pairing_url()
        info["base_url"] = _primary_url()
        return info

    def get_pairing_snapshot(self) -> dict[str, Any]:
        info = config.get_pairing_info()
        info["pairing_url"] = _pairing_url()
        info["base_url"] = _primary_url()
        info["lan_ips"] = get_local_ips()
        info["active_ws_clients"] = len(hub.clients)
        info["sessions"] = config.list_sessions()
        return info


def main() -> None:
    global _active_https, _active_port

    parser = argparse.ArgumentParser(description="LANPulse Local Wi-Fi Print & Remote PC Hub")
    parser.add_argument("--host", default="0.0.0.0", help="Bind address (default 0.0.0.0)")
    parser.add_argument("--port", type=int, default=None, help="Port number (default 8443 for HTTPS, 5050 for HTTP)")
    parser.add_argument("--https", action="store_true", help="Enable encrypted local HTTPS (default ON)")
    parser.add_argument("--http", action="store_true", help="Run plain unencrypted HTTP instead of default HTTPS")
    parser.add_argument("--pin", default=None, help="Set a new 4-8 digit PIN on startup")
    args = parser.parse_args()

    if args.pin:
        ok, msg = config.change_pin(args.pin)
        if not ok:
            print(f"[ERROR] {msg}")
            sys.exit(1)
        print(f"[OK] PIN updated.")

    ips = get_local_ips()
    # HTTPS is now DEFAULT for security & Android/iOS browser compatibility!
    _active_https = not bool(args.http)
    _active_port = args.port or (
        int(config.data.get("https_port", 8443)) if _active_https else int(config.data.get("port", 5050))
    )

    ssl_kwargs: dict[str, Any] = {}
    if _active_https:
        cert_file, key_file = ensure_self_signed_cert(ips)
        ssl_kwargs = {"ssl_certfile": str(cert_file), "ssl_keyfile": str(key_file)}

    _print_banner(ips, _active_port, _active_https)
    uvicorn.run(
        app,
        host=args.host,
        port=_active_port,
        log_level="warning",
        use_colors=False,
        ws_ping_interval=20,
        ws_ping_timeout=20,
        **ssl_kwargs,
    )


if __name__ == "__main__":
    main()
