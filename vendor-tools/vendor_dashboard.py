"""
LANPulse Cyber Café — PRIVATE VENDOR KEY GENERATOR & ANALYTICS DASHBOARD
ONLY FOR THE SOFTWARE OWNER! Never ship this folder or private_key.pem to customers.
Run: start_vendor.bat  (opens http://127.0.0.1:9090)

Features:
- Generate unforgeable Ed25519 1-year license keys (SOLO_1PC / CAFE_3PC / CAFE_5PC).
- Paste any customer's one-click upgrade email to auto-fill Shop, Owner, Org ID, Machine ID & Plan.
- Live Analytics: total customers, active, expiring soon (<=30d), expired, total revenue (INR).
- One-click Renew +1 Year, CSV Export, and pre-filled mailto: key delivery.
- Edit live Plan Prices directly into cyber-cafe-edition/update.json (pushed to all cafés!).
"""

from __future__ import annotations

import base64
import csv
import datetime
import io
import json
import re
import secrets
import sqlite3
import time
import webbrowser
from pathlib import Path
from typing import Any

import uvicorn
from cryptography.hazmat.primitives import serialization
from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

VENDOR_DIR = Path(__file__).resolve().parent
REPO_ROOT = VENDOR_DIR.parent
PRIV_KEY_PATH = VENDOR_DIR / "private_key.pem"
DB_PATH = VENDOR_DIR / "vendor_data.db"
UPDATE_JSON_PATH = REPO_ROOT / "cyber-cafe-edition" / "update.json"

PLAN_META = {
    "SOLO_1PC": {"name": "1-PC Solo Counter", "max_pcs": 1, "default_price": 999},
    "CAFE_3PC": {"name": "3-PC Cyber Café", "max_pcs": 3, "default_price": 1999},
    "CAFE_5PC": {"name": "5-PC Pro Centre", "max_pcs": 5, "default_price": 2999},
}


def _b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode("ascii").rstrip("=")


def _load_priv_key():
    if not PRIV_KEY_PATH.is_file():
        raise RuntimeError(f"Missing private key: {PRIV_KEY_PATH}")
    return serialization.load_pem_private_key(PRIV_KEY_PATH.read_bytes(), password=None)


def sign_license_key(
    org_id: str,
    plan: str,
    shop_name: str,
    machine_id: str = "",
    days: int = 365,
) -> tuple[str, dict[str, Any]]:
    plan = plan.strip().upper()
    if plan not in PLAN_META:
        raise ValueError(f"Unknown plan: {plan}")
    now = time.time()
    exp = now + max(1, int(days)) * 86400.0
    payload = {
        "key_id": f"K-{secrets.token_hex(4).upper()}",
        "org_id": org_id.strip().upper(),
        "machine_id": machine_id.strip().upper(),
        "plan": plan,
        "max_pcs": PLAN_META[plan]["max_pcs"],
        "shop_name": shop_name.strip()[:80],
        "issued_at": round(now, 1),
        "expires_at": round(exp, 1),
    }
    payload_bytes = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    sig = _load_priv_key().sign(payload_bytes)
    key_str = f"LPC1.{_b64u(payload_bytes)}.{_b64u(sig)}"
    return key_str, payload


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(str(DB_PATH))
    c.row_factory = sqlite3.Row
    return c


