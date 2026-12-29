"""
TrayBeam Cyber Cafe Edition — Role-Based Security, Upload Sandbox & TLS Helper
Strict isolation between:
  - OWNER: Full counter, pricing, reports, printers, staff/owner PINs, audit logs.
  - STAFF: Approve/reject/print customer jobs, mark paid, view queue & printers.
  - GUEST: Customer counter QR upload & own order tracking ONLY (never sees other orders or PC!).
"""

from __future__ import annotations

import datetime
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path
from typing import Any

RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def _resolve_app_base_dir() -> Path:
    """ALWAYS store user data in %LOCALAPPDATA%\\TrayBeamCafe for compiled EXEs
    (just like WhatsApp / VS Code / Chrome — NEVER create folders inside Downloads or Desktop!).
    Portable mode activates ONLY if a user intentionally creates a '.portable' marker file next to the EXE."""
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        if (exe_dir / ".portable").is_file():
            return exe_dir
        local_app = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if local_app:
            app_dir = Path(local_app) / "TrayBeamCafe"
            app_dir.mkdir(parents=True, exist_ok=True)
            return app_dir
        fallback = Path.home() / "TrayBeamCafe"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback
    return Path(__file__).resolve().parent


BASE_DIR = _resolve_app_base_dir()
AUTH_PATH = BASE_DIR / "auth.json"
CERTS_DIR = BASE_DIR / "certs"
CERT_FILE = CERTS_DIR / "cafe.crt"
KEY_FILE = CERTS_DIR / "cafe.key"

ALLOWED_EXTENSIONS = {
    ".pdf", ".png", ".jpg", ".jpeg", ".jfif", ".bmp", ".webp", ".gif", ".tif", ".tiff",
    ".txt", ".md", ".csv", ".docx",
}

BLOCKED_EXTENSIONS = {
    ".exe", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".js", ".jse", ".wsf",
    ".scr", ".com", ".pif", ".reg", ".hta", ".dll", ".py", ".sh", ".jar", ".lnk",
}

MAGIC_SIGS: dict[str, list[bytes]] = {
    ".pdf": [b"%PDF-"],
    ".png": [b"\x89PNG\r\n\x1a\n"],
    ".jpg": [b"\xff\xd8\xff"],
    ".jpeg": [b"\xff\xd8\xff"],
    ".jfif": [b"\xff\xd8\xff"],
    ".bmp": [b"BM"],
    ".webp": [b"RIFF"],
    ".gif": [b"GIF87a", b"GIF89a"],
    ".tif": [b"II*\x00", b"MM\x00*"],
    ".tiff": [b"II*\x00", b"MM\x00*"],
    ".docx": [b"PK\x03\x04", b"PK\x05\x06"],
}


def get_local_ips() -> list[str]:
    ips: set[str] = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith("127."):
            ips.add(ip)
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127.") and not ip.startswith("169.254."):
                ips.add(ip)
    except OSError:
        pass
    return sorted(ips) or ["127.0.0.1"]


def _hash_pin(pin: str, salt: str | None = None) -> tuple[str, str]:
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), bytes.fromhex(salt), 120_000)
    return salt, dk.hex()


def _verify_pin_hash(pin: str, salt: str, expected: str) -> bool:
    _, computed = _hash_pin(pin, salt)
    return hmac.compare_digest(computed, expected)


def sanitize_filename(filename: str) -> str:
    name = Path(filename or "document").name
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(". ") or "document"
    if len(name) > 120:
        name = Path(name).stem[:100] + Path(name).suffix[:16]
    return name


def validate_upload(filename: str, head: bytes) -> tuple[bool, str]:
    clean = sanitize_filename(filename)
    ext = Path(clean).suffix.lower()
    if not ext or ext in BLOCKED_EXTENSIONS:
        return False, f"File type '{ext or 'unknown'}' is blocked for security."
    if ext not in ALLOWED_EXTENSIONS:
        return False, f"File type '{ext}' is not supported. Upload PDF, DOCX, JPG, PNG, or TXT."
    sigs = MAGIC_SIGS.get(ext)
    if sigs:
        if ext == ".pdf":
            if b"%PDF-" not in head[:1024]:
                return False, "File does not look like a valid PDF."
        elif not any(head.startswith(s) for s in sigs):
            return False, f"Content does not match '{ext}' format."
        if ext == ".webp" and len(head) >= 12 and head[8:12] != b"WEBP":
            return False, "Invalid WEBP image header."
    if ext in {".txt", ".md", ".csv"}:
        is_utf16 = head.startswith((b"\xff\xfe", b"\xfe\xff"))
        if head.startswith(b"MZ") or (not is_utf16 and b"\x00" in head[:512]):
            return False, "Binary content detected in text file."
    return True, clean


