"""
LANPulse Security Module
- PIN hashing (PBKDF2-HMAC-SHA256) & constant-time verification
- Session token management & revocation
- Brute-force rate limiting
- Device IP allowlist filtering
- Self-signed HTTPS SSL certificate generation (with LAN IP SAN)
- Strict file-type sandboxing (extension + magic bytes) & secure deletion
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
import socket
import threading
import time
from pathlib import Path
from typing import Any

import sys

def get_app_dir() -> Path:
    """Writable directory for config, certs, and dropzone (supports PyInstaller .exe)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def get_bundle_dir() -> Path:
    """Read-only directory containing bundled assets like static/."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS")).resolve()
    return Path(__file__).resolve().parent


BASE_DIR = get_app_dir()
BUNDLE_DIR = get_bundle_dir()
CONFIG_PATH = BASE_DIR / "config.json"
CERTS_DIR = BASE_DIR / "certs"
CERT_FILE = CERTS_DIR / "lanpulse.crt"
KEY_FILE = CERTS_DIR / "lanpulse.key"

# Strict extension allowlists
PRINT_ALLOWED_EXTENSIONS = {
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".jfif",
    ".bmp",
    ".webp",
    ".gif",
    ".tif",
    ".tiff",
    ".txt",
    ".md",
    ".csv",
    ".docx",
}

DROPZONE_ALLOWED_EXTENSIONS = PRINT_ALLOWED_EXTENSIONS | {
    ".doc",
    ".xlsx",
    ".xls",
    ".csv",
    ".pptx",
    ".ppt",
    ".odt",
    ".rtf",
    ".md",
    ".json",
    ".xml",
    ".zip",
    ".7z",
    ".tar",
    ".gz",
    ".mp3",
    ".wav",
    ".m4a",
    ".ogg",
    ".mp4",
    ".mkv",
    ".mov",
    ".webm",
    ".heic",
    ".gif",
    ".tiff",
    ".tif",
}

# Explicitly blocked dangerous extensions (defense in depth)
BLOCKED_EXTENSIONS = {
    ".exe", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse",
    ".wsf", ".wsh", ".scr", ".com", ".pif", ".reg", ".hta", ".cpl", ".dll",
    ".sys", ".drv", ".py", ".pyw", ".sh", ".bash", ".jar", ".lnk", ".inf",
}

# Magic byte signatures for strict print file validation
MAGIC_SIGNATURES: dict[str, list[bytes]] = {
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
    ".zip": [b"PK\x03\x04", b"PK\x05\x06"],
}


def get_local_ips() -> list[str]:
    """Return sorted local IPv4 addresses for LAN discovery."""
    ips: set[str] = set()
    # Primary route trick (no packets sent over internet)
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("10.255.255.255", 1))
        ip = sock.getsockname()[0]
        sock.close()
        if ip and not ip.startswith("127."):
            ips.add(ip)
    except OSError:
        pass
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127.") and not ip.startswith("169.254."):
                ips.add(ip)
    except OSError:
        pass
    return sorted(ips) or ["127.0.0.1"]


def _hash_pin(pin: str, salt: str | None = None) -> tuple[str, str]:
    if salt is None:
        salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), bytes.fromhex(salt), 120_000)
    return salt, dk.hex()


def verify_pin_hash(pin: str, salt: str, expected_hex: str) -> bool:
    _, computed = _hash_pin(pin, salt)
    return hmac.compare_digest(computed, expected_hex)


def sanitize_filename(filename: str) -> str:
    """Strip path traversal, control chars, and unsafe Windows filename characters."""
    name = Path(filename or "file").name
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(". ")
    if not name:
        name = "upload"
    # Truncate very long filenames while preserving extension
    if len(name) > 140:
        stem = Path(name).stem[:120]
        suffix = Path(name).suffix[:16]
        name = f"{stem}{suffix}"
    return name


def validate_upload(filename: str, head_bytes: bytes, for_print: bool = False) -> tuple[bool, str]:
    """Validate uploaded file extension and magic bytes against strict sandbox rules."""
    clean = sanitize_filename(filename)
    ext = Path(clean).suffix.lower()

    if not ext:
        return False, "File must have a valid extension."
    if ext in BLOCKED_EXTENSIONS:
        return False, f"File type '{ext}' is blocked for security."

    allowed = PRINT_ALLOWED_EXTENSIONS if for_print else DROPZONE_ALLOWED_EXTENSIONS
    if ext not in allowed:
        scope = "printing" if for_print else "dropzone"
        return False, f"File type '{ext}' is not allowed for {scope}."

    # Magic bytes check for known binary formats
    sigs = MAGIC_SIGNATURES.get(ext)
    if sigs:
        if ext == ".pdf":
            # Tolerate BOM or leading whitespace produced by some scanners/browsers
            if b"%PDF-" not in head_bytes[:1024]:
                return False, "File does not appear to be a valid PDF document."
        elif not any(head_bytes.startswith(sig) for sig in sigs):
            return False, f"File content does not match the '{ext}' format."
        if ext == ".webp" and len(head_bytes) >= 12 and head_bytes[8:12] != b"WEBP":
            return False, "Invalid WEBP image header."

    # Guard against fake .txt containing binary executables (allow UTF-16 BOM text)
    if ext in {".txt", ".md", ".csv"}:
        is_utf16 = head_bytes.startswith((b"\xff\xfe", b"\xfe\xff"))
        if head_bytes.startswith(b"MZ") or (not is_utf16 and b"\x00" in head_bytes[:512]):
            return False, f"Binary content detected in a '{ext}' file."

    return True, clean


def secure_delete(path: Path) -> bool:
    """Overwrite file with zeros before unlinking (ephemeral wipe)."""
    try:
        if not path.exists() or not path.is_file():
            return False
        size = path.stat().st_size
        # Cap overwrite size at 64 MB for instant responsiveness on huge files
        wipe_bytes = min(size, 64 * 1024 * 1024)
        with open(path, "r+b") as f:
            chunk = b"\x00" * 65536
            remaining = wipe_bytes
            while remaining > 0:
                to_write = min(remaining, len(chunk))
                f.write(chunk[:to_write])
                remaining -= to_write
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


class ConfigManager:
    """Thread-safe configuration & session manager."""

    def __init__(self, path: Path = CONFIG_PATH) -> None:
        self.path = path
        self._lock = threading.RLock()
        self.data: dict[str, Any] = {}
        self.initial_pin: str | None = None
        self.dynamic_pin: str | None = None
        self.pair_token: str | None = None
        self.pair_token_created: float = 0.0
        self.sessions: dict[str, dict[str, Any]] = {}
        self.failed_attempts: dict[str, list[float]] = {}
        self._load_or_create()
        self.rotate_pairing(keep_static_pin=False)

    def rotate_pairing(self, keep_static_pin: bool = False) -> dict[str, Any]:
        """Generate a fresh dynamic 6-digit PIN and QR pairing token."""
        with self._lock:
            self.pair_token = secrets.token_urlsafe(20)
            self.pair_token_created = time.time()
            if not keep_static_pin or not self.data.get("static_pin_mode", False):
                pin = f"{secrets.randbelow(900000) + 100000}"
                self.dynamic_pin = pin
                self.data["pin_length"] = len(pin)
            return {
                "pin": self.dynamic_pin or "------",
                "pair_token": self.pair_token,
                "static_pin_mode": bool(self.data.get("static_pin_mode", False)),
            }

    def get_pairing_info(self) -> dict[str, Any]:
        with self._lock:
            if not self.pair_token:
                self.rotate_pairing(keep_static_pin=True)
            return {
                "dynamic_pin": self.dynamic_pin,
                "pair_token": self.pair_token,
                "static_pin_mode": bool(self.data.get("static_pin_mode", False)),
                "pin_length": int(self.data.get("pin_length", 6)),
            }

    def consume_pair_token(self, token: str | None) -> bool:
        """Validate a QR pairing token (expires after 10 minutes or when rotated)."""
        if not token:
            return False
        with self._lock:
            if not self.pair_token:
                return False
            if time.time() - self.pair_token_created > 600.0:
                self.rotate_pairing(keep_static_pin=True)
                return False
            if hmac.compare_digest(str(token).strip(), self.pair_token):
                # Rotate token after successful pair so old QR photos can't be reused
                self.pair_token = secrets.token_urlsafe(20)
                self.pair_token_created = time.time()
                return True
            return False

    def _load_or_create(self) -> None:
        with self._lock:
            if self.path.exists():
                try:
                    self.data = json.loads(self.path.read_text(encoding="utf-8"))
                except (json.JSONDecodeError, OSError):
                    self.data = {}

            changed = False
            if not self.data.get("pin_hash") or not self.data.get("pin_salt"):
                # Generate a clean 6-digit PIN on first launch
                pin = f"{secrets.randbelow(900000) + 100000}"
                salt, pin_hash = _hash_pin(pin)
                self.data["pin_salt"] = salt
                self.data["pin_hash"] = pin_hash
                self.data["pin_length"] = len(pin)
                self.initial_pin = pin
                changed = True

            defaults = {
                "auth_enabled": True,
                "static_pin_mode": False,
                "secret_key": secrets.token_hex(32),
                "allowed_ips": [],          # Empty = allow any LAN device with valid PIN
                "ip_filter_enabled": False,
                "auto_delete_printed": True,
                "max_print_mb": 50,
                "max_dropzone_mb": 250,
                "session_ttl_hours": 168,   # 7 days
                "port": 5050,
                "https_port": 8443,
                "default_printer": "",
                "clipboard_auto_push": True,
                "allow_remote_control": True,
                "device_name": socket.gethostname(),
            }
            for k, v in defaults.items():
                if k not in self.data:
                    self.data[k] = v
                    changed = True

            if changed:
                self._save()

    def _save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def public_settings(self) -> dict[str, Any]:
        with self._lock:
            return {
                "auth_enabled": bool(self.data.get("auth_enabled", True)),
                "ip_filter_enabled": bool(self.data.get("ip_filter_enabled", False)),
                "allowed_ips": list(self.data.get("allowed_ips", [])),
                "auto_delete_printed": bool(self.data.get("auto_delete_printed", True)),
                "max_print_mb": int(self.data.get("max_print_mb", 50)),
                "max_dropzone_mb": int(self.data.get("max_dropzone_mb", 250)),
                "session_ttl_hours": int(self.data.get("session_ttl_hours", 168)),
                "default_printer": str(self.data.get("default_printer", "")),
                "clipboard_auto_push": bool(self.data.get("clipboard_auto_push", True)),
                "allow_remote_control": bool(self.data.get("allow_remote_control", True)),
                "device_name": str(self.data.get("device_name", socket.gethostname())),
                "pin_length": int(self.data.get("pin_length", 6)),
            }

    def update_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            allowed_keys = {
                "auth_enabled",
                "static_pin_mode",
                "ip_filter_enabled",
                "allowed_ips",
                "auto_delete_printed",
                "max_print_mb",
                "max_dropzone_mb",
                "default_printer",
                "clipboard_auto_push",
                "allow_remote_control",
                "device_name",
            }
            for k, v in updates.items():
                if k not in allowed_keys:
                    continue
                if k == "allowed_ips" and isinstance(v, list):
                    valid_ips = []
                    for item in v:
                        s = str(item).strip()
                        if not s:
                            continue
                        try:
                            ipaddress.ip_address(s)
                            valid_ips.append(s)
                        except ValueError:
                            # Also allow CIDR subnets like 192.168.1.0/24
                            try:
                                ipaddress.ip_network(s, strict=False)
                                valid_ips.append(s)
                            except ValueError:
                                continue
                    self.data[k] = sorted(set(valid_ips))
                elif k in {"max_print_mb", "max_dropzone_mb"}:
                    self.data[k] = max(5, min(2048, int(v)))
                elif k == "device_name":
                    self.data[k] = str(v).strip()[:40] or socket.gethostname()
                elif k == "default_printer":
                    self.data[k] = str(v).strip()[:200]
                else:
                    self.data[k] = bool(v)
            self._save()
            return self.public_settings()

    def change_pin(self, new_pin: str) -> tuple[bool, str]:
        pin = str(new_pin).strip()
        if not pin.isdigit() or not (4 <= len(pin) <= 8):
            return False, "PIN must be 4 to 8 digits."
        with self._lock:
            salt, pin_hash = _hash_pin(pin)
            self.data["pin_salt"] = salt
            self.data["pin_hash"] = pin_hash
            self.data["pin_length"] = len(pin)
            self.data["static_pin_mode"] = True
            self.initial_pin = None
            self.dynamic_pin = None
            self._save()
        return True, "Custom static PIN updated successfully."

    def is_ip_allowed(self, client_ip: str | None) -> bool:
        if not client_ip:
            return False
        # Always allow host loopback
        if client_ip in {"127.0.0.1", "::1", "localhost"}:
            return True
        with self._lock:
            if not self.data.get("ip_filter_enabled", False):
                return True
            allowlist = self.data.get("allowed_ips", [])
            if not allowlist:
                return True
            try:
                ip_obj = ipaddress.ip_address(client_ip)
            except ValueError:
                return False
            for entry in allowlist:
                try:
                    if "/" in entry:
                        if ip_obj in ipaddress.ip_network(entry, strict=False):
                            return True
                    elif ip_obj == ipaddress.ip_address(entry):
                        return True
                except ValueError:
                    continue
            return False

    def check_rate_limit(self, client_ip: str) -> tuple[bool, int]:
        """Allow 6 wrong attempts per 5-minute window per IP."""
        now = time.time()
        window = 300.0
        max_attempts = 6
        with self._lock:
            history = [t for t in self.failed_attempts.get(client_ip, []) if now - t < window]
            self.failed_attempts[client_ip] = history
            if len(history) >= max_attempts:
                wait_sec = int(window - (now - history[0])) + 1
                return False, max(1, wait_sec)
            return True, 0

    def record_auth_result(self, client_ip: str, success: bool) -> None:
        with self._lock:
            if success:
                self.failed_attempts.pop(client_ip, None)
            else:
                self.failed_attempts.setdefault(client_ip, []).append(time.time())

    def verify_pin(self, pin: str) -> bool:
        candidate = str(pin).strip()
        with self._lock:
            dyn = self.dynamic_pin
            static_mode = bool(self.data.get("static_pin_mode", False))
            salt = str(self.data.get("pin_salt", ""))
            expected = str(self.data.get("pin_hash", ""))
        # Accept current dynamic PIN first (when active)
        if dyn and hmac.compare_digest(candidate, dyn):
            return True
        if static_mode or not dyn:
            if salt and expected:
                return verify_pin_hash(candidate, salt, expected)
        return False

    def create_session(self, client_ip: str, user_agent: str) -> str:
        token = secrets.token_urlsafe(32)
        now = time.time()
        with self._lock:
            ttl = float(self.data.get("session_ttl_hours", 168)) * 3600.0
            device_label = _friendly_device(user_agent)
            self.sessions[token] = {
                "token_id": token[:8],
                "ip": client_ip,
                "device": device_label,
                "user_agent": (user_agent or "")[:140],
                "created_at": now,
                "last_seen": now,
                "expires_at": now + ttl,
            }
            self._prune_sessions()
        return token

    def validate_session(self, token: str | None, client_ip: str | None = None) -> bool:
        with self._lock:
            if not self.data.get("auth_enabled", True):
                return True
            if not token:
                return False
            self._prune_sessions()
            sess = self.sessions.get(token)
            if not sess:
                return False
            sess["last_seen"] = time.time()
            if client_ip:
                sess["ip"] = client_ip
            return True

    def list_sessions(self) -> list[dict[str, Any]]:
        with self._lock:
            self._prune_sessions()
            return [
                {
                    "token_id": s["token_id"],
                    "ip": s["ip"],
                    "device": s["device"],
                    "created_at": s["created_at"],
                    "last_seen": s["last_seen"],
                }
                for s in sorted(self.sessions.values(), key=lambda x: x["last_seen"], reverse=True)
            ]

    def revoke_session(self, token: str) -> None:
        with self._lock:
            self.sessions.pop(token, None)

    def revoke_all_sessions(self, keep_token: str | None = None) -> int:
        with self._lock:
            count = 0
            for t in list(self.sessions.keys()):
                if t != keep_token:
                    self.sessions.pop(t, None)
                    count += 1
            return count

    def _prune_sessions(self) -> None:
        now = time.time()
        expired = [t for t, s in self.sessions.items() if s.get("expires_at", 0) < now]
        for t in expired:
            self.sessions.pop(t, None)


def _friendly_device(ua: str) -> str:
    low = (ua or "").lower()
    if "iphone" in low:
        return "iPhone"
    if "ipad" in low:
        return "iPad"
    if "android" in low:
        return "Android Phone" if "mobile" in low else "Android Tablet"
    if "windows" in low:
        return "Windows PC"
    if "macintosh" in low or "mac os" in low:
        return "Mac"
    if "linux" in low:
        return "Linux Device"
    return "Web Device"


def ensure_self_signed_cert(ips: list[str] | None = None) -> tuple[Path, Path]:
    """Generate a self-signed TLS certificate valid for localhost and all LAN IPs."""
    CERTS_DIR.mkdir(parents=True, exist_ok=True)
    target_ips = ips or get_local_ips()

    # Reuse existing cert if valid for at least 7 more days and covers primary LAN IP
    if CERT_FILE.exists() and KEY_FILE.exists():
        try:
            from cryptography import x509

            cert = x509.load_pem_x509_certificate(CERT_FILE.read_bytes())
            now = datetime.datetime.now(datetime.timezone.utc)
            not_after = cert.not_valid_after_utc
            san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            san_ips = {str(ip) for ip in san.get_values_for_type(x509.IPAddress)}
            if not_after > now + datetime.timedelta(days=7) and all(ip in san_ips for ip in target_ips):
                return CERT_FILE, KEY_FILE
        except Exception:
            pass

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.COUNTRY_NAME, "IN"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "LANPulse Local Hub"),
            x509.NameAttribute(NameOID.COMMON_NAME, "LANPulse Local Server"),
        ]
    )

    alt_names: list[x509.GeneralName] = [
        x509.DNSName("localhost"),
        x509.DNSName(socket.gethostname()),
        x509.IPAddress(ipaddress.IPv4Address("127.0.0.1")),
    ]
    seen = {"127.0.0.1"}
    for ip in target_ips:
        if ip in seen:
            continue
        try:
            alt_names.append(x509.IPAddress(ipaddress.ip_address(ip)))
            seen.add(ip)
        except ValueError:
            continue

    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=365))
        .add_extension(x509.SubjectAlternativeName(alt_names), critical=False)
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