def _init_db() -> None:
    with _conn() as c:
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS issued_keys (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key_id TEXT UNIQUE NOT NULL,
                license_key TEXT NOT NULL,
                owner_name TEXT NOT NULL DEFAULT '',
                shop_name TEXT NOT NULL DEFAULT '',
                email TEXT NOT NULL DEFAULT '',
                phone TEXT NOT NULL DEFAULT '',
                org_id TEXT NOT NULL,
                machine_id TEXT NOT NULL DEFAULT '',
                plan TEXT NOT NULL,
                max_pcs INTEGER NOT NULL,
                price_paid REAL NOT NULL DEFAULT 0,
                issued_at REAL NOT NULL,
                expires_at REAL NOT NULL,
                notes TEXT NOT NULL DEFAULT ''
            )
            """
        )
        c.commit()


_init_db()
app = FastAPI(title="LANPulse Vendor License Studio", docs_url=None, redoc_url=None)


class GenerateBody(BaseModel):
    owner_name: str = ""
    shop_name: str = ""
    email: str = ""
    phone: str = ""
    org_id: str
    machine_id: str = ""
    plan: str = "CAFE_3PC"
    days: int = 365
    price_paid: float = 0.0
    notes: str = ""


class ParseBody(BaseModel):
    text: str


class PricesBody(BaseModel):
    SOLO_1PC: int
    CAFE_3PC: int
    CAFE_5PC: int


def _load_plan_prices() -> dict[str, int]:
    out = {k: v["default_price"] for k, v in PLAN_META.items()}
    if UPDATE_JSON_PATH.is_file():
        try:
            u = json.loads(UPDATE_JSON_PATH.read_text(encoding="utf-8"))
            for code in out:
                pv = u.get("plans", {}).get(code, {}).get("price_inr")
                if pv is not None:
                    out[code] = int(pv)
        except Exception:
            pass
    return out


@app.get("/api/vendor/summary")
async def vendor_summary():
    now = time.time()
    with _conn() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM issued_keys ORDER BY issued_at DESC").fetchall()]
    active = expiring = expired = 0
    revenue = 0.0
    by_plan: dict[str, int] = {"SOLO_1PC": 0, "CAFE_3PC": 0, "CAFE_5PC": 0}
    for r in rows:
        revenue += float(r.get("price_paid") or 0)
        by_plan[r["plan"]] = by_plan.get(r["plan"], 0) + 1
        days_left = int((float(r["expires_at"]) - now + 86399) // 86400)
        r["days_left"] = max(0, days_left)
        if now > float(r["expires_at"]):
            r["status"] = "expired"
            expired += 1
        elif days_left <= 30:
            r["status"] = "expiring"
            expiring += 1
        else:
            r["status"] = "active"
            active += 1
    return {
        "total": len(rows),
        "active": active,
        "expiring": expiring,
        "expired": expired,
        "revenue_inr": round(revenue, 2),
        "by_plan": by_plan,
        "prices": _load_plan_prices(),
        "keys": rows,
    }


@app.post("/api/vendor/parse-email")
async def vendor_parse_email(body: ParseBody):
    t = body.text or ""
    def grab(pattern: str) -> str:
        m = re.search(pattern, t, re.IGNORECASE)
        return m.group(1).strip() if m else ""
    plan_raw = grab(r"Requested Plan:\s*.*?\b(SOLO_1PC|CAFE_3PC|CAFE_5PC)\b") or (
        "SOLO_1PC" if "1-PC" in t else ("CAFE_5PC" if "5-PC" in t else "CAFE_3PC")
    )
    return {
        "shop_name": grab(r"Shop Name:\s*(.+)"),
        "owner_name": grab(r"Owner(?:\s*/\s*Account)?:\s*(.+)"),
        "org_id": grab(r"(LP-[A-Z0-9]{4}-[A-Z0-9]{4})"),
        "machine_id": grab(r"(HW-[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4})"),
        "plan": plan_raw.upper(),
        "notes": grab(r"Notes:\s*(.+)"),
    }


@app.post("/api/vendor/generate")
async def vendor_generate(body: GenerateBody):
    org_id = body.org_id.strip().upper()
    if len(org_id) < 4:
        raise HTTPException(status_code=400, detail="Valid Organisation ID (e.g. LP-1D56-C874) is required.")
    prices = _load_plan_prices()
    paid = body.price_paid if body.price_paid > 0 else float(prices.get(body.plan.upper(), 0))
    key_str, payload = sign_license_key(org_id, body.plan, body.shop_name, body.machine_id, body.days)
    with _conn() as c:
        c.execute(
            """
            INSERT INTO issued_keys(key_id, license_key, owner_name, shop_name, email, phone, org_id, machine_id, plan, max_pcs, price_paid, issued_at, expires_at, notes)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                payload["key_id"], key_str, body.owner_name.strip(), body.shop_name.strip(),
                body.email.strip(), body.phone.strip(), org_id, body.machine_id.strip().upper(),
                payload["plan"], payload["max_pcs"], paid, payload["issued_at"], payload["expires_at"], body.notes.strip(),
            ),
        )
        c.commit()
    return {"ok": True, "license_key": key_str, "payload": payload, "price_paid": paid}


