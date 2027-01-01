"""
TrayBeam Cyber Cafe Edition — Persistent SQLite Database Layer
Stores orders, print jobs, pricing config, printer roles, revenue stats, and audit logs.
Zero external database server required.
"""

from __future__ import annotations

import datetime
import json
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any


DEFAULT_SETTINGS: dict[str, Any] = {
    "org_id": "",
    "shop_name": "TrayBeam Print & Cyber Cafe",
    "wifi_name": "",
    "currency": "₹",
    "rate_bw_a4": 2.0,
    "rate_color_a4": 10.0,
    "rate_bw_a3": 5.0,
    "rate_color_a3": 20.0,
    "rate_bw_letter": 2.0,
    "rate_color_letter": 10.0,
    "rate_bw_legal": 3.0,
    "rate_color_legal": 12.0,
    "duplex_discount_pct": 10.0,
    "retention_hours": 1.0,
    "auto_delete_after_print": True,
    "smart_routing_enabled": True,
    "use_default_printers": True,
    "default_printer_bw": "",
    "default_printer_color": "",
    "default_printer_other": "",
    "default_printer_prompt_dismissed": False,
    "max_upload_mb": 50,
    "kiosk_enabled": True,
    "default_mode": "5g_drop",
    "uploads_dir": "",
    "exchange_dir": "",
    "dropzone_dir": "",
    "watch_folder": "",
    "watch_enabled": False,
    "watch_auto_print": False,
    "watch_color_mode": "bw",
    "receipt_footer": "Thank you for printing with us!",
    "print_scale_mode": "fit",
    "store_slug": "",
    "permanent_base_url": "",
    "cf_tunnel_token": "",
    "pay_before_print": False,
    "upi_id": "",
    "upi_payee_name": "",
    "upi_is_merchant": False,
    "upi_mcc": "",
    "upi_merchant_qr_uri": "",
    "update_feed_url": "",
    "dismissed_update_notice": "",
    "applied_web_notice": "",
    "last_update_check": 0.0,
}


def calculate_price(
    settings: dict[str, Any],
    billable_pages: int,
    copies: int,
    color_mode: str,
    paper_size: str,
    duplex: bool,
    nup: int,
) -> float:
    """Transparent server-side print price calculator."""
    pages = max(1, int(billable_pages))
    copies = max(1, min(100, int(copies)))
    nup = nup if nup in {1, 2, 4} else 1
    sheets_per_copy = (pages + nup - 1) // nup

    size = paper_size.lower() if paper_size.lower() in {"a4", "a3", "letter", "legal"} else "a4"
    color = "color" if color_mode == "color" else "bw"
    rate_key = f"rate_{color}_{size}"
    unit_rate = float(settings.get(rate_key, settings.get(f"rate_{color}_a4", 2.0)))

    total = sheets_per_copy * copies * unit_rate
    if duplex and sheets_per_copy >= 2:
        discount = max(0.0, min(50.0, float(settings.get("duplex_discount_pct", 0.0))))
        total = total * (1.0 - discount / 100.0)
    return round(total, 2)