# ============================================================
# Multi-Layer Incoming File Malware Scanner
# Layer 1: Heuristic binary / script / PDF-exploit / ZIP-bomb guard
# Layer 2: Microsoft Windows Defender (MpCmdRun.exe) real AV scan
# Layer 3: Optional ClamAV (clamscan) if installed on PATH
# ============================================================

_DANGEROUS_PDF_TOKENS = (
    b"/Launch",
    b"/JavaScript",
    b"/JS ",
    b"/JS(",
    b"/JS<",
    b"/EmbeddedFile",
)


def _find_defender_exe() -> Path | None:
    if os.name != "nt":
        return None
    plat = Path(r"C:\ProgramData\Microsoft\Windows Defender\Platform")
    if plat.is_dir():
        candidates = sorted(
            (p / "MpCmdRun.exe" for p in plat.iterdir() if p.is_dir() and (p / "MpCmdRun.exe").is_file()),
            reverse=True,
        )
        if candidates:
            return candidates[0]
    std = Path(r"C:\Program Files\Windows Defender\MpCmdRun.exe")
    return std if std.is_file() else None


def _find_clamscan() -> str | None:
    return shutil.which("clamscan")


def malware_scanner_status() -> dict[str, Any]:
    defender = _find_defender_exe()
    clam = _find_clamscan()
    engines = ["Heuristics (PE/PDF/ZIP)"]
    if defender:
        engines.insert(0, "Windows Defender")
    if clam:
        engines.append("ClamAV")
    return {
        "active": True,
        "heuristics": True,
        "defender": bool(defender),
        "defender_path": str(defender) if defender else "",
        "clamav": bool(clam),
        "engines": engines,
        "label": " + ".join(engines),
        "data_dir": str(BASE_DIR),
    }


def _heuristic_scan(path: Path) -> tuple[bool, str]:
    ext = path.suffix.lower()
    try:
        size = path.stat().st_size
    except OSError:
        return False, "Uploaded file could not be read for security scanning."
    if size <= 0:
        return False, "Empty file rejected."

    try:
        with open(path, "rb") as fh:
            head = fh.read(8192)
    except OSError:
        return False, "Uploaded file could not be opened for security scanning."

    # 1) Reject disguised executables/scripts hiding behind safe extensions
    if head.startswith(b"MZ"):
        return False, "Blocked disguised Windows executable (PE/MZ binary)."
    if head.startswith(b"\x7fELF"):
        return False, "Blocked disguised Linux executable (ELF binary)."
    if head.startswith(b"#!") and ext not in {".md"}:
        return False, "Blocked executable script header."
    low_head = head[:2048].lower()
    if ext in {".txt", ".csv", ".md"}:
        if any(tok in low_head for tok in (b"<script", b"powershell -", b"cmd.exe /c", b"wscript.shell", b"eval(base64")):
            return False, "Blocked suspicious script payload inside text file."

    # 2) Scan PDFs for active launch/JavaScript/embedded-file exploits
    if ext == ".pdf":
        try:
            with open(path, "rb") as fh:
                chunk_scan = fh.read(min(size, 4 * 1024 * 1024))
            has_launch = b"/Launch" in chunk_scan
            has_js = (b"/JavaScript" in chunk_scan) or (b"/JS " in chunk_scan) or (b"/JS(" in chunk_scan) or (b"/JS<" in chunk_scan)
            has_oa = b"/OpenAction" in chunk_scan
            if has_launch:
                return False, "Blocked PDF containing unsafe /Launch action."
            if has_js and has_oa:
                return False, "Blocked PDF containing auto-executing JavaScript (/OpenAction + /JS)."
            # Check for EICAR test string inside PDFs too (useful for safe AV testing)
            if b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE" in chunk_scan:
                return False, "Malware test signature (EICAR) detected and blocked."
        except OSError:
            return False, "Could not inspect PDF safely."

    # 3) Always detect standard harmless EICAR test virus inside plain text/files
    if b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE" in head:
        return False, "Malware test signature (EICAR) detected and blocked."

    # 4) Inspect DOCX / ZIP archives for zip-bombs, traversal, macros, or nested executables
    if ext in {".docx", ".zip"}:
        try:
            with zipfile.ZipFile(path, "r") as zf:
                infos = zf.infolist()
                if len(infos) > 5000:
                    return False, "Blocked archive with excessive file count (possible zip bomb)."
                total_uncomp = 0
                for info in infos:
                    nm = info.filename.replace("\\", "/")
                    if nm.startswith("/") or ".." in nm.split("/"):
                        return False, "Blocked archive containing unsafe path traversal."
                    inner_ext = Path(nm).suffix.lower()
                    if inner_ext in BLOCKED_EXTENSIONS:
                        return False, f"Blocked archive containing executable/script '{inner_ext}'."
                    if nm.lower().endswith("vbaproject.bin"):
                        return False, "Blocked Office file containing embedded VBA macros."
                    total_uncomp += max(0, info.file_size)
                    if total_uncomp > 300 * 1024 * 1024:
                        return False, "Blocked oversized archive (possible zip bomb)."
                if size > 0 and (total_uncomp / max(size, 1)) > 150:
                    return False, "Blocked suspicious high-ratio archive (possible zip bomb)."
        except zipfile.BadZipFile:
            return False, "Corrupted or malformed archive rejected."
        except Exception:
            return False, "Archive failed safety inspection."

    return True, "clean"