@app.post("/api/vendor/renew/{rec_id}")
async def vendor_renew(rec_id: int):
    with _conn() as c:
        row = c.execute("SELECT * FROM issued_keys WHERE id=?", (rec_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Record not found.")
    prices = _load_plan_prices()
    paid = float(prices.get(row["plan"], 0))
    key_str, payload = sign_license_key(row["org_id"], row["plan"], row["shop_name"], row["machine_id"], 365)
    with _conn() as c:
        c.execute(
            """
            INSERT INTO issued_keys(key_id, license_key, owner_name, shop_name, email, phone, org_id, machine_id, plan, max_pcs, price_paid, issued_at, expires_at, notes)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                payload["key_id"], key_str, row["owner_name"], row["shop_name"],
                row["email"], row["phone"], row["org_id"], row["machine_id"],
                payload["plan"], payload["max_pcs"], paid, payload["issued_at"], payload["expires_at"], "Renewed +1 year",
            ),
        )
        c.commit()
    return {"ok": True, "license_key": key_str, "payload": payload}


@app.put("/api/vendor/prices")
async def vendor_update_prices(body: PricesBody):
    if not UPDATE_JSON_PATH.is_file():
        raise HTTPException(status_code=404, detail="update.json not found.")
    u = json.loads(UPDATE_JSON_PATH.read_text(encoding="utf-8"))
    plans = u.get("plans") or {}
    for code, val in (("SOLO_1PC", body.SOLO_1PC), ("CAFE_3PC", body.CAFE_3PC), ("CAFE_5PC", body.CAFE_5PC)):
        entry = plans.get(code) or {}
        entry["name"] = entry.get("name") or PLAN_META[code]["name"]
        entry["price_inr"] = max(0, int(val))
        entry["billing"] = "per year"
        plans[code] = entry
    u["plans"] = plans
    UPDATE_JSON_PATH.write_text(json.dumps(u, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"ok": True, "prices": _load_plan_prices()}


@app.get("/api/vendor/export.csv")
async def vendor_export_csv():
    with _conn() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM issued_keys ORDER BY issued_at DESC").fetchall()]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["KeyID", "Owner", "Shop", "Email", "Phone", "OrgID", "MachineID", "Plan", "MaxPCs", "PricePaidINR", "Issued", "Expires", "Notes"])
    for r in rows:
        w.writerow([
            r["key_id"], r["owner_name"], r["shop_name"], r["email"], r["phone"],
            r["org_id"], r["machine_id"], r["plan"], r["max_pcs"], r["price_paid"],
            datetime.datetime.fromtimestamp(r["issued_at"]).strftime("%Y-%m-%d"),
            datetime.datetime.fromtimestamp(r["expires_at"]).strftime("%Y-%m-%d"),
            r["notes"],
        ])
    return Response(content=buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="lanpulse_customers.csv"'})


@app.get("/", response_class=HTMLResponse)
async def vendor_ui():
    return HTMLResponse("""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>LANPulse — Vendor License & Analytics Studio (PRIVATE)</title>
<style>
  :root{--bg:#1f232b;--surf:#2a2f3a;--rec:#191c23;--ink:#eef0f4;--mut:#95a0b2;--line:#3e4554;--acc:#ff4a1c;--ok:#14d390;--warn:#f5aa2a;--bad:#ff5c72;}
  *{box-sizing:border-box} body{margin:0;background:var(--bg);color:var(--ink);font-family:"Segoe UI",system-ui,sans-serif;padding:20px}
  .wrap{max-width:1240px;margin:auto;display:flex;flex-direction:column;gap:16px}
  .top{display:flex;justify-content:space-between;align-items:center;border-bottom:2px solid var(--acc);padding-bottom:12px;flex-wrap:wrap;gap:10px}
  h1{margin:0;font-size:20px} .tag{font-family:Consolas,monospace;font-size:11px;color:var(--acc);font-weight:700;letter-spacing:.1em}
  .kpis{display:grid;grid-template-columns:repeat(5,1fr);gap:12px}
  .kpi{background:var(--surf);border:1px solid var(--line);border-radius:4px;padding:14px}
  .kpi span{display:block;font-family:Consolas,monospace;font-size:10px;color:var(--mut);text-transform:uppercase}
  .kpi strong{font-size:24px;font-family:Consolas,monospace}
  .grid2{display:grid;grid-template-columns:1.25fr .85fr;gap:16px}
  .card{background:var(--surf);border:1px solid var(--line);border-radius:4px;padding:16px}
  .card h2{margin:0 0 10px;font-size:13px;font-family:Consolas,monospace;text-transform:uppercase;letter-spacing:.06em;border-bottom:1px solid var(--line);padding-bottom:7px}
  .fgrid{display:grid;grid-template-columns:1fr 1fr;gap:10px}
  label{display:block;font-size:10px;font-family:Consolas,monospace;color:var(--mut);text-transform:uppercase;margin:6px 0 3px}
  input,select,textarea{width:100%;background:var(--rec);border:1px solid var(--line);color:var(--ink);padding:8px 10px;border-radius:3px;font-size:13px;outline:none}
  input:focus,select:focus,textarea:focus{border-color:var(--acc)}
  .btn{background:var(--surf);border:1px solid var(--line);color:var(--ink);padding:8px 12px;border-radius:3px;font-family:Consolas,monospace;font-size:11px;font-weight:700;cursor:pointer;text-transform:uppercase;text-decoration:none}
  .btn-hot{background:var(--acc);border-color:var(--acc);color:#fff}
  table{width:100%;border-collapse:collapse;font-size:12px}
  th,td{text-align:left;padding:8px;border-bottom:1px solid var(--line);font-family:Consolas,monospace}
  th{color:var(--mut);font-size:10px;text-transform:uppercase}
  .b{padding:2px 6px;border-radius:2px;font-size:10px;font-weight:700;border:1px solid}
  .b-ok{color:var(--ok);border-color:var(--ok)} .b-warn{color:var(--warn);border-color:var(--warn)} .b-bad{color:var(--bad);border-color:var(--bad)}
  .keybox{background:var(--rec);border:1px solid var(--ok);padding:10px;font-family:Consolas,monospace;font-size:11px;word-break:break-all;margin-top:10px;display:none}
  @media(max-width:900px){.kpis,.grid2,.fgrid{grid-template-columns:1fr}}
</style></head><body><div class="wrap">
  <div class="top">
    <div><div class="tag">PRIVATE OWNER TOOL // DO NOT SHARE</div><h1>LANPulse License Generator &amp; Customer Analytics</h1></div>
    <div style="display:flex;gap:8px"><a class="btn" href="/api/vendor/export.csv">Export CSV</a><button class="btn" onclick="loadAll()">↻ Refresh</button></div>
  </div>
  <div class="kpis">
    <div class="kpi"><span>Total Customers</span><strong id="kTotal">0</strong></div>
    <div class="kpi"><span>Active Keys</span><strong id="kActive" style="color:var(--ok)">0</strong></div>
    <div class="kpi"><span>Expiring ≤ 30d</span><strong id="kExpSoon" style="color:var(--warn)">0</strong></div>
    <div class="kpi"><span>Expired</span><strong id="kExp" style="color:var(--bad)">0</strong></div>
    <div class="kpi"><span>Total Revenue</span><strong id="kRev">₹0</strong></div>
  </div>
  <div class="grid2">
    <div class="card">
      <h2>Generate 1-Year Ed25519 License Key</h2>
      <label>Paste Customer Upgrade Email (Optional Auto-Fill)</label>
      <div style="display:flex;gap:8px"><textarea id="pasteBox" rows="2" placeholder="Paste customer's mailto request here to auto-fill Shop, Org ID, Machine ID & Plan..."></textarea><button type="button" class="btn" onclick="parseMail()">Auto-Fill</button></div>
      <div class="fgrid">
        <div><label>Owner Name</label><input id="fOwner" placeholder="e.g. Rajesh Verma"></div>
        <div><label>Shop Name</label><input id="fShop" placeholder="e.g. Verma Cyber Cafe"></div>
        <div><label>Email</label><input id="fEmail" placeholder="customer@email.com"></div>
        <div><label>Phone / WhatsApp</label><input id="fPhone" placeholder="+91 98XXXXXXXX"></div>
        <div><label>Organisation ID *</label><input id="fOrg" placeholder="LP-XXXX-XXXX"></div>
        <div><label>Machine ID (Recommended)</label><input id="fHw" placeholder="HW-XXXX-XXXX-XXXX (optional)"></div>
        <div><label>Plan</label><select id="fPlan"><option value="SOLO_1PC">1-PC Solo Counter</option><option value="CAFE_3PC" selected>3-PC Cyber Café</option><option value="CAFE_5PC">5-PC Pro Centre</option></select></div>
        <div><label>Validity (Days)</label><input id="fDays" type="number" value="365"></div>
        <div><label>Price Paid (INR, 0 = plan default)</label><input id="fPaid" type="number" value="0"></div>
        <div><label>Notes</label><input id="fNotes" placeholder="UPI ref / city"></div>
      </div>
      <div style="margin-top:12px;display:flex;gap:8px"><button class="btn btn-hot" style="flex:1" onclick="genKey()">Mint Cryptographic License Key</button></div>
      <div id="keyOut" class="keybox"></div>
      <div id="keyBtns" style="display:none;gap:8px;margin-top:8px"><button class="btn" onclick="copyKey()">Copy Key</button><a id="replyMail" class="btn btn-hot" href="#">Email Key to Customer →</a></div>
    </div>
    <div class="card">
      <h2>Live Plan Prices (Synced via update.json)</h2>
      <p style="font-size:12px;color:var(--mut);margin-top:0">Editing prices updates <code>cyber-cafe-edition/update.json</code>. Commit &amp; push <code>main</code> so every café's Compare Plans screen updates automatically.</p>
      <label>1-PC Solo Counter (₹ / year)</label><input id="p1" type="number">
      <label>3-PC Cyber Café (₹ / year)</label><input id="p3" type="number">
      <label>5-PC Pro Centre (₹ / year)</label><input id="p5" type="number">
      <button class="btn btn-hot" style="width:100%;margin-top:12px" onclick="savePrices()">Save Prices to update.json</button>
      <div id="pMsg" style="font-family:Consolas,monospace;font-size:11px;color:var(--ok);margin-top:8px"></div>
    </div>
  </div>
  <div class="card" style="overflow-x:auto">
    <h2>Issued Licenses &amp; Expiry Analytics</h2>
    <table><thead><tr><th>Status</th><th>Owner / Shop</th><th>Org ID</th><th>Plan</th><th>Paid</th><th>Issued</th><th>Expires</th><th>Left</th><th>Action</th></tr></thead><tbody id="tblBody"></tbody></table>
  </div>
</div>
<script>
const $ = s => document.querySelector(s); let lastKey = "";
async function loadAll(){
  const d = await (await fetch("/api/vendor/summary")).json();
  $("#kTotal").textContent = d.total; $("#kActive").textContent = d.active; $("#kExpSoon").textContent = d.expiring; $("#kExp").textContent = d.expired;
  $("#kRev").textContent = "₹" + Number(d.revenue_inr).toLocaleString("en-IN");
  $("#p1").value = d.prices.SOLO_1PC; $("#p3").value = d.prices.CAFE_3PC; $("#p5").value = d.prices.CAFE_5PC;
  $("#tblBody").innerHTML = (d.keys||[]).map(r => {
    const cls = r.status === "active" ? "b-ok" : (r.status === "expiring" ? "b-warn" : "b-bad");
    const iss = new Date(r.issued_at*1000).toISOString().slice(0,10);
    const exp = new Date(r.expires_at*1000).toISOString().slice(0,10);
    return `<tr><td><span class="b ${cls}">${r.status.toUpperCase()}</span></td><td><strong>${r.shop_name||"-"}</strong><br><small style="color:var(--mut)">${r.owner_name||""} ${r.phone||""}</small></td><td>${r.org_id}</td><td>${r.plan}</td><td>₹${r.price_paid}</td><td>${iss}</td><td>${exp}</td><td>${r.days_left}d</td><td><button class="btn" onclick="renew(${r.id})">+1 Yr</button></td></tr>`;
  }).join("") || `<tr><td colspan="9" style="text-align:center;color:var(--mut);padding:20px">No license keys issued yet.</td></tr>`;
}
async function parseMail(){
  const r = await (await fetch("/api/vendor/parse-email",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text:$("#pasteBox").value})})).json();
  if(r.shop_name)$("#fShop").value=r.shop_name; if(r.owner_name)$("#fOwner").value=r.owner_name;
  if(r.org_id)$("#fOrg").value=r.org_id; if(r.machine_id)$("#fHw").value=r.machine_id;
  if(r.plan)$("#fPlan").value=r.plan; if(r.notes)$("#fNotes").value=r.notes;
}
async function genKey(){
  const body = {owner_name:$("#fOwner").value,shop_name:$("#fShop").value,email:$("#fEmail").value,phone:$("#fPhone").value,org_id:$("#fOrg").value,machine_id:$("#fHw").value,plan:$("#fPlan").value,days:Number($("#fDays").value)||365,price_paid:Number($("#fPaid").value)||0,notes:$("#fNotes").value};
  const resp = await fetch("/api/vendor/generate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  const d = await resp.json(); if(!resp.ok){alert(d.detail||"Failed");return;}
  lastKey = d.license_key; $("#keyOut").textContent = lastKey; $("#keyOut").style.display="block"; $("#keyBtns").style.display="flex";
  const subj = encodeURIComponent(`Your LANPulse Cafe ${body.plan} 1-Year License Key (${body.org_id})`);
  const txt = encodeURIComponent(`Hello ${body.owner_name||"Partner"},\n\nThank you for upgrading ${body.shop_name||"your café"}!\n\nYour 1-Year License Key (${body.plan}):\n${lastKey}\n\nHow to activate:\n1. Open LANPulse Counter Studio -> Settings -> License & Plans\n2. Paste the key above and click Activate License Key.\n\nSupport: +91 8581868466`);
  $("#replyMail").href = `mailto:${encodeURIComponent(body.email||"")}?subject=${subj}&body=${txt}`;
  loadAll();
}
async function renew(id){
  if(!confirm("Issue a fresh +365 day renewal key for this customer?")) return;
  const d = await (await fetch(`/api/vendor/renew/${id}`,{method:"POST"})).json();
  lastKey = d.license_key; $("#keyOut").textContent = lastKey; $("#keyOut").style.display="block"; $("#keyBtns").style.display="flex";
  loadAll();
}
async function savePrices(){
  const resp = await fetch("/api/vendor/prices",{method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify({SOLO_1PC:Number($("#p1").value),CAFE_3PC:Number($("#p3").value),CAFE_5PC:Number($("#p5").value)})});
  $("#pMsg").textContent = resp.ok ? "Saved to cyber-cafe-edition/update.json! Commit & push main to sync prices." : "Error saving prices.";
}
function copyKey(){ navigator.clipboard.writeText(lastKey); alert("License key copied!"); }
loadAll();
</script></body></html>""")


if __name__ == "__main__":
    webbrowser.open("http://127.0.0.1:9090")
    uvicorn.run(app, host="127.0.0.1", port=9090, log_level="warning")