class CafeDatabase:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._conn() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS printers (
                    name TEXT PRIMARY KEY,
                    role TEXT NOT NULL DEFAULT 'both',
                    enabled INTEGER NOT NULL DEFAULT 1,
                    paper_sizes TEXT NOT NULL DEFAULT 'A4,Letter,Legal',
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    ticket_no INTEGER NOT NULL,
                    customer_name TEXT NOT NULL,
                    customer_token TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    stored_path TEXT NOT NULL,
                    ext TEXT NOT NULL,
                    file_size INTEGER NOT NULL DEFAULT 0,
                    total_pages INTEGER NOT NULL DEFAULT 1,
                    billable_pages INTEGER NOT NULL DEFAULT 1,
                    page_range TEXT NOT NULL DEFAULT 'all',
                    copies INTEGER NOT NULL DEFAULT 1,
                    color_mode TEXT NOT NULL DEFAULT 'bw',
                    paper_size TEXT NOT NULL DEFAULT 'A4',
                    duplex INTEGER NOT NULL DEFAULT 0,
                    nup INTEGER NOT NULL DEFAULT 1,
                    orientation TEXT NOT NULL DEFAULT 'auto',
                    note TEXT NOT NULL DEFAULT '',
                    printer_name TEXT NOT NULL DEFAULT '',
                    price REAL NOT NULL DEFAULT 0.0,
                    currency TEXT NOT NULL DEFAULT '₹',
                    paid INTEGER NOT NULL DEFAULT 0,
                    payment_choice TEXT NOT NULL DEFAULT '',
                    payment_method TEXT NOT NULL DEFAULT '',
                    payment_claimed INTEGER NOT NULL DEFAULT 0,
                    payment_claimed_at REAL,
                    status TEXT NOT NULL DEFAULT 'awaiting_approval',
                    status_message TEXT NOT NULL DEFAULT '',
                    wiped INTEGER NOT NULL DEFAULT 0,
                    source TEXT NOT NULL DEFAULT 'kiosk',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    completed_at REAL
                );

                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    actor_role TEXT NOT NULL,
                    action TEXT NOT NULL,
                    details TEXT NOT NULL,
                    ip TEXT NOT NULL DEFAULT '',
                    ts REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS staff_accounts (
                    staff_id TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL,
                    pin_salt TEXT NOT NULL,
                    pin_hash TEXT NOT NULL,
                    allow_remote INTEGER NOT NULL DEFAULT 0,
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS customer_sessions (
                    customer_token TEXT PRIMARY KEY,
                    customer_name TEXT NOT NULL DEFAULT 'Walk-in Guest',
                    last_seen REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS exchange_files (
                    id TEXT PRIMARY KEY,
                    customer_token TEXT NOT NULL,
                    customer_name TEXT NOT NULL DEFAULT 'Walk-in Guest',
                    direction TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    stored_path TEXT NOT NULL,
                    ext TEXT NOT NULL,
                    file_size INTEGER NOT NULL DEFAULT 0,
                    note TEXT NOT NULL DEFAULT '',
                    wiped INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS quick_collects (
                    id TEXT PRIMARY KEY,
                    receipt_no INTEGER NOT NULL,
                    customer_token TEXT NOT NULL DEFAULT '',
                    customer_name TEXT NOT NULL DEFAULT 'Walk-In Customer',
                    service_tag TEXT NOT NULL DEFAULT 'Custom',
                    amount REAL NOT NULL DEFAULT 0.0,
                    currency TEXT NOT NULL DEFAULT '₹',
                    note TEXT NOT NULL DEFAULT '',
                    paid INTEGER NOT NULL DEFAULT 0,
                    payment_choice TEXT NOT NULL DEFAULT '',
                    payment_method TEXT NOT NULL DEFAULT '',
                    payment_claimed INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
                CREATE INDEX IF NOT EXISTS idx_jobs_created ON jobs(created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_jobs_ticket ON jobs(ticket_no);
                CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_logs(ts DESC);
                CREATE INDEX IF NOT EXISTS idx_exchange_cust ON exchange_files(customer_token, created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_exchange_created ON exchange_files(created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_qc_created ON quick_collects(created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_qc_cust ON quick_collects(customer_token, created_at DESC);
                """
            )
            # Safe schema migration for existing installations
            job_cols = {r["name"] for r in conn.execute("PRAGMA table_info(jobs)").fetchall()}
            if "payment_method" not in job_cols:
                conn.execute("ALTER TABLE jobs ADD COLUMN payment_method TEXT NOT NULL DEFAULT ''")
            if "payment_choice" not in job_cols:
                conn.execute("ALTER TABLE jobs ADD COLUMN payment_choice TEXT NOT NULL DEFAULT ''")
            if "payment_claimed" not in job_cols:
                conn.execute("ALTER TABLE jobs ADD COLUMN payment_claimed INTEGER NOT NULL DEFAULT 0")
            if "payment_claimed_at" not in job_cols:
                conn.execute("ALTER TABLE jobs ADD COLUMN payment_claimed_at REAL")
            # Seed default settings
            for k, v in DEFAULT_SETTINGS.items():
                conn.execute(
                    "INSERT OR IGNORE INTO settings(key, value) VALUES(?, ?)",
                    (k, json.dumps(v)),
                )
            # Generate a permanent unique Organisation ID once (for future Staff EXE binding!)
            row = conn.execute("SELECT value FROM settings WHERE key = 'org_id'").fetchone()
            existing_org = ""
            if row:
                try:
                    existing_org = str(json.loads(row["value"]) or "").strip()
                except Exception:
                    existing_org = str(row["value"] or "").strip()
            if not existing_org:
                tok = secrets.token_hex(4).upper()
                new_org = f"LP-{tok[:4]}-{tok[4:]}"
                conn.execute(
                    "INSERT INTO settings(key, value) VALUES('org_id', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (json.dumps(new_org),),
                )
            conn.commit()

    def get_org_id(self) -> str:
        return str(self.get_settings().get("org_id") or "")

    # ---------- Settings ----------
    def get_settings(self) -> dict[str, Any]:
        with self._lock, self._conn() as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
            out = dict(DEFAULT_SETTINGS)
            for row in rows:
                try:
                    out[row["key"]] = json.loads(row["value"])
                except Exception:
                    out[row["key"]] = row["value"]
            return out

    def update_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        allowed = set(DEFAULT_SETTINGS.keys()) - {"org_id"}  # Organisation ID is immutable!
        with self._lock, self._conn() as conn:
            for k, v in updates.items():
                if k not in allowed:
                    continue
                if k.startswith("rate_") or k in {"duplex_discount_pct", "retention_hours"}:
                    v = max(0.0, float(v))
                elif k == "max_upload_mb":
                    v = max(5, min(250, int(v)))
                elif k in {"auto_delete_after_print", "smart_routing_enabled", "kiosk_enabled", "use_default_printers", "default_printer_prompt_dismissed", "watch_enabled", "watch_auto_print", "pay_before_print", "upi_is_merchant"}:
                    v = bool(v)
                elif k == "store_slug":
                    import re as _re
                    v = _re.sub(r"[^a-z0-9-]+", "-", str(v or "").strip().lower()).strip("-")[:40]
                elif k == "permanent_base_url":
                    s_url = str(v or "").strip().rstrip("/")
                    v = s_url if (not s_url or s_url.startswith("https://")) else ""
                elif k == "cf_tunnel_token":
                    raw_tok = str(v or "").strip()
                    if "--token" in raw_tok:
                        raw_tok = raw_tok.split("--token", 1)[1].strip()
                    elif "service install" in raw_tok:
                        raw_tok = raw_tok.split("service install", 1)[1].strip()
                    raw_tok = raw_tok.split()[0].strip("\"'") if raw_tok else ""
                    v = raw_tok[:1024]
                elif k in {"uploads_dir", "exchange_dir", "dropzone_dir", "watch_folder"}:
                    v = str(v).strip()[:260]
                elif k == "upi_mcc":
                    digits = re.sub(r"\D+", "", str(v or ""))
                    v = digits if len(digits) == 4 else ""
                elif k == "upi_merchant_qr_uri":
                    raw_qr = str(v or "").strip()
                    v = raw_qr[:1000] if raw_qr.lower().startswith("upi://pay") else ""
                elif k == "update_feed_url":
                    v = str(v).strip()[:300]
                elif k in {"dismissed_update_notice", "applied_web_notice"}:
                    v = str(v).strip()[:80]
                elif k == "last_update_check":
                    v = max(0.0, float(v))
                elif k == "watch_color_mode":
                    v = "color" if str(v).strip() == "color" else "bw"
                elif k == "default_mode":
                    v = "wifi" if str(v).strip() == "wifi" else "5g_drop"
                elif k == "print_scale_mode":
                    v = "actual" if str(v).strip().lower() == "actual" else "fit"
                else:
                    v = str(v).strip()[:120]
                conn.execute(
                    "INSERT INTO settings(key, value) VALUES(?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (k, json.dumps(v)),
                )
            conn.commit()
        return self.get_settings()

    # ---------- Printer Roles ----------
    def get_printer_configs(self) -> dict[str, dict[str, Any]]:
        with self._lock, self._conn() as conn:
            rows = conn.execute("SELECT * FROM printers").fetchall()
            return {
                r["name"]: {
                    "name": r["name"],
                    "role": r["role"],  # both | color | bw
                    "enabled": bool(r["enabled"]),
                    "paper_sizes": [s.strip() for s in r["paper_sizes"].split(",") if s.strip()],
                }
                for r in rows
            }

    def upsert_printer_config(self, name: str, role: str, enabled: bool, paper_sizes: list[str]) -> None:
        role = role if role in {"both", "color", "bw"} else "both"
        sizes_str = ",".join(s.strip().upper() for s in paper_sizes if s.strip()) or "A4,Letter,Legal"
        with self._lock, self._conn() as conn:
            conn.execute(
                """
                INSERT INTO printers(name, role, enabled, paper_sizes, updated_at)
                VALUES(?, ?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    role=excluded.role,
                    enabled=excluded.enabled,
                    paper_sizes=excluded.paper_sizes,
                    updated_at=excluded.updated_at
                """,
                (name, role, 1 if enabled else 0, sizes_str, time.time()),
            )
            conn.commit()

    # ---------- Jobs / Orders ----------
    def next_ticket_no(self) -> int:
        # Daily-resetting ticket numbers starting at 101 so counter shouts are super clean!
        day_start = datetime.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        with self._lock, self._conn() as conn:
            row = conn.execute(
                "SELECT MAX(ticket_no) AS mx FROM jobs WHERE created_at >= ?",
                (day_start,),
            ).fetchone()
            mx = row["mx"] if row and row["mx"] else 100
            return int(mx) + 1

    def create_job(self, job: dict[str, Any]) -> dict[str, Any]:
        now = time.time()
        with self._lock, self._conn() as conn:
            conn.execute(
                """
                INSERT INTO jobs(
                    id, ticket_no, customer_name, customer_token, filename, stored_path, ext,
                    file_size, total_pages, billable_pages, page_range, copies, color_mode,
                    paper_size, duplex, nup, orientation, note, printer_name, price, currency,
                    paid, payment_choice, status, status_message, wiped, source, created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    job["id"],
                    int(job["ticket_no"]),
                    job["customer_name"],
                    job["customer_token"],
                    job["filename"],
                    job["stored_path"],
                    job["ext"],
                    int(job["file_size"]),
                    int(job["total_pages"]),
                    int(job["billable_pages"]),
                    job["page_range"],
                    int(job["copies"]),
                    job["color_mode"],
                    job["paper_size"],
                    1 if job["duplex"] else 0,
                    int(job["nup"]),
                    job["orientation"],
                    job.get("note", ""),
                    job.get("printer_name", ""),
                    float(job["price"]),
                    job["currency"],
                    1 if job.get("paid") else 0,
                    str(job.get("payment_choice") or "").lower() if str(job.get("payment_choice") or "").lower() in ("cash", "upi") else "",
                    job.get("status", "awaiting_approval"),
                    job.get("status_message", "Waiting for counter approval."),
                    0,
                    job.get("source", "kiosk"),
                    now,
                    now,
                ),
            )
            conn.commit()
        return self.get_job(job["id"]) or {}

    def _row_to_job(self, r: sqlite3.Row) -> dict[str, Any]:
        d = dict(r)
        d["duplex"] = bool(d["duplex"])
        d["paid"] = bool(d["paid"])
        d["payment_claimed"] = bool(d.get("payment_claimed", 0))
        d["wiped"] = bool(d["wiped"])
        return d

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock, self._conn() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            return self._row_to_job(row) if row else None

    def public_job(self, job: dict[str, Any]) -> dict[str, Any]:
        """Strip server filesystem path before sending to any client."""
        return {k: v for k, v in job.items() if k != "stored_path"}

    def list_jobs(self, status: str | None = None, limit: int = 120) -> list[dict[str, Any]]:
        with self._lock, self._conn() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM jobs WHERE status = ? ORDER BY created_at DESC LIMIT ?",
                    (status, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [self._row_to_job(r) for r in rows]

    def list_customer_jobs(self, customer_token: str) -> list[dict[str, Any]]:
        with self._lock, self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM jobs WHERE customer_token = ? ORDER BY created_at DESC LIMIT 30",
                (customer_token,),
            ).fetchall()
            return [self._row_to_job(r) for r in rows]

    def update_job(self, job_id: str, **fields: Any) -> dict[str, Any] | None:
        if not fields:
            return self.get_job(job_id)
        allowed = {
            "status",
            "status_message",
            "printer_name",
            "paid",
            "payment_choice",
            "payment_method",
            "payment_claimed",
            "payment_claimed_at",
            "wiped",
            "completed_at",
            "copies",
            "color_mode",
            "paper_size",
            "duplex",
            "nup",
            "price",
            "page_range",
            "billable_pages",
        }
        cols: list[str] = []
        vals: list[Any] = []
        for k, v in fields.items():
            if k not in allowed:
                continue
            if k in {"paid", "wiped", "duplex", "payment_claimed"}:
                v = 1 if v else 0
            cols.append(f"{k} = ?")
            vals.append(v)
        if not cols:
            return self.get_job(job_id)
        cols.append("updated_at = ?")
        vals.append(time.time())
        vals.append(job_id)
        with self._lock, self._conn() as conn:
            conn.execute(f"UPDATE jobs SET {', '.join(cols)} WHERE id = ?", vals)
            conn.commit()
        return self.get_job(job_id)

    def list_unwiped_expired(self, retention_hours: float) -> list[dict[str, Any]]:
        cutoff = time.time() - max(0.0, retention_hours) * 3600.0
        with self._lock, self._conn() as conn:
            rows = conn.execute(
                """
                SELECT * FROM jobs
                WHERE wiped = 0
                  AND status IN ('completed', 'rejected', 'cancelled', 'failed')
                  AND updated_at <= ?
                """,
                (cutoff,),
            ).fetchall()
            return [self._row_to_job(r) for r in rows]

    # ---------- Revenue & Reports ----------
    def get_revenue_stats(self) -> dict[str, Any]:
        now = datetime.datetime.now()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        week_start = today_start - 6 * 86400
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()

        def _agg(since_ts: float) -> dict[str, Any]:
            with self._lock, self._conn() as conn:
                row = conn.execute(
                    """
                    SELECT
                        COUNT(*) AS jobs,
                        COALESCE(SUM(CASE WHEN status='completed' THEN 1 ELSE 0 END), 0) AS completed_jobs,
                        COALESCE(SUM(CASE WHEN status='awaiting_approval' THEN 1 ELSE 0 END), 0) AS pending_jobs,
                        COALESCE(SUM(CASE WHEN status='completed' AND color_mode='bw' THEN ((billable_pages + nup - 1) / nup) * copies ELSE 0 END), 0) AS bw_sheets,
                        COALESCE(SUM(CASE WHEN status='completed' AND color_mode='color' THEN ((billable_pages + nup - 1) / nup) * copies ELSE 0 END), 0) AS color_sheets,
                        COALESCE(SUM(CASE WHEN status='completed' THEN price ELSE 0 END), 0.0) AS total_revenue,
                        COALESCE(SUM(CASE WHEN paid=1 THEN price ELSE 0 END), 0.0) AS paid_revenue,
                        COALESCE(SUM(CASE WHEN paid=1 AND payment_method='cash' THEN price ELSE 0 END), 0.0) AS paid_cash,
                        COALESCE(SUM(CASE WHEN paid=1 AND payment_method='upi' THEN price ELSE 0 END), 0.0) AS paid_upi,
                        COALESCE(SUM(CASE WHEN status='completed' AND paid=0 THEN price ELSE 0 END), 0.0) AS unpaid_revenue
                    FROM jobs
                    WHERE created_at >= ?
                    """,
                    (since_ts,),
                ).fetchone()
                qrow = conn.execute(
                    """
                    SELECT
                        COUNT(*) AS qc_count,
                        COALESCE(SUM(CASE WHEN paid=1 THEN amount ELSE 0 END), 0.0) AS qc_paid,
                        COALESCE(SUM(CASE WHEN paid=1 AND payment_method='cash' THEN amount ELSE 0 END), 0.0) AS qc_cash,
                        COALESCE(SUM(CASE WHEN paid=1 AND payment_method='upi' THEN amount ELSE 0 END), 0.0) AS qc_upi,
                        COALESCE(SUM(CASE WHEN status='pending' AND paid=0 THEN amount ELSE 0 END), 0.0) AS qc_unpaid
                    FROM quick_collects
                    WHERE status != 'cancelled' AND created_at >= ?
                    """,
                    (since_ts,),
                ).fetchone()
                p_paid = float(row["paid_revenue"])
                p_cash = float(row["paid_cash"])
                p_upi = float(row["paid_upi"])
                p_unpaid = float(row["unpaid_revenue"])
                qc_paid = float(qrow["qc_paid"])
                qc_cash = float(qrow["qc_cash"])
                qc_upi = float(qrow["qc_upi"])
                qc_unpaid = float(qrow["qc_unpaid"])
                return {
                    "jobs": int(row["jobs"]),
                    "completed_jobs": int(row["completed_jobs"]),
                    "pending_jobs": int(row["pending_jobs"]),
                    "bw_sheets": int(row["bw_sheets"]),
                    "color_sheets": int(row["color_sheets"]),
                    "total_revenue": round(float(row["total_revenue"]), 2),
                    "paid_revenue": round(p_paid, 2),
                    "paid_cash": round(p_cash, 2),
                    "paid_upi": round(p_upi, 2),
                    "unpaid_revenue": round(p_unpaid, 2),
                    "qc_count": int(qrow["qc_count"]),
                    "qc_paid_revenue": round(qc_paid, 2),
                    "qc_paid_cash": round(qc_cash, 2),
                    "qc_paid_upi": round(qc_upi, 2),
                    "qc_unpaid_revenue": round(qc_unpaid, 2),
                    "grand_paid_revenue": round(p_paid + qc_paid, 2),
                    "grand_paid_cash": round(p_cash + qc_cash, 2),
                    "grand_paid_upi": round(p_upi + qc_upi, 2),
                    "grand_unpaid_revenue": round(p_unpaid + qc_unpaid, 2),
                }

        # Last 7 days daily breakdown for revenue chart
        daily: list[dict[str, Any]] = []
        with self._lock, self._conn() as conn:
            for offset in range(6, -1, -1):
                day_dt = now - datetime.timedelta(days=offset)
                d_start = day_dt.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
                d_end = d_start + 86400
                r = conn.execute(
                    """
                    SELECT
                        COUNT(*) AS jobs,
                        COALESCE(SUM(CASE WHEN status='completed' THEN price ELSE 0 END), 0.0) AS revenue
                    FROM jobs WHERE created_at >= ? AND created_at < ?
                    """,
                    (d_start, d_end),
                ).fetchone()
                daily.append(
                    {
                        "date": day_dt.strftime("%a"),
                        "full_date": day_dt.strftime("%Y-%m-%d"),
                        "jobs": int(r["jobs"]),
                        "revenue": round(float(r["revenue"]), 2),
                    }
                )

            printer_rows = conn.execute(
                """
                SELECT printer_name, COUNT(*) AS jobs, COALESCE(SUM(price), 0.0) AS revenue
                FROM jobs
                WHERE status='completed' AND printer_name != '' AND created_at >= ?
                GROUP BY printer_name
                ORDER BY jobs DESC
                """,
                (month_start,),
            ).fetchall()

            qc_tag_rows = conn.execute(
                """
                SELECT service_tag, COUNT(*) AS cnt, COALESCE(SUM(amount), 0.0) AS revenue
                FROM quick_collects
                WHERE paid=1 AND status != 'cancelled' AND created_at >= ?
                GROUP BY service_tag
                ORDER BY revenue DESC
                """,
                (month_start,),
            ).fetchall()

        return {
            "today": _agg(today_start),
            "week": _agg(week_start),
            "month": _agg(month_start),
            "daily_7d": daily,
            "by_printer_month": [
                {"printer": r["printer_name"], "jobs": int(r["jobs"]), "revenue": round(float(r["revenue"]), 2)}
                for r in printer_rows
            ],
            "by_service_month": [
                {"tag": r["service_tag"], "count": int(r["cnt"]), "revenue": round(float(r["revenue"]), 2)}
                for r in qc_tag_rows
            ],
        }

    # ---------- Quick Collect Counter Billing ----------
    def next_qc_no(self) -> int:
        day_start = datetime.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        with self._lock, self._conn() as conn:
            row = conn.execute(
                "SELECT MAX(receipt_no) AS mx FROM quick_collects WHERE created_at >= ?",
                (day_start,),
            ).fetchone()
            mx = row["mx"] if row and row["mx"] else 500
            return int(mx) + 1

    def _row_to_qc(self, r: sqlite3.Row) -> dict[str, Any]:
        d = dict(r)
        d["paid"] = bool(d["paid"])
        d["payment_claimed"] = bool(d.get("payment_claimed", 0))
        return d

    def create_quick_collect(self, item: dict[str, Any]) -> dict[str, Any]:
        now = time.time()
        with self._lock, self._conn() as conn:
            conn.execute(
                """
                INSERT INTO quick_collects(
                    id, receipt_no, customer_token, customer_name, service_tag,
                    amount, currency, note, paid, payment_method, payment_claimed,
                    status, created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    item["id"],
                    int(item["receipt_no"]),
                    str(item.get("customer_token") or ""),
                    str(item.get("customer_name") or "Walk-In Customer")[:48],
                    str(item.get("service_tag") or "Custom")[:32],
                    round(max(0.0, float(item.get("amount") or 0.0)), 2),
                    str(item.get("currency") or "₹")[:4],
                    str(item.get("note") or "")[:160],
                    0,
                    "",
                    0,
                    "pending",
                    now,
                    now,
                ),
            )
            conn.commit()
        return self.get_quick_collect(item["id"]) or {}

    def get_quick_collect(self, qc_id: str) -> dict[str, Any] | None:
        with self._lock, self._conn() as conn:
            r = conn.execute("SELECT * FROM quick_collects WHERE id = ?", (qc_id,)).fetchone()
            return self._row_to_qc(r) if r else None

    def list_quick_collects(self, limit: int = 40) -> list[dict[str, Any]]:
        with self._lock, self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM quick_collects WHERE status != 'cancelled' ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [self._row_to_qc(r) for r in rows]

    def list_customer_quick_collects(self, customer_token: str) -> list[dict[str, Any]]:
        if not customer_token:
            return []
        with self._lock, self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM quick_collects WHERE customer_token = ? AND status = 'pending' ORDER BY created_at DESC LIMIT 10",
                (customer_token,),
            ).fetchall()
            return [self._row_to_qc(r) for r in rows]

    def update_quick_collect(self, qc_id: str, **fields: Any) -> dict[str, Any] | None:
        allowed = {"paid", "payment_method", "payment_claimed", "status", "amount", "note", "service_tag"}
        cols, vals = [], []
        for k, v in fields.items():
            if k not in allowed:
                continue
            if k in {"paid", "payment_claimed"}:
                v = 1 if v else 0
            cols.append(f"{k} = ?")
            vals.append(v)
        if not cols:
            return self.get_quick_collect(qc_id)
        cols.append("updated_at = ?")
        vals.append(time.time())
        vals.append(qc_id)
        with self._lock, self._conn() as conn:
            conn.execute(f"UPDATE quick_collects SET {', '.join(cols)} WHERE id = ?", vals)
            conn.commit()
        return self.get_quick_collect(qc_id)

    def export_jobs_range(self, days: int = 30) -> list[dict[str, Any]]:
        since = time.time() - max(1, days) * 86400
        with self._lock, self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM jobs WHERE created_at >= ? ORDER BY created_at DESC",
                (since,),
            ).fetchall()
            return [self._row_to_job(r) for r in rows]

    # ---------- Audit Logs ----------
    def log_audit(self, actor_role: str, action: str, details: str, ip: str = "") -> None:
        with self._lock, self._conn() as conn:
            conn.execute(
                "INSERT INTO audit_logs(actor_role, action, details, ip, ts) VALUES(?, ?, ?, ?, ?)",
                (actor_role, action, details[:300], ip[:64], time.time()),
            )
            conn.commit()

    def list_audit_logs(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock, self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_logs ORDER BY ts DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    # ---------- Multi-Staff Accounts (Owner Managed) ----------
    def create_or_update_staff(
        self,
        staff_id: str,
        display_name: str,
        pin_salt: str,
        pin_hash: str,
        allow_remote: bool = False,
        active: bool = True,
    ) -> dict[str, Any]:
        sid = staff_id.strip().upper()[:24]
        name = display_name.strip()[:48] or sid
        with self._lock, self._conn() as conn:
            conn.execute(
                """
                INSERT INTO staff_accounts(staff_id, display_name, pin_salt, pin_hash, allow_remote, active, created_at)
                VALUES(?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(staff_id) DO UPDATE SET
                    display_name=excluded.display_name,
                    pin_salt=excluded.pin_salt,
                    pin_hash=excluded.pin_hash,
                    allow_remote=excluded.allow_remote,
                    active=excluded.active
                """,
                (sid, name, pin_salt, pin_hash, 1 if allow_remote else 0, 1 if active else 0, time.time()),
            )
            conn.commit()
        return self.get_staff(sid) or {}

    def update_staff_flags(self, staff_id: str, allow_remote: bool | None = None, active: bool | None = None, display_name: str | None = None) -> dict[str, Any] | None:
        sid = staff_id.strip().upper()
        cols, vals = [], []
        if allow_remote is not None:
            cols.append("allow_remote = ?")
            vals.append(1 if allow_remote else 0)
        if active is not None:
            cols.append("active = ?")
            vals.append(1 if active else 0)
        if display_name is not None and display_name.strip():
            cols.append("display_name = ?")
            vals.append(display_name.strip()[:48])
        if not cols:
            return self.get_staff(sid)
        vals.append(sid)
        with self._lock, self._conn() as conn:
            conn.execute(f"UPDATE staff_accounts SET {', '.join(cols)} WHERE staff_id = ?", vals)
            conn.commit()
        return self.get_staff(sid)

    def get_staff(self, staff_id: str) -> dict[str, Any] | None:
        sid = staff_id.strip().upper()
        with self._lock, self._conn() as conn:
            r = conn.execute("SELECT * FROM staff_accounts WHERE staff_id = ?", (sid,)).fetchone()
            if not r:
                return None
            d = dict(r)
            d["allow_remote"] = bool(d["allow_remote"])
            d["active"] = bool(d["active"])
            return d

    def list_staff(self) -> list[dict[str, Any]]:
        with self._lock, self._conn() as conn:
            rows = conn.execute("SELECT staff_id, display_name, allow_remote, active, created_at FROM staff_accounts ORDER BY created_at ASC").fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["allow_remote"] = bool(d["allow_remote"])
                d["active"] = bool(d["active"])
                out.append(d)
            return out

    def delete_staff(self, staff_id: str) -> bool:
        sid = staff_id.strip().upper()
        with self._lock, self._conn() as conn:
            cur = conn.execute("DELETE FROM staff_accounts WHERE staff_id = ?", (sid,))
            conn.commit()
            return cur.rowcount > 0

    def export_staff_raw(self) -> list[dict[str, Any]]:
        """Export staff accounts including PBKDF2 PIN hashes/salts for encrypted backup only."""
        with self._lock, self._conn() as conn:
            rows = conn.execute("SELECT * FROM staff_accounts ORDER BY created_at ASC").fetchall()
            return [dict(r) for r in rows]

    def export_printers_raw(self) -> list[dict[str, Any]]:
        with self._lock, self._conn() as conn:
            rows = conn.execute("SELECT * FROM printers").fetchall()
            return [dict(r) for r in rows]

    # ---------- Customer Sessions & Two-Way Exchange Dropzone ----------
    def upsert_customer_session(self, customer_token: str, customer_name: str = "") -> None:
        if not customer_token or len(customer_token) < 8:
            return
        name = (customer_name or "").strip()[:48]
        if name.lower() == "walk-in guest":
            name = ""
        now = time.time()
        with self._lock, self._conn() as conn:
            if name:
                conn.execute(
                    """
                    INSERT INTO customer_sessions(customer_token, customer_name, last_seen)
                    VALUES(?, ?, ?)
                    ON CONFLICT(customer_token) DO UPDATE SET
                        customer_name=excluded.customer_name,
                        last_seen=excluded.last_seen
                    """,
                    (customer_token, name, now),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO customer_sessions(customer_token, customer_name, last_seen)
                    VALUES(?, '', ?)
                    ON CONFLICT(customer_token) DO UPDATE SET
                        last_seen=excluded.last_seen
                    """,
                    (customer_token, now),
                )
            conn.commit()

    def get_customer_session(self, customer_token: str) -> dict[str, Any] | None:
        with self._lock, self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM customer_sessions WHERE customer_token = ?",
                (customer_token,),
            ).fetchone()
            return dict(row) if row else None

    def list_recent_customers(self, limit: int = 40) -> list[dict[str, Any]]:
        cutoff = time.time() - 86400.0  # Last 24h active customers
        with self._lock, self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM customer_sessions WHERE last_seen >= ? ORDER BY last_seen DESC LIMIT ?",
                (cutoff, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    def create_exchange_file(self, item: dict[str, Any]) -> dict[str, Any]:
        now = time.time()
        with self._lock, self._conn() as conn:
            conn.execute(
                """
                INSERT INTO exchange_files(
                    id, customer_token, customer_name, direction, filename,
                    stored_path, ext, file_size, note, wiped, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    item["id"],
                    item["customer_token"],
                    (item.get("customer_name") or "Walk-in Guest")[:48],
                    item["direction"],
                    item["filename"],
                    item["stored_path"],
                    item["ext"],
                    int(item["file_size"]),
                    (item.get("note") or "")[:200],
                    now,
                ),
            )
            conn.commit()
        return self.get_exchange_file(item["id"]) or {}

    def _row_to_exchange(self, r: sqlite3.Row) -> dict[str, Any]:
        d = dict(r)
        d["wiped"] = bool(d["wiped"])
        return d

    def get_exchange_file(self, file_id: str) -> dict[str, Any] | None:
        with self._lock, self._conn() as conn:
            row = conn.execute("SELECT * FROM exchange_files WHERE id = ?", (file_id,)).fetchone()
            return self._row_to_exchange(row) if row else None

    def public_exchange_file(self, item: dict[str, Any], include_token: bool = False) -> dict[str, Any]:
        strip = {"stored_path"}
        if not include_token:
            strip.add("customer_token")
        return {k: v for k, v in item.items() if k not in strip}

    def list_exchange_for_customer(self, customer_token: str, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock, self._conn() as conn:
            rows = conn.execute(
                """
                SELECT * FROM exchange_files
                WHERE customer_token = ? AND wiped = 0
                ORDER BY created_at DESC LIMIT ?
                """,
                (customer_token, limit),
            ).fetchall()
            return [self._row_to_exchange(r) for r in rows]

    def list_exchange_all(self, limit: int = 120) -> list[dict[str, Any]]:
        with self._lock, self._conn() as conn:
            rows = conn.execute(
                """
                SELECT * FROM exchange_files
                WHERE wiped = 0
                ORDER BY created_at DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [self._row_to_exchange(r) for r in rows]

    def mark_exchange_wiped(self, file_id: str) -> dict[str, Any] | None:
        with self._lock, self._conn() as conn:
            conn.execute("UPDATE exchange_files SET wiped = 1 WHERE id = ?", (file_id,))
            conn.commit()
        return self.get_exchange_file(file_id)

    def list_expired_exchange(self, retention_hours: float) -> list[dict[str, Any]]:
        cutoff = time.time() - max(0.0, retention_hours) * 3600.0
        with self._lock, self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM exchange_files WHERE wiped = 0 AND created_at <= ?",
                (cutoff,),
            ).fetchall()
            return [self._row_to_exchange(r) for r in rows]