def scan_file_for_malware(path: Path) -> dict[str, Any]:
    """Scan an uploaded file on disk before exposing it to staff/customers.
    Returns {'clean': bool, 'engine': str, 'reason': str}."""
    engines_used = ["Heuristics"]
    ok_h, msg_h = _heuristic_scan(path)
    if not ok_h:
        return {"clean": False, "engine": "Heuristics", "reason": msg_h}

    # Layer 2: Windows Defender CLI scan (zero cloud upload, built into Win 10/11)
    defender = _find_defender_exe()
    if defender:
        engines_used.insert(0, "Windows Defender")
        try:
            kw: dict[str, Any] = {"timeout": 25, "capture_output": True, "text": True}
            if os.name == "nt":
                kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
            proc = subprocess.run(
                [str(defender), "-Scan", "-ScanType", "3", "-File", str(path), "-DisableRemediation"],
                **kw,
            )
            if proc.returncode == 2:
                return {
                    "clean": False,
                    "engine": "Windows Defender",
                    "reason": "Threat detected by Microsoft Windows Defender and blocked immediately.",
                }
        except subprocess.TimeoutExpired:
            pass
        except Exception:
            pass

    # Layer 3: Optional ClamAV
    clam = _find_clamscan()
    if clam:
        engines_used.append("ClamAV")
        try:
            kw = {"timeout": 25, "capture_output": True, "text": True}
            if os.name == "nt":
                kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
            proc = subprocess.run([clam, "--no-summary", str(path)], **kw)
            if proc.returncode == 1:
                return {
                    "clean": False,
                    "engine": "ClamAV",
                    "reason": "Threat detected by ClamAV and blocked immediately.",
                }
        except Exception:
            pass

    return {"clean": True, "engine": " + ".join(engines_used), "reason": "clean"}


def secure_delete(path: Path) -> bool:
    try:
        if not path.exists() or not path.is_file():
            return False
        size = min(path.stat().st_size, 64 * 1024 * 1024)
        with open(path, "r+b") as f:
            chunk = b"\x00" * 65536
            rem = size
            while rem > 0:
                n = min(rem, len(chunk))
                f.write(chunk[:n])
                rem -= n
            f.flush()
            os.fsync(f.fileno())
        path.unlink(missing_ok=True)
        return True
    except OSError:
        try:
            path.unlink(missing_ok=True)
            return True
        except OSError:
            return False


