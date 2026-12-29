"""
TrayBeam Cyber Café Edition — Offline Cryptographic Licensing & 14-Day Trial Engine
- Asymmetric Ed25519 signature verification (only the vendor's private key can mint keys!).
- Binds keys to Organisation ID (LP-XXXX-XXXX) and optionally Windows Machine ID.
- Tamper-resistant 14-day free trial anchored in BOTH license.dat AND Windows Registry
  with monotonic high-water timestamp to detect clock rollback.
- Supports 3 commercial 1-year plans: SOLO_1PC, CAFE_3PC, CAFE_5PC.
- Soft-lock after trial/license expiry: keeps reports, backup & License activation open,
  while pausing new customer uploads, printing, and staff creation.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import platform
import threading
import time
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

# Public Ed25519 verification key ONLY — private signing key NEVER ships in the app!
PUBLIC_KEY_B64 = "yBXSOXuYIKw5CWMsX0roi9IHQB-k-FDfm6AFkXLmgMA"

TRIAL_DAYS = 14
CLOCK_ROLLBACK_TOLERANCE_SEC = 600  # 10 min DST/NTP grace
REG_SUBKEY = r"Software\TrayBeam\CafeTrial"

DEFAULT_PLANS: dict[str, dict[str, Any]] = {
    "SOLO_1PC": {
        "code": "SOLO_1PC",
        "name": "1-PC Solo Counter",
        "badge": "SINGLE DESK",
        "max_pcs": 1,
        "max_staff": 0,
        "allow_staff": False,
        "allow_remote": False,
        "price_inr": 999,
        "billing": "per year",
        "summary": "All essential print, QR dropzone, edit & revenue features for a single counter PC.",
        "features": [
            "1 PC System (Host Counter Only)",
            "5G Drop + Wi-Fi LAN Customer QR",
            "Silent Print + Color / B&W Routing",
            "Customer Drop Zone & File Exchange",
            "Edit / Prep Studio (Rotate, Compress, Watermark, Lock)",
            "Revenue Ledger, CSV & PDF Reports",
            "No Staff IDs / Multi-PC Portal",
        ],
    },
    "CAFE_3PC": {
        "code": "CAFE_3PC",
        "name": "3-PC Cyber Café",
        "badge": "MOST POPULAR",
        "max_pcs": 3,
        "max_staff": 2,
        "allow_staff": True,
        "allow_remote": True,
        "price_inr": 1999,
        "billing": "per year",
        "summary": "Full Cyber Café suite with Staff IDs, Staff Portal & Remote PC Control for up to 3 PCs.",
        "features": [
            "Up to 3 PCs (Host + 2 Staff PCs)",
            "Everything in 1-PC Solo Counter",
            "Individual Staff IDs & Role-Locked Portal",
            "Remote PC Control & Live Staff Screen View",
            "Cross-PC Clipboard Beam & Private Dropzone",
            "Audit Log & Encrypted Backups",
        ],
    },
    "CAFE_5PC": {
        "code": "CAFE_5PC",
        "name": "5-PC Pro Centre",
        "badge": "BEST VALUE",
        "max_pcs": 5,
        "max_staff": 4,
        "allow_staff": True,
        "allow_remote": True,
        "price_inr": 2999,
        "billing": "per year",
        "summary": "Complete multi-counter command centre for busy print shops & CSC centres up to 5 PCs.",
        "features": [
            "Up to 5 PCs (Host + 4 Staff PCs)",
            "Everything in 3-PC Cyber Café",
            "Multi-Staff Permissions & Remote Access Control",
            "Watched Folder Auto-Print (CorelDRAW / Photoshop)",
            "Priority Direct Phone & WhatsApp Support",
        ],
    },
}

PLAN_ORDER = ["SOLO_1PC", "CAFE_3PC", "CAFE_5PC"]


def _b64u_decode(s: str) -> bytes:
    pad = "=" * ((4 - len(s) % 4) % 4)
    return base64.urlsafe_b64decode((s.strip() + pad).encode("ascii"))


def _b64u_encode(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode("ascii").rstrip("=")


def get_machine_id() -> str:
    """Deterministic short hardware fingerprint (no sensitive PII)."""
    raw = ""
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as k:
                guid, _ = winreg.QueryValueEx(k, "MachineGuid")
                raw = str(guid or "").strip()
        except Exception:
            pass
    if not raw:
        raw = f"{platform.node()}|{platform.machine()}|{platform.processor()}"
    digest = hashlib.sha256(f"TRAYBEAM-CAFE-HW:{raw}".encode("utf-8")).hexdigest().upper()
    return f"HW-{digest[:4]}-{digest[4:8]}-{digest[8:12]}"


def _state_hmac(payload: dict[str, Any], machine_id: str) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    key = hashlib.sha256(f"LP_STATE_V1:{PUBLIC_KEY_B64}:{machine_id}".encode("utf-8")).digest()
    return hmac.new(key, canonical, hashlib.sha256).hexdigest()


def _read_reg_anchor() -> dict[str, Any] | None:
    if os.name != "nt":
        return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_SUBKEY) as k:
            val, _ = winreg.QueryValueEx(k, "TrialState")
            data = json.loads(str(val))
            return data if isinstance(data, dict) else None
    except Exception:
        return None


def _write_reg_anchor(blob: dict[str, Any]) -> None:
    if os.name != "nt":
        return
    try:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_SUBKEY) as k:
            winreg.SetValueEx(k, "TrialState", 0, winreg.REG_SZ, json.dumps(blob, separators=(",", ":")))
    except Exception:
        pass


def verify_license_key(
    key_str: str,
    expected_org_id: str = "",
    expected_machine_id: str = "",
) -> tuple[bool, dict[str, Any] | str]:
    """Verify an Ed25519-signed TBC1.<payload>.<sig> license key offline."""
    clean = "".join((key_str or "").split())
    parts = clean.split(".")
    if len(parts) != 3 or parts[0] != "TBC1":
        return False, "Invalid key format. Expected a key starting with TBC1."
    try:
        payload_bytes = _b64u_decode(parts[1])
        sig_bytes = _b64u_decode(parts[2])
        pub_key = Ed25519PublicKey.from_public_bytes(_b64u_decode(PUBLIC_KEY_B64))
        pub_key.verify(sig_bytes, payload_bytes)
        payload = json.loads(payload_bytes.decode("utf-8"))
        if not isinstance(payload, dict):
            return False, "Corrupt license payload."
    except InvalidSignature:
        return False, "Invalid license signature. This key was not issued by TrayBeam."
    except Exception:
        return False, "Malformed or corrupted license key."

    plan = str(payload.get("plan") or "").upper()
    if plan not in DEFAULT_PLANS:
        return False, f"Unknown plan code '{plan}'."

    key_org = str(payload.get("org_id") or "").strip().upper()
    if key_org and expected_org_id and key_org != expected_org_id.strip().upper():
        return False, f"This key is bound to Organisation ID {key_org}, not {expected_org_id}."

    key_hw = str(payload.get("machine_id") or "").strip().upper()
    if key_hw and expected_machine_id and key_hw != expected_machine_id.strip().upper():
        return False, f"This key is locked to another PC ({key_hw})."

    return True, payload


def _merge_plans(remote_plans: dict[str, Any] | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for code in PLAN_ORDER:
        p = json.loads(json.dumps(DEFAULT_PLANS[code]))
        if isinstance(remote_plans, dict) and isinstance(remote_plans.get(code), dict):
            rp = remote_plans[code]
            if "price_inr" in rp:
                try:
                    p["price_inr"] = max(0, int(rp["price_inr"]))
                except Exception:
                    pass
            for fld in ("name", "badge", "summary", "billing"):
                if isinstance(rp.get(fld), str) and rp[fld].strip():
                    p[fld] = rp[fld].strip()[:180]
            if isinstance(rp.get("features"), list) and rp["features"]:
                p["features"] = [str(x).strip()[:120] for x in rp["features"][:10] if str(x).strip()]
        out.append(p)
    return out


class LicenseManager:
    def __init__(self, base_dir: Path, get_org_id_fn) -> None:
        self.state_path = base_dir / "license.dat"
        self.get_org_id = get_org_id_fn
        self.machine_id = get_machine_id()
        self._lock = threading.RLock()
        self._remote_plans: dict[str, Any] | None = None
        self._state = self._load_and_verify_state()

    def set_remote_plans(self, plans_dict: dict[str, Any] | None) -> None:
        if isinstance(plans_dict, dict):
            with self._lock:
                self._remote_plans = plans_dict
                self._state["cached_plans"] = plans_dict
                self._save_state()

    def get_plans(self) -> list[dict[str, Any]]:
        with self._lock:
            src = self._remote_plans or self._state.get("cached_plans")
            return _merge_plans(src if isinstance(src, dict) else None)

    def _default_state(self, now: float) -> dict[str, Any]:
        return {
            "trial_started_at": now,
            "last_seen_ts": now,
            "clock_tampered": False,
            "license_key": "",
            "cached_plans": {},
        }

    def _verify_wrapped(self, raw: dict[str, Any] | None) -> dict[str, Any] | None:
        if not isinstance(raw, dict):
            return None
        data = raw.get("data")
        sig = raw.get("sig")
        if not isinstance(data, dict) or not isinstance(sig, str):
            return None
        expected = _state_hmac(data, self.machine_id)
        if not hmac.compare_digest(expected, sig):
            return None
        return data

    def _load_and_verify_state(self) -> dict[str, Any]:
        now = time.time()
        file_raw = None
        if self.state_path.is_file():
            try:
                file_raw = json.loads(self.state_path.read_text(encoding="utf-8"))
            except Exception:
                file_raw = None
        file_data = self._verify_wrapped(file_raw)
        reg_data = self._verify_wrapped(_read_reg_anchor())

        # Anti-tamper: if BOTH exist, always trust the EARLIEST trial start and HIGHEST last_seen_ts!
        candidates = [d for d in (file_data, reg_data) if d is not None]
        if not candidates:
            # If a corrupt/modified license.dat existed without valid sig, shorten trial awareness as tampered
            st = self._default_state(now)
            if self.state_path.exists() and file_raw is not None:
                st["trial_started_at"] = 0.0
                st["clock_tampered"] = True
            self._state = st
            self._save_state()
            return st

        earliest_trial = min(float(d.get("trial_started_at", now)) for d in candidates)
        highest_seen = max(float(d.get("last_seen_ts", now)) for d in candidates)
        key_str = next((str(d.get("license_key") or "") for d in candidates if d.get("license_key")), "")
        cached_plans = next((d.get("cached_plans") for d in candidates if isinstance(d.get("cached_plans"), dict) and d.get("cached_plans")), {})
        tampered = any(bool(d.get("clock_tampered")) for d in candidates)
        if now + CLOCK_ROLLBACK_TOLERANCE_SEC < highest_seen:
            tampered = True

        st = {
            "trial_started_at": earliest_trial,
            "last_seen_ts": max(now, highest_seen),
            "clock_tampered": tampered,
            "license_key": key_str,
            "cached_plans": cached_plans,
        }
        self._state = st
        self._save_state()
        return st

    def _save_state(self) -> None:
        data = {
            "trial_started_at": float(self._state.get("trial_started_at", time.time())),
            "last_seen_ts": float(self._state.get("last_seen_ts", time.time())),
            "clock_tampered": bool(self._state.get("clock_tampered", False)),
            "license_key": str(self._state.get("license_key") or ""),
            "cached_plans": self._state.get("cached_plans") if isinstance(self._state.get("cached_plans"), dict) else {},
        }
        wrapped = {"data": data, "sig": _state_hmac(data, self.machine_id)}
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.state_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(wrapped, separators=(",", ":")), encoding="utf-8")
            os.replace(tmp, self.state_path)
        except Exception:
            pass
        _write_reg_anchor(wrapped)

    def _tick_clock(self) -> float:
        now = time.time()
        last = float(self._state.get("last_seen_ts", now))
        if now + CLOCK_ROLLBACK_TOLERANCE_SEC < last:
            self._state["clock_tampered"] = True
            self._save_state()
            return last
        if now - last > 300:  # persist every ~5 min
            self._state["last_seen_ts"] = now
            self._save_state()
        return max(now, last)

    def activate_key(self, key_str: str) -> tuple[bool, str, dict[str, Any]]:
        with self._lock:
            org_id = str(self.get_org_id() or "").strip().upper()
            ok, res = verify_license_key(key_str, expected_org_id=org_id, expected_machine_id=self.machine_id)
            if not ok:
                return False, str(res), self.get_status()
            payload = res
            assert isinstance(payload, dict)
            clean_key = "".join((key_str or "").split())
            now = time.time()
            is_same_key = clean_key == str(self._state.get("license_key") or "").strip()
            check_ts = max(now, float(self._state.get("last_seen_ts", 0))) if is_same_key else now
            exp = float(payload.get("expires_at") or 0)
            if exp and exp < check_ts:
                return False, "This license key has already expired. Request a renewal key.", self.get_status()
            self._state["license_key"] = clean_key
            self._state["clock_tampered"] = False
            self._state["last_seen_ts"] = now if not is_same_key else check_ts
            self._save_state()
            return True, f"Activated {payload.get('plan')} license!", self.get_status()

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            now_eff = self._tick_clock()
            org_id = str(self.get_org_id() or "").strip().upper()
            plans = self.get_plans()
            base_out: dict[str, Any] = {
                "org_id": org_id,
                "machine_id": self.machine_id,
                "plans": plans,
                "clock_tampered": bool(self._state.get("clock_tampered")),
                "support_email": "mdsahilsiddique12@gmail.com",
                "support_phone": "+91 8581868466",
            }

            key_str = str(self._state.get("license_key") or "").strip()
            if key_str:
                ok, res = verify_license_key(key_str, expected_org_id=org_id, expected_machine_id=self.machine_id)
                if ok and isinstance(res, dict):
                    plan_code = str(res.get("plan")).upper()
                    pdef = DEFAULT_PLANS.get(plan_code, DEFAULT_PLANS["SOLO_1PC"])
                    exp = float(res.get("expires_at") or 0)
                    days_left = max(0, int((exp - now_eff + 86399) // 86400)) if exp else 365
                    expired = bool(exp and now_eff > exp) or bool(self._state.get("clock_tampered"))
                    return {
                        **base_out,
                        "mode": "expired" if expired else "licensed",
                        "active": not expired,
                        "soft_locked": expired,
                        "plan": plan_code,
                        "plan_name": pdef["name"],
                        "max_pcs": int(res.get("max_pcs") or pdef["max_pcs"]),
                        "max_staff": int(pdef["max_staff"]),
                        "allow_staff": bool(pdef["allow_staff"]),
                        "allow_remote": bool(pdef["allow_remote"]),
                        "days_left": 0 if expired else days_left,
                        "expires_at": exp,
                        "issued_at": float(res.get("issued_at") or 0),
                        "key_id": str(res.get("key_id") or ""),
                        "licensed_to": str(res.get("shop_name") or ""),
                        "message": (
                            "System clock rollback detected. Connect correct time or reactivate your key."
                            if self._state.get("clock_tampered")
                            else (
                                f"Your {pdef['name']} 1-year license has expired. Export reports anytime or renew to resume printing."
                                if expired
                                else f"Active {pdef['name']} · {days_left} day(s) remaining."
                            )
                        ),
                    }

            # Trial mode (14 full days with all features enabled!)
            t_start = float(self._state.get("trial_started_at") or now_eff)
            t_exp = t_start + TRIAL_DAYS * 86400.0
            tampered = bool(self._state.get("clock_tampered"))
            expired = tampered or (now_eff > t_exp)
            days_left = 0 if expired else max(0, int((t_exp - now_eff + 86399) // 86400))
            return {
                **base_out,
                "mode": "trial_expired" if expired else "trial",
                "active": not expired,
                "soft_locked": expired,
                "plan": "TRIAL",
                "plan_name": "14-Day Free Trial (All Features)",
                "max_pcs": 5,
                "max_staff": 4,
                "allow_staff": True,
                "allow_remote": True,
                "days_left": days_left,
                "trial_started_at": t_start,
                "expires_at": t_exp,
                "issued_at": t_start,
                "key_id": "",
                "licensed_to": "",
                "message": (
                    "Trial clock tampering detected. Activate a 1-year license key to continue."
                    if tampered
                    else (
                        "Your 14-day free trial has ended. Existing reports & backups remain open — activate a 1-year license key to resume printing."
                        if expired
                        else f"Free trial active · {days_left} day(s) left (all features unlocked)."
                    )
                ),
            }
