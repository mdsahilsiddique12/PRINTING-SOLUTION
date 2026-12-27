"""
LANPulse Cyber Cafe Edition — Desktop Counter GUI (PyQt5)
- Silver-Grey Neumorphic aesthetic matching the Admin Dashboard.
- First-time credential setup right in the GUI (Owner picks Shop Name, Owner PIN & Staff PIN — NO terminal PIN hunting!).
- One-click Start / Stop HTTPS (:8444) Server with ZERO black CMD windows.
- Always displays the live scannable Customer Counter QR Code inside the window.
- One-click "Open Owner Dashboard" logs the shop owner in automatically on the host PC (loopback SSO).
- One-click Firewall Setup (UAC admin prompt) & Manage Credentials dialog.
"""

from __future__ import annotations

import ctypes
import io
import os
import sys
import webbrowser
from pathlib import Path
from typing import Any

# Critical Windows pythonw.exe fix: uvicorn crashes if sys.stdout / sys.stderr are None!
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QFont, QImage, QPixmap
from PyQt5.QtWidgets import (
    QApplication,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import server as cafe_server
import tunnel_manager

STYLESHEET = """
QMainWindow, QWidget#root, QDialog {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #edf0f6, stop:0.55 #dfe5ee, stop:1 #d0d8e4);
    color: #121826;
    font-family: "Segoe UI", Arial, sans-serif;
}
QFrame#card {
    background-color: rgba(255, 255, 255, 0.72);
    border: 1px solid rgba(255, 255, 255, 0.92);
    border-radius: 16px;
}
QFrame#qrBox {
    background-color: #ffffff;
    border: 2px solid #cbd5e1;
    border-radius: 16px;
}
QLabel { color: #121826; }
QLabel#title { font-size: 21px; font-weight: 900; color: #0f172a; }
QLabel#muted { color: #5a6678; font-size: 12px; }
QLabel#tag { color: #ff4d1c; font-size: 11px; font-weight: 800; font-family: Consolas, monospace; letter-spacing: 1px; }
QLabel#urlText { color: #2563eb; font-size: 12px; font-weight: 700; font-family: Consolas, monospace; }
QLabel#pillOff {
    background-color: #ffe4e6; border: 1px solid #fb7185; color: #be123c;
    border-radius: 11px; padding: 4px 12px; font-size: 12px; font-weight: 800;
}
QLabel#pillOn {
    background-color: #dcfce7; border: 1px solid #34d399; color: #047857;
    border-radius: 11px; padding: 4px 12px; font-size: 12px; font-weight: 800;
}
QLabel#pendingBig {
    font-size: 26px; font-weight: 900; color: #ff4d1c; font-family: Consolas, monospace;
}
QLineEdit {
    background-color: #e6ebf2;
    border: 1px solid #cbd5e1;
    border-radius: 10px;
    padding: 9px 12px;
    font-size: 13px;
    font-weight: 600;
    color: #0f172a;
}
QLineEdit:focus { border-color: #ff4d1c; background-color: #ffffff; }
QPushButton {
    background-color: #e8edf4;
    border: 1px solid #ffffff;
    border-radius: 10px;
    color: #121826;
    padding: 8px 14px;
    font-size: 12px;
    font-weight: 700;
}
QPushButton:hover { background-color: #f4f7fb; border-color: #ff4d1c; }
QPushButton#hotBtn {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #ff6136, stop:1 #e03a0c);
    border: none;
    color: #ffffff;
    font-size: 14px;
    font-weight: 800;
    padding: 12px 20px;
    border-radius: 12px;
}
QPushButton#stopBtn {
    background-color: #1e293b;
    border: none;
    color: #ffffff;
    font-size: 14px;
    font-weight: 800;
    padding: 12px 20px;
    border-radius: 12px;
}
QPushButton#setupBtn {
    background-color: #059669;
    border: none;
    color: #ffffff;
    padding: 8px 13px;
    border-radius: 10px;
}
"""


def pil_to_pixmap(img) -> QPixmap:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return QPixmap.fromImage(QImage.fromData(buf.getvalue(), "PNG"))


def run_firewall_setup_uac() -> tuple[bool, str]:
    return tunnel_manager.apply_cafe_firewall_uac(admin_port=8444, kiosk_port=8445)


class CredentialsDialog(QDialog):
    def __init__(self, parent: QWidget | None = None, first_time: bool = False) -> None:
        super().__init__(parent)
        self.setWindowTitle("Counter Credentials — LANPulse Cyber Café")
        self.setMinimumWidth(420)
        self.setStyleSheet(STYLESHEET)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(12)

        tag = QLabel("FIRST-TIME SETUP" if first_time else "UPDATE CREDENTIALS")
        tag.setObjectName("tag")
        layout.addWidget(tag)

        heading = QLabel("Set Your Shop Name & Admin PINs")
        heading.setFont(QFont("Segoe UI", 14, QFont.Bold))
        layout.addWidget(heading)

        desc = QLabel(
            "Choose your own Owner PIN (full dashboard, revenue, pricing) and "
            "Staff PIN (approve/print orders only). No random terminal PINs!"
        )
        desc.setObjectName("muted")
        desc.setWordWrap(True)
        layout.addWidget(desc)

        form = QFormLayout()
        form.setSpacing(10)
        self.shop_edit = QLineEdit(cafe_server.db.get_settings().get("shop_name", "LANPulse Print Cafe"))
        self.owner_pin = QLineEdit()
        self.owner_pin.setEchoMode(QLineEdit.Password)
        self.owner_pin.setPlaceholderText("4–8 digits (e.g. 246810)")
        self.staff_pin = QLineEdit()
        self.staff_pin.setEchoMode(QLineEdit.Password)
        self.staff_pin.setPlaceholderText("4–8 digits (e.g. 1234)")
        form.addRow("Shop Name:", self.shop_edit)
        form.addRow("Owner PIN:", self.owner_pin)
        form.addRow("Staff PIN:", self.staff_pin)
        layout.addLayout(form)

        show_btn = QPushButton("Show / Hide PINs")
        show_btn.clicked.connect(self._toggle_echo)
        layout.addWidget(show_btn)

        btns = QHBoxLayout()
        if not first_time:
            cancel = QPushButton("Cancel")
            cancel.clicked.connect(self.reject)
            btns.addWidget(cancel)
        save = QPushButton("Save Credentials")
        save.setObjectName("hotBtn")
        save.clicked.connect(self._save)
        btns.addWidget(save, 1)
        layout.addLayout(btns)

    def _toggle_echo(self) -> None:
        mode = QLineEdit.Normal if self.owner_pin.echoMode() == QLineEdit.Password else QLineEdit.Password
        self.owner_pin.setEchoMode(mode)
        self.staff_pin.setEchoMode(mode)

    def _save(self) -> None:
        shop = self.shop_edit.text().strip()
        op = self.owner_pin.text().strip()
        sp = self.staff_pin.text().strip()
        if shop:
            cafe_server.db.update_settings({"shop_name": shop})
        ok, msg = cafe_server.auth.complete_initial_setup(op, sp)
        if not ok:
            QMessageBox.warning(self, "Invalid PIN", msg)
            return
        QMessageBox.information(self, "Saved", "Shop name & PINs updated! You're ready to start your counter.")
        self.accept()


class CafeDesktopWindow(QMainWindow):
    sig_refresh = pyqtSignal()
    sig_error = pyqtSignal(str)
    sig_tunnel_status = pyqtSignal(str, str)

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("LANPulse Cyber Café — Counter Control Studio")
        self.resize(860, 680)
        self.setMinimumSize(760, 600)
        self.setStyleSheet(STYLESHEET)

        # Dual-Mode! Both 5G Drop (Cloudflare HTTPS — DEFAULT!) and Café Wi-Fi LAN run simultaneously.
        # qr_view controls ONLY which QR is displayed on screen without disconnecting either mode.
        self.qr_view = "5g_drop"   # 5g_drop | wifi | staff
        self.tunnel = tunnel_manager.QuickTunnelManager(Path(__file__).resolve().parent, local_kiosk_port=8445)
        self.tunnel_state = "stopped"
        self.tunnel_msg = ""
        self.controller = cafe_server.EmbeddedCafeController(
            callbacks={
                "new_job": lambda _: self.sig_refresh.emit(),
                "job_update": lambda _: self.sig_refresh.emit(),
                "server_stopped": lambda _: self.sig_refresh.emit(),
                "server_error": lambda err: self.sig_error.emit(str(err)),
            }
        )
        self.sig_refresh.connect(self.refresh_state)
        self.sig_error.connect(lambda e: QMessageBox.critical(self, "Server Error", e))
        self.sig_tunnel_status.connect(self._on_tunnel_status)

        self._build_ui()

        # First-time friendly credential wizard right inside GUI!
        if cafe_server.auth.needs_setup:
            QTimer.singleShot(250, self._open_first_time_setup)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_state)
        self.timer.start(3000)

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(14)

        # ---- Header ----
        head = QHBoxLayout()
        tbox = QVBoxLayout()
        tbox.setSpacing(2)
        tag = QLabel("CYBER CAFÉ & PRINT SHOP EDITION")
        tag.setObjectName("tag")
        self.shop_title = QLabel(cafe_server.db.get_settings().get("shop_name", "LANPulse Print Cafe"))
        self.shop_title.setObjectName("title")
        tbox.addWidget(tag)
        tbox.addWidget(self.shop_title)
        head.addLayout(tbox, 1)

        self.status_pill = QLabel("● Stopped")
        self.status_pill.setObjectName("pillOff")
        head.addWidget(self.status_pill)

        self.org_pill = QLabel(f"ORG: {self.controller.get_org_id()}")
        self.org_pill.setFont(QFont("Consolas", 10, QFont.Bold))
        self.org_pill.setStyleSheet("color: #0f172a; background: rgba(255,255,255,0.85); border: 1px solid #cbd5e1; border-radius: 10px; padding: 5px 10px;")
        self.org_pill.setToolTip("Permanent Organisation ID — used to bind future Staff EXE clients securely to this café.")
        head.addWidget(self.org_pill)

        fw_btn = QPushButton("⚙ Firewall Setup")
        fw_btn.setObjectName("setupBtn")
        fw_btn.clicked.connect(self._run_fw)
        head.addWidget(fw_btn)
        outer.addLayout(head)

        # ---- Dual-Mode Live Status Strip ----
        mstrip = QFrame()
        mstrip.setObjectName("card")
        ml = QHBoxLayout(mstrip)
        ml.setContentsMargins(14, 9, 14, 9)
        ml.setSpacing(10)
        self.pill_5g = QLabel("⚡ 5G Drop (Default): Stopped")
        self.pill_5g.setObjectName("pillOff")
        self.pill_wifi = QLabel("📶 Café Wi-Fi LAN: Stopped")
        self.pill_wifi.setObjectName("pillOff")
        self.pill_staff = QLabel("👥 Staff Portal: /staff")
        self.pill_staff.setStyleSheet("color:#334155;font-weight:700;font-size:12px;background:#e6ebf2;border-radius:10px;padding:4px 10px;")
        ml.addWidget(self.pill_5g)
        ml.addWidget(self.pill_wifi)
        ml.addWidget(self.pill_staff)
        ml.addStretch()
        b_hs = QPushButton("📡 Hotspot Settings")
        b_hs.clicked.connect(tunnel_manager.open_windows_hotspot_settings)
        ml.addWidget(b_hs)
        outer.addWidget(mstrip)

        # ---- Main Control Bar ----
        ctrl = QFrame()
        ctrl.setObjectName("card")
        cl = QHBoxLayout(ctrl)
        cl.setContentsMargins(16, 14, 16, 14)
        cl.setSpacing(10)

        self.start_btn = QPushButton("▶  Start Café Server (HTTPS :8444)")
        self.start_btn.setObjectName("hotBtn")
        self.start_btn.clicked.connect(self.toggle_server)
        cl.addWidget(self.start_btn, 2)

        self.open_admin_btn = QPushButton("🚀 Open Owner Dashboard")
        self.open_admin_btn.setEnabled(False)
        self.open_admin_btn.setToolTip("Opens the full silver-grey Counter Dashboard already logged in as Owner")
        self.open_admin_btn.clicked.connect(self._open_admin)
        cl.addWidget(self.open_admin_btn, 1)

        creds_btn = QPushButton("🔐 Set PINs")
        creds_btn.clicked.connect(lambda: self._open_creds(False))
        cl.addWidget(creds_btn)
        outer.addWidget(ctrl)

        # ---- QR & Status Area ----
        main_card = QFrame()
        main_card.setObjectName("card")
        mc_layout = QVBoxLayout(main_card)
        mc_layout.setContentsMargins(18, 16, 18, 16)

        self.stack = QStackedWidget()

        # Page 0: Stopped
        p_off = QWidget()
        lo = QVBoxLayout(p_off)
        lo.setAlignment(Qt.AlignCenter)
        lo.setSpacing(8)
        ol = QLabel("Your Counter QR Code Appears Here")
        ol.setFont(QFont("Segoe UI", 15, QFont.Bold))
        ol.setAlignment(Qt.AlignCenter)
        osub = QLabel(
            "1. Click 'Set PINs' to choose your own Owner & Staff PINs (no terminal hunting!).\n"
            "2. Click 'Start Café Server' to display the live scannable Customer Counter QR Code.\n"
            "3. Click 'Open Owner Dashboard' to manage orders, default printers & revenue."
        )
        osub.setObjectName("muted")
        osub.setAlignment(Qt.AlignCenter)
        lo.addWidget(ol)
        lo.addWidget(osub)
        self.stack.addWidget(p_off)

        # Page 1: Running — Always-visible Customer Counter QR!
        p_on = QWidget()
        ln = QHBoxLayout(p_on)
        ln.setSpacing(22)

        qr_frame = QFrame()
        qr_frame.setObjectName("qrBox")
        qr_frame.setFixedSize(250, 250)
        qfl = QVBoxLayout(qr_frame)
        qfl.setContentsMargins(10, 10, 10, 10)
        self.qr_lbl = QLabel()
        self.qr_lbl.setAlignment(Qt.AlignCenter)
        qfl.addWidget(self.qr_lbl)
        ln.addWidget(qr_frame)

        info = QVBoxLayout()
        info.setSpacing(9)
        info.addStretch()
        # Clean 3-Way QR Preview Switcher (BOTH 5G Drop & Café Wi-Fi stay LIVE simultaneously!)
        it_row = QHBoxLayout()
        self.btn_mode_5g = QPushButton("⚡ 5G Drop QR (Default)")
        self.btn_mode_5g.setObjectName("hotBtn")
        self.btn_mode_5g.setToolTip("Valid green-lock Cloudflare HTTPS QR · No café Wi-Fi needed · Native WhatsApp Share Sheet install!")
        self.btn_mode_5g.clicked.connect(lambda: self._switch_qr_view("5g_drop"))
        self.btn_mode_wifi = QPushButton("📶 Café Wi-Fi QR (Large Files)")
        self.btn_mode_wifi.setToolTip("Runs AT THE SAME TIME as 5G Drop! Fastest local LAN speed for 100 MB+ files.")
        self.btn_mode_wifi.clicked.connect(lambda: self._switch_qr_view("wifi"))
        self.btn_qr_staff = QPushButton("👥 Staff Login QR")
        self.btn_qr_staff.clicked.connect(lambda: self._switch_qr_view("staff"))
        it_row.addWidget(self.btn_mode_5g, 2)
        it_row.addWidget(self.btn_mode_wifi, 2)
        it_row.addWidget(self.btn_qr_staff, 1)
        info.addLayout(it_row)

        self.qr_title_lbl = QLabel("Customer Counter QR Code")
        self.qr_title_lbl.setFont(QFont("Segoe UI", 14, QFont.Bold))
        info.addWidget(self.qr_title_lbl)

        self.qr_hint_lbl = QLabel("Customers scan this with any phone camera to send documents & camera scans. Zero app install, and zero access to your PC or printers.")
        self.qr_hint_lbl.setObjectName("muted")
        self.qr_hint_lbl.setWordWrap(True)
        info.addWidget(self.qr_hint_lbl)

        self.kiosk_url_lbl = QLabel("—")
        self.kiosk_url_lbl.setObjectName("urlText")
        self.kiosk_url_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        info.addWidget(self.kiosk_url_lbl)

        self.admin_url_lbl = QLabel("—")
        self.admin_url_lbl.setFont(QFont("Consolas", 11, QFont.Bold))
        self.admin_url_lbl.setStyleSheet("color: #0f172a; background: #e2e8f0; border-radius: 8px; padding: 6px 10px;")
        self.admin_url_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        info.addWidget(self.admin_url_lbl)

        row1 = QHBoxLayout()
        self.b_copy_active = QPushButton("📋 Copy Shown Link")
        self.b_copy_active.clicked.connect(self._copy_active_url)
        b_poster = QPushButton("🖨 Print Counter Poster")
        b_poster.clicked.connect(lambda: webbrowser.open(self.controller.poster_url()))
        row1.addWidget(self.b_copy_active)
        row1.addWidget(b_poster)
        info.addLayout(row1)

        row2 = QHBoxLayout()
        b_kiosk = QPushButton("📱 Preview Kiosk")
        b_kiosk.clicked.connect(lambda: webbrowser.open(self.controller.kiosk_url()))
        b_staff = QPushButton("👥 Copy Staff URL")
        b_staff.clicked.connect(lambda: QApplication.clipboard().setText(self.controller.staff_url()))
        b_rot = QPushButton("↻ Rotate QR")
        b_rot.clicked.connect(self._rotate_qr)
        row2.addWidget(b_kiosk)
        row2.addWidget(b_staff)
        row2.addWidget(b_rot)
        info.addLayout(row2)
        info.addStretch()
        ln.addLayout(info, 1)
        self.stack.addWidget(p_on)

        mc_layout.addWidget(self.stack)
        outer.addWidget(main_card, 1)

        # ---- Bottom Live Pending Order Bar ----
        bot = QFrame()
        bot.setObjectName("card")
        bl = QHBoxLayout(bot)
        bl.setContentsMargins(18, 12, 18, 12)
        p_txt = QVBoxLayout()
        p_txt.setSpacing(1)
        pl = QLabel("Pending Customer Orders")
        pl.setFont(QFont("Segoe UI", 11, QFont.Bold))
        ps = QLabel("Click 'Open Owner Dashboard' to preview, assign printer & approve.")
        ps.setObjectName("muted")
        p_txt.addWidget(pl)
        p_txt.addWidget(ps)
        bl.addLayout(p_txt, 1)

        self.pending_lbl = QLabel("0")
        self.pending_lbl.setObjectName("pendingBig")
        bl.addWidget(self.pending_lbl)

        sep_lbl = QLabel("  |  Dropzone:")
        sep_lbl.setObjectName("muted")
        bl.addWidget(sep_lbl)

        self.ex_lbl = QLabel("0")
        self.ex_lbl.setFont(QFont("Consolas", 20, QFont.Bold))
        self.ex_lbl.setStyleSheet("color:#2563eb;")
        bl.addWidget(self.ex_lbl)
        outer.addWidget(bot)

    def _open_first_time_setup(self) -> None:
        dlg = CredentialsDialog(self, first_time=True)
        if dlg.exec_() == QDialog.Accepted:
            self.shop_title.setText(cafe_server.db.get_settings().get("shop_name", "LANPulse Print Cafe"))

    def _open_creds(self, first_time: bool) -> None:
        dlg = CredentialsDialog(self, first_time=first_time)
        if dlg.exec_() == QDialog.Accepted:
            self.shop_title.setText(cafe_server.db.get_settings().get("shop_name", "LANPulse Print Cafe"))

    def _run_fw(self) -> None:
        ok, msg = run_firewall_setup_uac()
        if ok:
            QMessageBox.information(self, "Firewall Setup", msg)
        else:
            QMessageBox.warning(self, "Firewall Setup", msg)

    def toggle_server(self) -> None:
        if self.controller.running:
            self.tunnel.stop()
            self.controller.set_tunnel_url("")
            self.tunnel_state = "stopped"
            self.controller.stop()
            self._set_ui_running(False)
            self.refresh_state()
            return

        ok, info = self.controller.start(https=True, port=8444, kiosk_port=8445)
        if not ok:
            self._set_ui_running(False)
            QMessageBox.warning(self, "Could Not Start Server", info)
            return
        self._set_ui_running(True)
        # Cloudflare 5G Drop is the DEFAULT mode and auto-starts alongside Café Wi-Fi LAN!
        self._start_5g_tunnel()
        self.refresh_state()

    def _on_tunnel_status(self, st: str, msg: str) -> None:
        self.tunnel_state = st
        self.tunnel_msg = msg
        if st == "live":
            self.controller.set_tunnel_url(msg)
        elif st in {"stopped", "error"}:
            self.controller.set_tunnel_url("")
        if st == "error":
            QMessageBox.warning(self, "5G Drop Tunnel", msg)
        self.refresh_state()

    def _start_5g_tunnel(self) -> None:
        self.tunnel_state = "starting"
        self.tunnel_msg = "Starting encrypted 5G Drop HTTPS tunnel..."
        self.tunnel.start(
            on_url=lambda u: (self.controller.set_tunnel_url(u), self.sig_refresh.emit()),
            on_status=lambda st, m: self.sig_tunnel_status.emit(st, m),
            auto_download=True,
        )

    def _switch_qr_view(self, view: str) -> None:
        # Switches ONLY the displayed QR preview — BOTH 5G Drop & Café Wi-Fi stay LIVE simultaneously!
        self.qr_view = view
        self.btn_mode_5g.setObjectName("hotBtn" if view == "5g_drop" else "")
        self.btn_mode_wifi.setObjectName("hotBtn" if view == "wifi" else "")
        self.btn_qr_staff.setObjectName("hotBtn" if view == "staff" else "")
        for b in (self.btn_mode_5g, self.btn_mode_wifi, self.btn_qr_staff):
            b.style().unpolish(b)
            b.style().polish(b)
        if view == "5g_drop" and self.controller.running and not self.tunnel.is_running():
            self._start_5g_tunnel()
        self.refresh_state()

    def _set_ui_running(self, running: bool) -> None:
        if running:
            self.start_btn.setText("■  Stop Café Server")
            self.start_btn.setObjectName("stopBtn")
            self.status_pill.setText("● Running Live")
            self.status_pill.setObjectName("pillOn")
            self.open_admin_btn.setEnabled(True)
        else:
            self.start_btn.setText("▶  Start Café Server (HTTPS :8444)")
            self.start_btn.setObjectName("hotBtn")
            self.status_pill.setText("● Stopped")
            self.status_pill.setObjectName("pillOff")
            self.open_admin_btn.setEnabled(False)
        for w in (self.start_btn, self.status_pill):
            w.style().unpolish(w)
            w.style().polish(w)

    def _open_admin(self) -> None:
        if not self.controller.running:
            QMessageBox.warning(self, "Server Stopped", "Click 'Start Café Server' first to open the Owner Dashboard.")
            return
        webbrowser.open(self.controller.admin_sso_url())

    def _rotate_qr(self) -> None:
        if QMessageBox.question(self, "Rotate Counter QR", "Generate a new Counter QR link? Print a new poster afterward.") == QMessageBox.Yes:
            self.controller.rotate_kiosk_qr()
            self.refresh_state()

    def _active_customer_url(self) -> str:
        if self.qr_view == "5g_drop" and self.tunnel.public_url:
            return self.controller.kiosk_tunnel_url(self.tunnel.public_url)
        return self.controller.kiosk_url()

    def _copy_active_url(self) -> None:
        if not self.controller.running:
            return
        url = self.controller.staff_url() if self.qr_view == "staff" else self._active_customer_url()
        QApplication.clipboard().setText(url)

    def refresh_state(self) -> None:
        self.pending_lbl.setText(str(self.controller.pending_count()))
        if hasattr(self, "ex_lbl"):
            self.ex_lbl.setText(str(self.controller.exchange_count()))
        if not self.controller.running:
            self._set_ui_running(False)
            self.pill_5g.setText("⚡ 5G Drop (Default): Stopped")
            self.pill_5g.setObjectName("pillOff")
            self.pill_wifi.setText("📶 Café Wi-Fi LAN: Stopped")
            self.pill_wifi.setObjectName("pillOff")
            for p in (self.pill_5g, self.pill_wifi):
                p.style().unpolish(p); p.style().polish(p)
            self.stack.setCurrentIndex(0)
            return
        self._set_ui_running(True)
        self.stack.setCurrentIndex(1)
        self.pill_wifi.setText("📶 Café Wi-Fi LAN: LIVE (:8444)")
        self.pill_wifi.setObjectName("pillOn")
        if self.tunnel.public_url:
            self.pill_5g.setText("⚡ 5G Drop (Default): LIVE HTTPS")
            self.pill_5g.setObjectName("pillOn")
        elif self.tunnel_state in {"starting", "downloading"}:
            self.pill_5g.setText("⚡ 5G Drop: Starting...")
            self.pill_5g.setObjectName("pillOff")
        else:
            self.pill_5g.setText("⚡ 5G Drop: Standby")
            self.pill_5g.setObjectName("pillOff")
        for p in (self.pill_5g, self.pill_wifi):
            p.style().unpolish(p); p.style().polish(p)

        if self.qr_view == "staff":
            target_url = self.controller.staff_url()
            self.qr_title_lbl.setText("👥 Staff Quick-Connect QR (Both Modes Active)")
            self.qr_hint_lbl.setText("Staff scan once to open the counter login directly. Both 5G Drop and Café Wi-Fi keep running in the background.")
        elif self.qr_view == "5g_drop":
            if self.tunnel.public_url:
                target_url = self._active_customer_url()
                self.qr_title_lbl.setText("⚡ 5G Drop QR — LIVE (Default Mode)")
                self.qr_hint_lbl.setText("Active Mode: Cloudflare HTTPS (:8445 kiosk-only). Zero Wi-Fi sharing, green-lock HTTPS, WhatsApp Share Sheet ready! Café Wi-Fi QR also works in parallel.")
            else:
                target_url = self.controller.kiosk_url()
                self.qr_title_lbl.setText("⚡ Starting 5G Drop Tunnel (Showing Wi-Fi QR)")
                self.qr_hint_lbl.setText(self.tunnel_msg or "Connecting Cloudflare Quick Tunnel (zero account required). Customers can already use Café Wi-Fi QR meanwhile.")
        else:
            target_url = self.controller.kiosk_url()
            self.qr_title_lbl.setText("📶 Café Wi-Fi QR — LIVE (Large Files Mode)")
            self.qr_hint_lbl.setText("Active Mode: Direct Local LAN (:8444). Best for 100 MB+ files! 5G Drop continues running simultaneously in the background.")
        self.kiosk_url_lbl.setText(target_url)
        self.admin_url_lbl.setText(f"Staff PC Link: {self.controller.staff_url()}  (short: /s)  |  ORG: {self.controller.get_org_id()}")
        try:
            qr = self.controller.qr_png_pil(target_url)
            pix = pil_to_pixmap(qr).scaled(226, 226, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.qr_lbl.setPixmap(pix)
        except Exception as e:
            self.qr_lbl.setText(f"QR Error:\n{e}")

    def closeEvent(self, event) -> None:
        self.tunnel.stop()
        self.controller.set_tunnel_url("")
        if self.controller.running:
            self.controller.stop()
        event.accept()


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName("LANPulse Cyber Cafe")
    win = CafeDesktopWindow()
    win.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