class RoleAuthManager:
    def __init__(self, path: Path = AUTH_PATH) -> None:
        self.path = path
        self._lock = threading.RLock()
        self.data: dict[str, Any] = {}
        self.initial_owner_pin: str | None = None
        self.initial_staff_pin: str | None = None
        self.needs_setup: bool = False
        self.desktop_login_tokens: dict[str, float] = {}
        self.sessions: dict[str, dict[str, Any]] = {}
        self.failed_attempts: dict[str, list[float]] = {}
        self._load_or_create()

    def _load_or_create(self) -> None:
        with self._lock:
            if self.path.exists():
                try:
                    self.data = json.loads(self.path.read_text(encoding="utf-8"))
                except Exception:
                    self.data = {}
            changed = False
            if not self.data.get("owner_pin_hash"):
                self.needs_setup = True
                pin = f"{secrets.randbelow(900000) + 100000}"
                salt, h = _hash_pin(pin)
                self.data["owner_pin_salt"] = salt
                self.data["owner_pin_hash"] = h
                self.initial_owner_pin = pin
                changed = True
            if not self.data.get("staff_pin_hash"):
                spin = f"{secrets.randbelow(9000) + 1000}"
                ssalt, sh = _hash_pin(spin)
                self.data["staff_pin_salt"] = ssalt
                self.data["staff_pin_hash"] = sh
                self.initial_staff_pin = spin
                changed = True
            if not self.data.get("kiosk_secret"):
                # Permanent counter QR key (can be rotated anytime by Owner!)
                self.data["kiosk_secret"] = secrets.token_urlsafe(12)
                changed = True
            if changed:
                self._save()

    def complete_initial_setup(self, owner_pin: str, staff_pin: str) -> tuple[bool, str]:
        """Called by the Desktop GUI first-time setup wizard so Owner picks their own PINs."""
        ok1, m1 = self.change_pin("owner", owner_pin)
        if not ok1:
            return False, f"Owner PIN: {m1}"
        if staff_pin.strip():
            ok2, m2 = self.change_pin("staff", staff_pin)
            if not ok2:
                return False, f"Staff PIN: {m2}"
        with self._lock:
            self.data["setup_completed"] = True
            self.needs_setup = False
            self._save()
        return True, "Shop credentials saved!"

    def create_desktop_owner_token(self) -> str:
        """One-time short-lived token (60s) so the Desktop GUI opens the Admin Dashboard logged in."""
        tok = secrets.token_urlsafe(24)
        with self._lock:
            now = time.time()
            self.desktop_login_tokens = {k: v for k, v in self.desktop_login_tokens.items() if v > now}
            self.desktop_login_tokens[tok] = now + 60.0
        return tok

    def consume_desktop_owner_token(self, tok: str, ip: str, user_agent: str) -> str | None:
        if not tok:
            return None
        with self._lock:
            exp = self.desktop_login_tokens.pop(tok, None)
            if not exp or exp < time.time():
                return None
            sess_tok = secrets.token_urlsafe(32)
            self.sessions[sess_tok] = {
                "role": "owner",
                "ip": ip,
                "device": _friendly_device(user_agent) + " (Desktop)",
                "created_at": time.time(),
                "last_seen": time.time(),
                "expires_at": time.time() + 7 * 86400,
            }
            return sess_tok

    def _save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def get_kiosk_secret(self) -> str:
        with self._lock:
            return str(self.data.get("kiosk_secret", ""))

    def rotate_kiosk_secret(self) -> str:
        with self._lock:
            self.data["kiosk_secret"] = secrets.token_urlsafe(12)
            self._save()
            return self.data["kiosk_secret"]

    def check_rate_limit(self, ip: str) -> tuple[bool, int]:
        now = time.time()
        with self._lock:
            hist = [t for t in self.failed_attempts.get(ip, []) if now - t < 300]
            self.failed_attempts[ip] = hist
            if len(hist) >= 6:
                return False, max(1, int(300 - (now - hist[0])))
            return True, 0

    def hash_new_pin(self, pin: str) -> tuple[str, str]:
        return _hash_pin(pin)

    def verify_staff_account(self, pin: str, salt: str, expected_hash: str) -> bool:
        return _verify_pin_hash(str(pin).strip(), salt, expected_hash)

    def create_session_for_staff(self, staff_id: str, display_name: str, allow_remote: bool, ip: str, user_agent: str) -> str:
        token = secrets.token_urlsafe(32)
        with self._lock:
            self.failed_attempts.pop(ip, None)
            self.sessions[token] = {
                "role": "staff",
                "staff_id": staff_id,
                "staff_name": display_name,
                "allow_remote": bool(allow_remote),
                "ip": ip,
                "device": _friendly_device(user_agent),
                "created_at": time.time(),
                "last_seen": time.time(),
                "expires_at": time.time() + 7 * 86400,
            }
        return token

    def revoke_staff_sessions(self, staff_id: str) -> None:
        sid = staff_id.strip().upper()
        with self._lock:
            for k in [k for k, s in self.sessions.items() if s.get("staff_id") == sid]:
                self.sessions.pop(k, None)

    def update_live_staff_remote(self, staff_id: str, allow_remote: bool) -> None:
        sid = staff_id.strip().upper()
        with self._lock:
            for s in self.sessions.values():
                if s.get("staff_id") == sid:
                    s["allow_remote"] = bool(allow_remote)

    def login_with_pin(self, pin: str, ip: str, user_agent: str, mode: str = "auto") -> tuple[str | None, str | None]:
        candidate = str(pin).strip()
        with self._lock:
            role: str | None = None
            if mode in {"auto", "owner"} and _verify_pin_hash(candidate, self.data["owner_pin_salt"], self.data["owner_pin_hash"]):
                role = "owner"
            elif mode in {"auto", "staff"} and _verify_pin_hash(candidate, self.data["staff_pin_salt"], self.data["staff_pin_hash"]):
                role = "staff"
            else:
                self.failed_attempts.setdefault(ip, []).append(time.time())
                return None, None
            self.failed_attempts.pop(ip, None)
            token = secrets.token_urlsafe(32)
            self.sessions[token] = {
                "role": role,
                "staff_id": "STAFF" if role == "staff" else "OWNER",
                "staff_name": "Shared Staff" if role == "staff" else "Owner",
                "allow_remote": role == "owner",
                "ip": ip,
                "device": _friendly_device(user_agent),
                "created_at": time.time(),
                "last_seen": time.time(),
                "expires_at": time.time() + 7 * 86400,
            }
            return token, role

    def get_session(self, token: str | None) -> dict[str, Any] | None:
        if not token:
            return None
        with self._lock:
            sess = self.sessions.get(token)
            if not sess or sess["expires_at"] < time.time():
                self.sessions.pop(token, None)
                return None
            sess["last_seen"] = time.time()
            return dict(sess)

    def revoke_session(self, token: str) -> None:
        with self._lock:
            self.sessions.pop(token, None)

    def list_sessions(self) -> list[dict[str, Any]]:
        now = time.time()
        with self._lock:
            for k in [k for k, s in self.sessions.items() if s["expires_at"] < now]:
                self.sessions.pop(k, None)
            return [
                {"token_id": k[:8], "role": s["role"], "ip": s["ip"], "device": s["device"], "last_seen": s["last_seen"]}
                for k, s in self.sessions.items()
            ]

    def change_pin(self, role: str, new_pin: str) -> tuple[bool, str]:
        pin = str(new_pin).strip()
        if not pin.isdigit() or not (4 <= len(pin) <= 8):
            return False, "PIN must be 4 to 8 digits."
        with self._lock:
            salt, h = _hash_pin(pin)
            if role == "owner":
                self.data["owner_pin_salt"] = salt
                self.data["owner_pin_hash"] = h
                self.initial_owner_pin = None
            elif role == "staff":
                self.data["staff_pin_salt"] = salt
                self.data["staff_pin_hash"] = h
                self.initial_staff_pin = None
            else:
                return False, "Invalid role."
            self._save()
        return True, f"{role.capitalize()} PIN updated!"


