"""
LANPulse Desktop GUI Launcher (.exe ready via PyInstaller)
- Zero black CMD windows — clean dark glassmorphic PyQt5 desktop app.
- One-click Initial Setup (Firewall + Private Wi-Fi via UAC elevation).
- Live System Diagnostics with direct Windows Settings / Fix buttons.
- Big Start / Stop Sharing toggle with dynamic 6-digit PIN + QR auto-login.
- Smart Auto-Hiding QR: displays QR when 0 devices connected, hides QR as soon
  as a device connects, and re-shows a fresh QR when all devices disconnect!
- Reverse / Cross-Connection invite popup when another laptop offers control.
"""

from __future__ import annotations

import io
import os
import sys
import threading
import webbrowser
from typing import Any

from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QFont, QIcon, QImage, QPixmap
from PyQt5.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import diagnostics
import server as lan_server


STYLESHEET = """
QMainWindow, QWidget#root {
    background-color: #060a14;
    color: #f8fafc;
    font-family: "Segoe UI", Arial, sans-serif;
}
QFrame#card {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #0f1a33, stop:1 #0b1224);
    border: 1px solid #223254;
    border-radius: 16px;
}
QFrame#diagRow {
    background-color: #101b32;
    border: 1px solid #1f2e4c;
    border-radius: 11px;
}
QFrame#deviceRow {
    background-color: #0c2430;
    border: 1px solid #0891b2;
    border-radius: 11px;
}
QLabel {
    color: #f8fafc;
}
QLabel#muted {
    color: #94a3b8;
    font-size: 12px;
}
QLabel#title {
    font-size: 23px;
    font-weight: 900;
    color: #f8fafc;
}
QLabel#sectionTitle {
    font-size: 14px;
    font-weight: 800;
    color: #e2e8f0;
}
QLabel#pinCode {
    font-size: 30px;
    font-weight: 900;
    letter-spacing: 7px;
    color: #22d3ee;
    font-family: Consolas, monospace;
}
QLabel#urlText {
    font-size: 13px;
    font-weight: 700;
    color: #38bdf8;
    font-family: Consolas, monospace;
}
QLabel#statusPillOff {
    background-color: rgba(244, 63, 94, 0.16);
    border: 1px solid #f43f5e;
    color: #fda4af;
    border-radius: 12px;
    padding: 5px 13px;
    font-size: 12px;
    font-weight: 800;
}
QLabel#statusPillOn {
    background-color: rgba(16, 185, 129, 0.2);
    border: 1px solid #10b981;
    color: #34d399;
    border-radius: 12px;
    padding: 5px 13px;
    font-size: 12px;
    font-weight: 800;
}
QPushButton {
    background-color: #192642;
    border: 1px solid #2d4066;
    border-radius: 11px;
    color: #f1f5f9;
    padding: 8px 14px;
    font-size: 12px;
    font-weight: 700;
}
QPushButton:hover {
    background-color: #223458;
    border-color: #38bdf8;
}
QPushButton#startBtn {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #06b6d4, stop:0.55 #2563eb, stop:1 #7c3aed);
    border: none;
    color: #ffffff;
    font-size: 15px;
    font-weight: 800;
    padding: 14px 24px;
    border-radius: 13px;
}
QPushButton#startBtn:hover {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #22d3ee, stop:0.55 #3b82f6, stop:1 #8b5cf6);
}
QPushButton#stopBtn {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #e11d48, stop:1 #f97316);
    border: none;
    color: #ffffff;
    font-size: 15px;
    font-weight: 800;
    padding: 14px 24px;
    border-radius: 13px;
}
QPushButton#setupBtn {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #10b981, stop:1 #06b6d4);
    border: none;
    color: #ffffff;
    padding: 9px 16px;
    border-radius: 11px;
}
QPushButton#fixBtn {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #0284c7, stop:1 #2563eb);
    border: none;
    color: #ffffff;
    padding: 7px 13px;
    font-size: 11px;
    border-radius: 9px;
}
QPushButton#dangerBtn {
    background-color: rgba(244, 63, 94, 0.16);
    border: 1px solid #f43f5e;
    color: #fda4af;
}
QComboBox {
    background-color: #101b32;
    border: 1px solid #2d4066;
    border-radius: 11px;
    padding: 9px 12px;
    color: #f1f5f9;
    font-weight: 700;
    font-size: 12px;
}
QScrollArea {
    border: none;
    background: transparent;
}
"""