def _friendly_device(ua: str) -> str:
    low = (ua or "").lower()
    if "iphone" in low:
        return "iPhone"
    if "android" in low:
        return "Android"
    if "windows" in low:
        return "Windows PC"
    if "mac" in low:
        return "Mac"
    return "Browser"


def ensure_self_signed_cert(ips: list[str] | None = None) -> tuple[Path, Path]:
    CERTS_DIR.mkdir(parents=True, exist_ok=True)
    target_ips = ips or get_local_ips()
    if CERT_FILE.exists() and KEY_FILE.exists():
        try:
            from cryptography import x509

            cert = x509.load_pem_x509_certificate(CERT_FILE.read_bytes())
            now = datetime.datetime.now(datetime.timezone.utc)
            san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            san_ips = {str(ip) for ip in san.get_values_for_type(x509.IPAddress)}
            if cert.not_valid_after_utc > now + datetime.timedelta(days=7) and all(ip in san_ips for ip in target_ips):
                return CERT_FILE, KEY_FILE
        except Exception:
            pass

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "TrayBeam Cyber Cafe"),
        x509.NameAttribute(NameOID.COMMON_NAME, "TrayBeam Cyber Cafe Local Server"),
    ])
    alt = [x509.DNSName("localhost"), x509.IPAddress(ipaddress.IPv4Address("127.0.0.1"))]
    for ip in target_ips:
        if ip != "127.0.0.1":
            try:
                alt.append(x509.IPAddress(ipaddress.ip_address(ip)))
            except ValueError:
                pass
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=365))
        .add_extension(x509.SubjectAlternativeName(alt), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .sign(key, hashes.SHA256())
    )
    KEY_FILE.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    CERT_FILE.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return CERT_FILE, KEY_FILE