def pil_to_qpixmap(img) -> QPixmap:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    qimg = QImage.fromData(buf.getvalue(), "PNG")
    return QPixmap.fromImage(qimg)


class LANPulseDesktopApp(QMainWindow):
    sig_refresh_ui = pyqtSignal()
    sig_reverse_offer = pyqtSignal(dict)
    sig_server_error = pyqtSignal(str)
    sig_diagnostics_ready = pyqtSignal(dict)

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("LANPulse — Local Print & Remote PC Hub")
        self.setMinimumSize(640, 740)
        self.resize(700, 810)
        self.setStyleSheet(STYLESHEET)

        self.force_show_qr = False
        self.last_diag: dict[str, Any] = {}

        self.controller = lan_server.EmbeddedServerController(
            callbacks={
                "server_started": lambda _: self.sig_refresh_ui.emit(),
                "server_stopped": lambda _: self.sig_refresh_ui.emit(),
                "clients_changed": lambda _: self.sig_refresh_ui.emit(),
                "session_changed": lambda _: self.sig_refresh_ui.emit(),
                "pair_consumed": lambda _: self.sig_refresh_ui.emit(),
                "reverse_offer": lambda offer: self.sig_reverse_offer.emit(offer),
                "server_error": lambda err: self.sig_server_error.emit(str(err)),
            }
        )

        self.sig_refresh_ui.connect(self.refresh_pairing_panel)
        self.sig_reverse_offer.connect(self.on_reverse_offer)
        self.sig_server_error.connect(lambda err: QMessageBox.critical(self, "Server Error", err))
        self.sig_diagnostics_ready.connect(self.render_diagnostics)

        self._build_ui()
        self.run_diagnostics_async()

        # Gentle UI poll so connected device counts & timers stay fresh
        self.poll_timer = QTimer(self)
        self.poll_timer.timeout.connect(self.refresh_pairing_panel)
        self.poll_timer.start(2500)

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)

        outer = QVBoxLayout(root)
        outer.setContentsMargins(18, 16, 18, 16)
        outer.setSpacing(12)

        # ---- Top Header ----
        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title = QLabel("LANPulse")
        title.setObjectName("title")
        sub = QLabel("100% Local Wi-Fi Print Hub • File Dropzone • Clipboard • Remote PC")
        sub.setObjectName("muted")
        title_box.addWidget(title)
        title_box.addWidget(sub)
        header.addLayout(title_box, 1)

        self.status_pill = QLabel("● Stopped")
        self.status_pill.setObjectName("statusPillOff")
        header.addWidget(self.status_pill)

        self.setup_btn = QPushButton("⚙ Initial Setup")
        self.setup_btn.setObjectName("setupBtn")
        self.setup_btn.setToolTip("Automatically configure Windows Firewall & Private Wi-Fi (Admin UAC)")
        self.setup_btn.clicked.connect(self.run_initial_setup)
        header.addWidget(self.setup_btn)
        outer.addLayout(header)

        # ---- Control Bar Card ----
        ctrl_card = QFrame()
        ctrl_card.setObjectName("card")
        ctrl_layout = QHBoxLayout(ctrl_card)
        ctrl_layout.setContentsMargins(16, 14, 16, 14)
        ctrl_layout.setSpacing(10)

        self.start_btn = QPushButton("▶  Start Sharing")
        self.start_btn.setObjectName("startBtn")
        self.start_btn.clicked.connect(self.toggle_sharing)
        ctrl_layout.addWidget(self.start_btn, 2)

        self.mode_combo = QComboBox()
        self.mode_combo.addItem("🔒 HTTPS :8443 (Phones)", "https")
        self.mode_combo.addItem("⚡ HTTP :5050 (Fast LAN)", "http")
        self.mode_combo.setMinimumWidth(185)
        ctrl_layout.addWidget(self.mode_combo)

        self.open_btn = QPushButton("🌐 Open Hub")
        self.open_btn.setEnabled(False)
        self.open_btn.clicked.connect(self.open_in_browser)
        ctrl_layout.addWidget(self.open_btn)
        outer.addWidget(ctrl_card)

        # ---- Dynamic Smart QR / Connected Devices Card ----
        self.pair_card = QFrame()
        self.pair_card.setObjectName("card")
        pair_outer = QVBoxLayout(self.pair_card)
        pair_outer.setContentsMargins(16, 14, 16, 14)

        self.pair_stack = QStackedWidget()

        # Page 0: Server stopped placeholder
        page_off = QWidget()
        l_off = QVBoxLayout(page_off)
        l_off.setAlignment(Qt.AlignCenter)
        l_off.setSpacing(8)
        off_lbl = QLabel("Ready to Share Locally")
        off_lbl.setFont(QFont("Segoe UI", 15, QFont.Bold))
        off_lbl.setAlignment(Qt.AlignCenter)
        off_sub = QLabel(
            "Click 'Start Sharing' above to generate a fresh QR code & dynamic 6-digit PIN.\n"
            "First time on this PC? Click 'Initial Setup' (top-right) to allow Private Wi-Fi access."
        )
        off_sub.setObjectName("muted")
        off_sub.setAlignment(Qt.AlignCenter)
        l_off.addWidget(off_lbl)
        l_off.addWidget(off_sub)
        self.pair_stack.addWidget(page_off)

        # Page 1: QR Scanner Visible (0 devices OR user toggled "Show QR")
        page_qr = QWidget()
        l_qr = QHBoxLayout(page_qr)
        l_qr.setSpacing(18)

        self.qr_label = QLabel()
        self.qr_label.setFixedSize(210, 210)
        self.qr_label.setAlignment(Qt.AlignCenter)
        self.qr_label.setStyleSheet("background: #ffffff; border-radius: 14px; padding: 6px;")
        l_qr.addWidget(self.qr_label)

        qr_info = QVBoxLayout()
        qr_info.setSpacing(8)
        qr_info.addStretch()
        qr_title = QLabel("Scan QR with Your Phone Camera")
        qr_title.setFont(QFont("Segoe UI", 14, QFont.Bold))
        qr_info.addWidget(qr_title)

        qr_hint = QLabel("Auto-logs in with zero typing! QR automatically hides once a device connects.")
        qr_hint.setObjectName("muted")
        qr_hint.setWordWrap(True)
        qr_info.addWidget(qr_hint)

        pin_lbl_head = QLabel("OR ENTER DYNAMIC PIN:")
        pin_lbl_head.setObjectName("muted")
        qr_info.addWidget(pin_lbl_head)

        self.pin_value_lbl = QLabel("------")
        self.pin_value_lbl.setObjectName("pinCode")
        qr_info.addWidget(self.pin_value_lbl)

        self.url_value_lbl = QLabel("—")
        self.url_value_lbl.setObjectName("urlText")
        self.url_value_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        qr_info.addWidget(self.url_value_lbl)

        qr_btns = QHBoxLayout()
        copy_btn = QPushButton("📋 Copy URL")
        copy_btn.clicked.connect(self.copy_url)
        regen_btn = QPushButton("↻ New Code")
        regen_btn.clicked.connect(self.rotate_code)
        self.hide_qr_btn = QPushButton("Hide QR")
        self.hide_qr_btn.setVisible(False)
        self.hide_qr_btn.clicked.connect(self.hide_qr_manual)
        qr_btns.addWidget(copy_btn)
        qr_btns.addWidget(regen_btn)
        qr_btns.addWidget(self.hide_qr_btn)
        qr_info.addLayout(qr_btns)
        qr_info.addStretch()
        l_qr.addLayout(qr_info, 1)
        self.pair_stack.addWidget(page_qr)

        # Page 2: Device Connected (QR auto-hidden!)
        page_conn = QWidget()
        l_conn = QVBoxLayout(page_conn)
        l_conn.setSpacing(10)

        conn_top = QHBoxLayout()
        self.conn_heading = QLabel("✓ Device Connected — QR Hidden for Security")
        self.conn_heading.setFont(QFont("Segoe UI", 14, QFont.Bold))
        self.conn_heading.setStyleSheet("color: #34d399;")
        conn_top.addWidget(self.conn_heading, 1)

        show_qr_btn = QPushButton("+ Show QR (Add Device)")
        show_qr_btn.clicked.connect(self.show_qr_manual)
        disc_btn = QPushButton("Disconnect All")
        disc_btn.setObjectName("dangerBtn")
        disc_btn.clicked.connect(self.disconnect_all)
        conn_top.addWidget(show_qr_btn)
        conn_top.addWidget(disc_btn)
        l_conn.addLayout(conn_top)

        self.devices_box = QVBoxLayout()
        self.devices_box.setSpacing(6)
        l_conn.addLayout(self.devices_box)

        self.conn_url_hint = QLabel("")
        self.conn_url_hint.setObjectName("muted")
        l_conn.addWidget(self.conn_url_hint)
        self.pair_stack.addWidget(page_conn)

        pair_outer.addWidget(self.pair_stack)
        outer.addWidget(self.pair_card)

        # ---- System Diagnostics & Direct Fix Buttons Card ----
        diag_card = QFrame()
        diag_card.setObjectName("card")
        diag_outer = QVBoxLayout(diag_card)
        diag_outer.setContentsMargins(16, 14, 16, 14)
        diag_outer.setSpacing(8)

        d_head = QHBoxLayout()
        d_title = QLabel("System Health & One-Click Fixes")
        d_title.setObjectName("sectionTitle")
        d_head.addWidget(d_title, 1)

        wifi_btn = QPushButton("Wi-Fi Settings")
        wifi_btn.clicked.connect(lambda: diagnostics.open_windows_setting("wifi"))
        prn_btn = QPushButton("Printers")
        prn_btn.clicked.connect(lambda: diagnostics.open_windows_setting("printers"))
        recheck_btn = QPushButton("↻ Recheck")
        recheck_btn.clicked.connect(self.run_diagnostics_async)
        d_head.addWidget(wifi_btn)
        d_head.addWidget(prn_btn)
        d_head.addWidget(recheck_btn)
        diag_outer.addLayout(d_head)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setMinimumHeight(210)
        self.diag_container = QWidget()
        self.diag_container.setStyleSheet("background: transparent;")
        self.diag_layout = QVBoxLayout(self.diag_container)
        self.diag_layout.setContentsMargins(0, 2, 0, 2)
        self.diag_layout.setSpacing(7)
        scroll.setWidget(self.diag_container)
        diag_outer.addWidget(scroll)

        outer.addWidget(diag_card, 1)

        # Footer note
        foot = QLabel("Tip: For phones on Android/iOS, keep HTTPS mode selected & tap 'Advanced → Proceed' once on the first visit.")
        foot.setObjectName("muted")
        foot.setAlignment(Qt.AlignCenter)
        outer.addWidget(foot)

    # ---------- Server Controls ----------
    def toggle_sharing(self) -> None:
        if self.controller.running:
            self.controller.stop()
            self.force_show_qr = False
            self.start_btn.setText("▶  Start Sharing")
            self.start_btn.setObjectName("startBtn")
            self.start_btn.style().unpolish(self.start_btn)
            self.start_btn.style().polish(self.start_btn)
            self.status_pill.setText("● Stopped")
            self.status_pill.setObjectName("statusPillOff")
            self.status_pill.style().unpolish(self.status_pill)
            self.status_pill.style().polish(self.status_pill)
            self.mode_combo.setEnabled(True)
            self.open_btn.setEnabled(False)
            self.refresh_pairing_panel()
            return

        use_https = self.mode_combo.currentData() == "https"
        try:
            self.controller.start(https=use_https)
            self.force_show_qr = False
            self.start_btn.setText("■  Stop Sharing")
            self.start_btn.setObjectName("stopBtn")
            self.start_btn.style().unpolish(self.start_btn)
            self.start_btn.style().polish(self.start_btn)
            self.status_pill.setText("● Sharing Live")
            self.status_pill.setObjectName("statusPillOn")
            self.status_pill.style().unpolish(self.status_pill)
            self.status_pill.style().polish(self.status_pill)
            self.mode_combo.setEnabled(False)
            self.open_btn.setEnabled(True)
            self.refresh_pairing_panel()
        except Exception as e:
            QMessageBox.critical(self, "Could Not Start", str(e))

    def open_in_browser(self) -> None:
        if self.controller.running:
            snap = self.controller.get_pairing_snapshot()
            webbrowser.open(snap["base_url"])

    def copy_url(self) -> None:
        if not self.controller.running:
            return
        snap = self.controller.get_pairing_snapshot()
        QApplication.clipboard().setText(snap["base_url"])

    def rotate_code(self) -> None:
        self.controller.rotate_pairing()
        self.refresh_pairing_panel()

    def show_qr_manual(self) -> None:
        self.force_show_qr = True
        self.refresh_pairing_panel()

    def hide_qr_manual(self) -> None:
        self.force_show_qr = False
        self.refresh_pairing_panel()

    def disconnect_all(self) -> None:
        self.controller.disconnect_all_devices()
        self.force_show_qr = False
        self.refresh_pairing_panel()

    def refresh_pairing_panel(self) -> None:
        if not self.controller.running:
            self.pair_stack.setCurrentIndex(0)
            return

        snap = self.controller.get_pairing_snapshot()
        sessions = snap.get("sessions", [])
        connected = len(sessions) > 0

        # SMART AUTO-HIDE QR: hide QR as soon as a device connects; show again when 0 devices!
        if connected and not self.force_show_qr:
            self.pair_stack.setCurrentIndex(2)
            self.conn_heading.setText(f"✓ {len(sessions)} Device(s) Connected — QR Auto-Hidden")
            self.conn_url_hint.setText(f"Active URL: {snap['base_url']}   •   QR automatically reappears when all devices disconnect.")

            while self.devices_box.count():
                item = self.devices_box.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()

            for s in sessions[:5]:
                row = QFrame()
                row.setObjectName("deviceRow")
                rl = QHBoxLayout(row)
                rl.setContentsMargins(12, 8, 12, 8)
                lbl = QLabel(f"📱 {s['device']}  —  {s['ip']}")
                lbl.setFont(QFont("Segoe UI", 11, QFont.Bold))
                badge = QLabel("Authorized")
                badge.setStyleSheet("color: #34d399; font-weight: 700; font-size: 11px;")
                rl.addWidget(lbl, 1)
                rl.addWidget(badge)
                self.devices_box.addWidget(row)
        else:
            self.pair_stack.setCurrentIndex(1)
            self.hide_qr_btn.setVisible(connected)
            pin = snap.get("dynamic_pin") or "Custom"
            self.pin_value_lbl.setText(pin)
            self.url_value_lbl.setText(snap["base_url"])
            try:
                qr_img = diagnostics.generate_qr_image(snap["pairing_url"], box_size=7)
                pix = pil_to_qpixmap(qr_img).scaled(198, 198, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                self.qr_label.setPixmap(pix)
            except Exception as e:
                self.qr_label.setText(f"QR Error:\n{e}")

    # ---------- One-Click Initial Setup & Diagnostics ----------
    def run_initial_setup(self) -> None:
        msgs = []
        ok1, m1 = diagnostics.fix_firewall_rules(5050, 8443)
        msgs.append(f"Firewall: {m1}")
        diag = diagnostics.run_all_diagnostics(5050, 8443)
        wifi_bad = any(c["id"] == "wifi_profile" and c["status"] == "error" for c in diag["checks"])
        if wifi_bad:
            ok2, m2 = diagnostics.fix_wifi_private()
            msgs.append(f"Wi-Fi Profile: {m2}")
        else:
            msgs.append("Wi-Fi Profile: Already Private!")
        QMessageBox.information(self, "Initial Setup", "\n\n".join(msgs))
        QTimer.singleShot(1500, self.run_diagnostics_async)

    def run_diagnostics_async(self) -> None:
        def _worker() -> None:
            res = diagnostics.run_all_diagnostics(5050, 8443)
            self.sig_diagnostics_ready.emit(res)

        threading.Thread(target=_worker, daemon=True).start()

    def render_diagnostics(self, data: dict[str, Any]) -> None:
        self.last_diag = data
        while self.diag_layout.count():
            item = self.diag_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        color_map = {"ok": "#10b981", "warn": "#f59e0b", "error": "#f43f5e"}
        for check in data.get("checks", []):
            row = QFrame()
            row.setObjectName("diagRow")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(12, 9, 12, 9)
            rl.setSpacing(10)

            dot = QLabel("●")
            dot.setStyleSheet(f"color: {color_map.get(check['status'], '#94a3b8')}; font-size: 16px;")
            rl.addWidget(dot)

            txt = QVBoxLayout()
            txt.setSpacing(1)
            t = QLabel(check["title"])
            t.setFont(QFont("Segoe UI", 10, QFont.Bold))
            d = QLabel(check["detail"])
            d.setObjectName("muted")
            d.setWordWrap(True)
            txt.addWidget(t)
            txt.addWidget(d)
            rl.addLayout(txt, 1)

            fix_action = check.get("fix_action")
            open_target = check.get("open_target")
            if fix_action:
                btn = QPushButton(check.get("fix_label") or "Fix")
                btn.setObjectName("fixBtn")
                btn.clicked.connect(lambda _=False, a=fix_action: self._handle_diag_fix(a))
                rl.addWidget(btn)
            elif open_target:
                btn = QPushButton("Open")
                btn.clicked.connect(lambda _=False, t=open_target: diagnostics.open_windows_setting(t))
                rl.addWidget(btn)

            self.diag_layout.addWidget(row)

    def _handle_diag_fix(self, action: str) -> None:
        if action == "fix_firewall":
            ok, msg = diagnostics.fix_firewall_rules(5050, 8443)
        elif action == "fix_wifi_private":
            ok, msg = diagnostics.fix_wifi_private()
        elif action == "regen_cert":
            try:
                lan_server.ensure_self_signed_cert(lan_server.get_local_ips())
                ok, msg = True, "HTTPS certificate generated!"
            except Exception as e:
                ok, msg = False, str(e)
        elif action.startswith("open_"):
            ok, msg = diagnostics.open_windows_setting(action[5:])
        else:
            ok, msg = False, f"Unknown action: {action}"

        if not ok:
            QMessageBox.warning(self, "Action Notice", msg)
        elif action in {"fix_firewall", "fix_wifi_private"}:
            QMessageBox.information(self, "Setup Action", msg)
        QTimer.singleShot(1400, self.run_diagnostics_async)

    def on_reverse_offer(self, offer: dict[str, Any]) -> None:
        name = offer.get("sender_name") or offer.get("sender_ip") or "Peer Laptop"
        url = offer.get("url") or ""
        if not url:
            return
        reply = QMessageBox.question(
            self,
            "Reverse Remote Control Invite",
            f"'{name}' invited you to control their PC directly.\nOpen {url} in your browser?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            webbrowser.open(url)

    def closeEvent(self, event) -> None:
        if self.controller.running:
            self.controller.stop()
        event.accept()


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName("LANPulse")
    win = LANPulseDesktopApp()
    win.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
