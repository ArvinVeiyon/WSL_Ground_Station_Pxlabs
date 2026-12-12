#!/usr/bin/env python3
"""[PXLABS] Companion Wi-Fi — switch a companion WFB adapter between WFB and a Wi-Fi uplink
(2.4 GHz or 5 GHz ch36-64 [ch36-48 via region IN in internet mode]; never ch149-165 = WFB band).

Front end for tools/companion_wifi/pxlabs-companion-wifi (runs in WSL, talks to the companion's
/usr/local/sbin/pxlabs-wfb-wifi over SSH). Every mode change is a companion-side transaction:
WFB healthy (30 s) -> Wi-Fi associated (40 s) -> confirm from this PC (60 s) -> else automatic
rollback. WFB always has priority. Launch on Windows: Windows_files/companion-wifi.bat.
"""
import json
import os
import re
import subprocess
import sys

from PyQt5.QtCore import QProcess, QSettings, QTimer, Qt
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout,
    QHeaderView,
    QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QSpinBox, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

APP = "PXLABS Companion Wi-Fi"
VERSION = "1.4"
WSL_DISTRO = "Ubuntu-24.04"
WSL_USER = "pxlabs"
CLI_WSL = "/home/pxlabs/wfb/WSL_Ground_Station_Pxlabs/tools/companion_wifi/pxlabs-companion-wifi"
STYLE = """
QWidget { background:#141a24; color:#e6ebf5; font-size:10pt; }
QGroupBox { border:1px solid #33405a; border-radius:8px; margin-top:12px; padding:8px; background:#1d2533; }
QGroupBox::title { subcontrol-origin: margin; left:10px; color:#29b6f6; }
QPushButton { background:#26324a; border:1px solid #33405a; border-radius:6px; padding:5px 12px; }
QPushButton:hover { background:#2f3d5a; } QPushButton:disabled { color:#5c6880; }
QPushButton#primary { background:#0d47a1; border-color:#29b6f6; }
QPushButton#danger { background:#5a1d1d; border-color:#ff4d4f; }
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QTableWidget { background:#0f141c; border:1px solid #33405a;
  border-radius:4px; }
QHeaderView::section { background:#1d2533; color:#8b97ad; border:0; padding:4px; }
"""
GOOD, WARN, BAD, MUTED, ACCENT = "#2ecc71", "#f5a623", "#ff4d4f", "#8b97ad", "#29b6f6"
# fallback until the companion answers `config --json` (the companion is the authority)
CH5_CHOICES = ["36", "40", "44", "48", "52", "56", "60", "64", "100", "104", "108", "112", "116", "120", "124", "128"]
REGION_CHOICES = ["IN", "US", "none"]


def hint(text):
    lbl = QLabel(text)
    lbl.setWordWrap(True)
    lbl.setStyleSheet(f"color:{MUTED}; background:transparent")
    return lbl


def _netsh(*args):
    """Run netsh on Windows (no console window); '' elsewhere or on error."""
    if sys.platform != "win32":
        return ""
    try:
        r = subprocess.run(["netsh", "wlan", *args], capture_output=True, text=True, errors="replace", timeout=8,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        return r.stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def pc_wifi():
    """Wi-Fi network this PC is connected to: dict(ssid, band, channel, signal) or None."""
    best = None
    for block in re.split(r"\n\s*\n", _netsh("show", "interfaces")):
        f = {}
        for line in block.splitlines():
            m = re.match(r"\s*(SSID|Band|Channel|Signal|State)\s*:\s*(.*)$", line)
            if m:
                f[m.group(1).lower()] = m.group(2).strip()
        if f.get("state") == "connected" and f.get("ssid"):
            sig = int(re.sub(r"\D", "", f.get("signal", "0")) or 0)
            if best is None or sig > best["sig"]:
                best = {"ssid": f["ssid"], "band": f.get("band", "?"), "channel": f.get("channel", "?"),
                        "signal": f.get("signal", "?"), "sig": sig}
    return best


def pc_wifi_key(ssid):
    """Saved password of this PC's Wi-Fi profile (Windows returns it for the user's own profiles), or ''."""
    for line in _netsh("show", "profile", f"name={ssid}", "key=clear").splitlines():
        m = re.match(r"\s*Key Content\s*:\s*(.*)$", line)
        if m:
            return m.group(1).rstrip("\r")
    return ""


class PasswordDialog(QDialog):
    def __init__(self, parent, ssid, prefill=""):
        super().__init__(parent)
        self.setWindowTitle(APP)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"Wi-Fi password for '{ssid}':"))
        self.edit = QLineEdit(prefill)
        self.edit.setEchoMode(QLineEdit.Password)
        self.edit.setMinimumWidth(320)
        lay.addWidget(self.edit)
        show = QCheckBox("Show password")
        show.toggled.connect(lambda on: self.edit.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        lay.addWidget(show)
        if prefill:
            lay.addWidget(hint("Filled from this PC's saved Wi-Fi profile."))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def password(self):
        return self.edit.text()


def table(headers):
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.setEditTriggers(QTableWidget.NoEditTriggers)
    t.setSelectionBehavior(QTableWidget.SelectRows)
    t.setSelectionMode(QTableWidget.SingleSelection)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    return t


class Main(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP} {VERSION}")
        self.settings = QSettings("PXLABS", "CompanionWiFi")
        self.proc = None
        self.status = {}
        self.busy_buttons = []

        root = QWidget()
        lay = QVBoxLayout(root)

        # ── header ──
        top = QHBoxLayout()
        self.mode_lbl = QLabel("mode: …")
        f = QFont()
        f.setPointSize(14)
        f.setBold(True)
        self.mode_lbl.setFont(f)
        self.wfb_lbl = QLabel("WFB: …")
        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.clicked.connect(self.refresh)
        top.addWidget(self.mode_lbl)
        top.addSpacing(20)
        top.addWidget(self.wfb_lbl)
        top.addStretch()
        top.addWidget(self.refresh_btn)
        lay.addLayout(top)

        # ── connection ──
        conn = QGroupBox("Companion connection (SSH)")
        cl = QHBoxLayout(conn)
        self.host = QLineEdit(self.settings.value("host", "127.0.0.1"))
        self.port = QLineEdit(self.settings.value("port", "2222"))
        self.user = QLineEdit(self.settings.value("user", "roz"))
        self.port.setMaximumWidth(70)
        self.user.setMaximumWidth(90)
        for lbl, w in (("Host", self.host), ("Port", self.port), ("User", self.user)):
            cl.addWidget(QLabel(lbl))
            cl.addWidget(w)
        cl.addWidget(hint("WFB tunnel: 127.0.0.1:2222 · relay: 10.5.6.101:2222"))
        lay.addWidget(conn)

        mid = QHBoxLayout()
        # ── adapters + Wi-Fi state ──
        left = QVBoxLayout()
        ad = QGroupBox("WFB adapters on the companion")
        al = QVBoxLayout(ad)
        self.cards = table(["Adapter", "Role", "USB port", "Driver"])
        self.cards.setMinimumHeight(110)
        al.addWidget(self.cards)
        left.addWidget(ad)
        wf = QGroupBox("Wi-Fi uplink (internet mode)")
        wl = QFormLayout(wf)
        self.w = {}
        for k, name in (("wifi_state", "State"), ("wifi_ssid", "SSID"), ("wifi_ip", "IP"),
                        ("wifi_signal", "Signal"), ("wifi_freq", "Frequency"), ("default_route", "Default route")):
            self.w[k] = QLabel("-")
            self.w[k].setTextInteractionFlags(Qt.TextSelectableByMouse)
            wl.addRow(name, self.w[k])
        self.txn_lbl = QLabel("-")
        self.txn_lbl.setWordWrap(True)
        wl.addRow("Last change", self.txn_lbl)
        left.addWidget(wf)
        sg = QGroupBox("Networks seen by companion (scan: 2.4 GHz + 5 GHz ch36-64)")
        sl = QVBoxLayout(sg)
        self.scan_lbl = hint("no scan yet — shown live while connecting and in internet mode")
        sl.addWidget(self.scan_lbl)
        self.scan = table(["SSID", "Signal", "Channel"])
        self.scan.setMinimumHeight(120)
        sl.addWidget(self.scan)
        left.addWidget(sg)
        mid.addLayout(left, 3)

        # ── mode + networks ──
        right = QVBoxLayout()
        mg = QGroupBox("Mode")
        ml = QVBoxLayout(mg)
        row = QHBoxLayout()
        row.addWidget(QLabel("Wi-Fi adapter"))
        self.card_combo = QComboBox()
        row.addWidget(self.card_combo, 1)
        ml.addLayout(row)
        b = QHBoxLayout()
        self.internet_btn = QPushButton("Switch to INTERNET")
        self.internet_btn.setObjectName("primary")
        self.internet_btn.clicked.connect(lambda: self.change_mode("internet"))
        self.fullwfb_btn = QPushButton("Back to FULL WFB")
        self.fullwfb_btn.setObjectName("primary")
        self.fullwfb_btn.clicked.connect(lambda: self.change_mode("full-wfb"))
        b.addWidget(self.internet_btn)
        b.addWidget(self.fullwfb_btn)
        ml.addLayout(b)
        b2 = QHBoxLayout()
        self.dry_btn = QPushButton("Dry run")
        self.dry_btn.clicked.connect(self.dry_run)
        self.rollback_btn = QPushButton("Rollback")
        self.rollback_btn.setObjectName("danger")
        self.rollback_btn.clicked.connect(self.rollback)
        b2.addWidget(self.dry_btn)
        b2.addWidget(self.rollback_btn)
        ml.addLayout(b2)
        ml.addWidget(hint("Internet mode: the selected adapter becomes a Wi-Fi client on 2.4 GHz, 5 GHz ch36-64 "
                          "(DHCP; ch149-165 never - WFB band); the other "
                          "keeps all of WFB. WFB restarts (link drops ~10–20 s). WFB healthy 30 s → Wi-Fi 120 s (live scan in Output) → "
                          "this PC confirms within 60 s, otherwise the companion rolls back by itself."))
        right.addWidget(mg)

        ng = QGroupBox("Saved Wi-Fi networks (2.4 GHz, 5 GHz ch36-64, highest priority first)")
        nl = QVBoxLayout(ng)
        pcr = QHBoxLayout()
        self.pc_lbl = QLabel("This PC: …")
        self.pc_btn = QPushButton("Use this PC's network")
        self.pc_btn.setObjectName("primary")
        self.pc_btn.setToolTip("recommended: add the network this laptop is connected to (password from Windows)")
        self.pc_btn.clicked.connect(self.use_pc_network)
        pcr.addWidget(self.pc_lbl, 1)
        pcr.addWidget(self.pc_btn)
        nl.addLayout(pcr)
        self.nets = table(["SSID", "Priority", "Hidden", "Secured"])
        self.nets.setMinimumHeight(110)
        nl.addWidget(self.nets)
        form = QHBoxLayout()
        self.ssid = QLineEdit()
        self.ssid.setPlaceholderText("SSID")
        self.prio = QSpinBox()
        self.prio.setRange(0, 999)
        self.prio.setValue(10)
        self.prio.setToolTip("priority (higher = preferred)")
        self.hidden = QCheckBox("hidden")
        self.open_net = QCheckBox("open")
        form.addWidget(self.ssid, 2)
        form.addWidget(self.prio)
        form.addWidget(self.hidden)
        form.addWidget(self.open_net)
        nl.addLayout(form)
        nb = QHBoxLayout()
        self.add_btn = QPushButton("Add / update…")
        self.add_btn.clicked.connect(lambda: self.net_add())
        self.rm_btn = QPushButton("Remove selected")
        self.rm_btn.clicked.connect(self.net_remove)
        nb.addWidget(self.add_btn)
        nb.addWidget(self.rm_btn)
        nl.addLayout(nb)
        right.addWidget(ng)

        # ── uplink settings (companion /etc/pxlabs/wfb-wifi.conf via `config set`) ──
        cg = QGroupBox("Uplink settings (on the companion)")
        cl = QVBoxLayout(cg)
        r1 = QHBoxLayout()
        r1.addWidget(QLabel("Region in internet mode"))
        self.region_combo = QComboBox()
        self.region_combo.addItems(REGION_CHOICES)
        self.region_combo.setToolTip("IN enables 5 GHz ch36-48 (WFB's region BO disables them). Applied only in "
                                     "internet mode, after WFB is up; full WFB / rollback restores WFB's region.\n"
                                     "none = keep WFB's region.")
        r1.addWidget(self.region_combo)
        self.band24 = QCheckBox("2.4 GHz")
        self.band24.setToolTip("WFB adapters on Terra cannot receive 2.4 GHz (hardware) — usually leave off")
        r1.addWidget(self.band24)
        r1.addStretch()
        cl.addLayout(r1)
        cl.addWidget(QLabel("5 GHz channels allowed (ch149-165 = WFB band, never):"))
        grid = QGridLayout()
        self.ch5_boxes = {}
        for i, ch in enumerate(CH5_CHOICES):
            cb = QCheckBox(ch)
            self.ch5_boxes[ch] = cb
            grid.addWidget(cb, i // 8, i % 8)
        cl.addLayout(grid)
        self.cfg_lbl = QLabel("…")
        self.cfg_lbl.setWordWrap(True)
        self.cfg_lbl.setStyleSheet(f"color:{MUTED}")
        cl.addWidget(self.cfg_lbl)
        cb2 = QHBoxLayout()
        self.cfg_reload_btn = QPushButton("Reload")
        self.cfg_reload_btn.clicked.connect(lambda: self.load_config(quiet=False))
        self.cfg_apply_btn = QPushButton("Apply settings")
        self.cfg_apply_btn.setObjectName("primary")
        self.cfg_apply_btn.clicked.connect(self.apply_config)
        cb2.addWidget(self.cfg_reload_btn)
        cb2.addStretch()
        cb2.addWidget(self.cfg_apply_btn)
        cl.addLayout(cb2)
        cl.addWidget(hint("In internet mode the change is applied live to the Wi-Fi adapter only (WFB keeps running); "
                          "if Wi-Fi does not reconnect within 120 s the companion restores the previous settings."))
        right.addWidget(cg)
        mid.addLayout(right, 4)
        lay.addLayout(mid)

        # ── log ──
        lg = QGroupBox("Output")
        ll = QVBoxLayout(lg)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setFont(QFont("Consolas", 9))
        ll.addWidget(self.log)
        lb = QHBoxLayout()
        clog = QPushButton("Companion log")
        clog.clicked.connect(lambda: self.run_cli(["log", "-n", "40"], "Companion log"))
        clr = QPushButton("Clear")
        clr.clicked.connect(self.log.clear)
        lb.addWidget(clog)
        lb.addStretch()
        lb.addWidget(clr)
        ll.addLayout(lb)
        lay.addWidget(lg, 1)

        self.busy_buttons = [self.refresh_btn, self.internet_btn, self.fullwfb_btn, self.dry_btn,
                             self.rollback_btn, self.add_btn, self.rm_btn, self.pc_btn, clog,
                             self.cfg_reload_btn, self.cfg_apply_btn]
        self.config = {}
        self.pc = None
        self.setCentralWidget(root)
        self.resize(1100, 940)
        self.timer = QTimer(self)
        self.timer.timeout.connect(lambda: self.proc is None and self.refresh(quiet=True))
        self.timer.start(15000)
        QTimer.singleShot(200, self.refresh)
        QTimer.singleShot(400, self.update_pc_wifi)

    # ── CLI plumbing ──
    def conn_args(self):
        for k, w in (("host", self.host), ("port", self.port), ("user", self.user)):
            self.settings.setValue(k, w.text().strip())
        return ["--host", self.host.text().strip(), "--port", self.port.text().strip(),
                "--user", self.user.text().strip()]

    def command(self, args):
        full = self.conn_args() + args
        if sys.platform == "win32":
            return "wsl.exe", ["-d", WSL_DISTRO, "-u", WSL_USER, "--", CLI_WSL] + full
        return sys.executable, [os.path.join(os.path.dirname(os.path.abspath(__file__)), "pxlabs-companion-wifi")] + full

    def say(self, text, color=None):
        if color:
            self.log.appendHtml(f'<span style="color:{color}">{text}</span>')
        else:
            self.log.appendPlainText(text)
        self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())

    def set_busy(self, busy):
        for b in self.busy_buttons:
            b.setEnabled(not busy)
        if not busy:
            self.update_buttons()

    def run_cli(self, args, title, stdin=None, after=None, quiet=False, capture=False):
        if self.proc is not None:
            return
        prog, pargs = self.command(args)
        if not quiet:
            self.say(f"▶ {title}", ACCENT)
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        buf = []

        def read():
            data = bytes(self.proc.readAllStandardOutput()).decode(errors="replace")
            buf.append(data)
            if not capture and not quiet:
                for line in data.rstrip("\n").splitlines():
                    self.say(line)

        def finished(code, _status):
            read()
            self.proc = None
            self.set_busy(False)
            out = "".join(buf)
            if not quiet and not capture:
                self.say(f"■ {title}: {'OK' if code == 0 else f'exit {code}'}", GOOD if code == 0 else BAD)
            if capture and not quiet:
                if code == 0:
                    self.say(f"■ {title}: OK", GOOD)
                else:
                    self.say(f"■ {title}: {out.strip() or f'exit {code}'}", BAD)
            if after:
                after(code, out)

        self.proc.readyReadStandardOutput.connect(read)
        self.proc.finished.connect(finished)
        self.set_busy(True)
        self.proc.start(prog, pargs)
        if stdin is not None:
            self.proc.write(stdin.encode())
            self.proc.closeWriteChannel()

    # ── status ──
    def update_pc_wifi(self):
        self.pc = pc_wifi()
        if not self.pc:
            self.pc_lbl.setText("This PC: not on Wi-Fi")
            self.pc_lbl.setStyleSheet(f"color:{MUTED}")
            self.pc_btn.setEnabled(False)
            return
        ok = self.pc_channel_ok()
        self.pc_lbl.setText(f"This PC: {self.pc['ssid']} · {self.pc['band']} ch{self.pc['channel']} · "
                            f"{self.pc['signal']}" + ("" if ok else "  (channel not usable by companion: "
                                                      "needs 2.4 GHz, 5 GHz ch36-64)"))
        self.pc_lbl.setStyleSheet(f"color:{GOOD if ok else WARN}")
        if not self.ssid.text():
            self.ssid.setPlaceholderText(f"SSID (recommended: {self.pc['ssid']})")

    def pc_channel_ok(self):
        try:
            ch = int(re.sub(r"\D", "", self.pc["channel"]))
        except (ValueError, TypeError):
            return False
        eff = self.config.get("effective_channels")
        if eff:
            return str(ch) in eff
        return 1 <= ch <= 13 or 36 <= ch <= 64

    def use_pc_network(self):
        self.update_pc_wifi()
        if not self.pc:
            QMessageBox.information(self, APP, "This PC is not connected to a Wi-Fi network.")
            return
        if not self.pc_channel_ok() and QMessageBox.question(
                self, APP, f"This PC is on '{self.pc['ssid']}' ({self.pc['band']} ch{self.pc['channel']}). The "
                "companion only joins 2.4 GHz or 5 GHz channels 36-64 (never 149-165, the WFB band).\n\n"
                "Add it anyway (it connects only if the router uses an allowed channel)?") != QMessageBox.Yes:
            return
        self.ssid.setText(self.pc["ssid"])
        self.open_net.setChecked(False)
        self.hidden.setChecked(False)
        self.net_add(prefill=pc_wifi_key(self.pc["ssid"]))

    def refresh(self, quiet=False):
        if not quiet:
            QTimer.singleShot(0, self.update_pc_wifi)

        def got(code, out):
            if code != 0:
                self.wfb_lbl.setText("companion unreachable")
                self.wfb_lbl.setStyleSheet(f"color:{BAD}")
                return
            try:
                self.status = json.loads(out.strip().splitlines()[-1])
            except (ValueError, IndexError):
                self.say(f"bad status output: {out.strip()[:200]}", BAD)
                return
            self.show_status()
            after = self.show_nets
            if not quiet or not self.config:
                def after(c, o):
                    self.show_nets(c, o)
                    self.load_config()
            self.run_cli(["net", "list"], "Networks", quiet=True, capture=True, after=after)
        self.run_cli(["status", "--json"], "Status", quiet=quiet, capture=True, after=got)

    # ── uplink settings ──
    def load_config(self, quiet=True):
        def got(code, out):
            try:
                d = json.loads(out.strip().splitlines()[-1])
            except (ValueError, IndexError):
                self.cfg_lbl.setText(f"could not read settings: {out.strip()[:160]}")
                self.cfg_lbl.setStyleSheet(f"color:{BAD}")
                return
            if not d.get("ok"):
                self.cfg_lbl.setText(d.get("error", "error"))
                self.cfg_lbl.setStyleSheet(f"color:{BAD}")
                return
            self.show_config(d)
        self.run_cli(["config", "--json"], "Uplink settings", quiet=quiet, capture=True, after=got)

    def show_config(self, d):
        self.config = d
        self.region_combo.setCurrentText(d.get("region_internet", "none"))
        self.band24.setChecked(d.get("band24") == "on")
        allowed = set(d.get("ch5", []))
        for ch, cb in self.ch5_boxes.items():
            cb.setChecked(ch in allowed)
            cb.setEnabled(ch in d.get("ch5_choices", CH5_CHOICES))
        self.cfg_lbl.setText(f"WFB ch{d.get('wfb_channel')} ({d.get('wfb_freq')} MHz, region {d.get('region_wfb')}) · "
                             f"region now {d.get('region_now')} · guard {d.get('guard_mhz')} MHz · "
                             f"Wi-Fi may use: {' '.join(d.get('effective_channels', [])) or '(none)'}")
        self.cfg_lbl.setStyleSheet(f"color:{MUTED}")
        self.update_pc_wifi()

    def apply_config(self):
        if not self.config:
            self.load_config(quiet=False)
            return
        want = {
            "region": self.region_combo.currentText(),
            "band24": "on" if self.band24.isChecked() else "off",
            "ch5": [ch for ch, cb in self.ch5_boxes.items() if cb.isChecked()],
        }
        have = {"region": self.config.get("region_internet"), "band24": self.config.get("band24"),
                "ch5": self.config.get("ch5", [])}
        steps = [k for k in ("region", "band24", "ch5") if want[k] != have[k]]
        if not steps:
            self.say("Uplink settings: nothing changed", MUTED)
            return
        if not want["ch5"] and want["band24"] == "off":
            QMessageBox.warning(self, APP, "Select at least one 5 GHz channel or enable 2.4 GHz.")
            return
        live = self.status.get("mode", "").startswith("internet")
        if live and QMessageBox.question(
                self, APP, "The companion is in INTERNET mode. The Wi-Fi adapter will reconnect with the new "
                "settings (WFB is not restarted). If Wi-Fi does not come back within 120 s the previous settings "
                "are restored.\n\nApply now?") != QMessageBox.Yes:
            return

        def run(i):
            if i >= len(steps):
                self.load_config(quiet=True)
                return
            k = steps[i]
            val = want[k] if isinstance(want[k], list) else [want[k]]

            def done(code, out):
                if code != 0:
                    self.load_config(quiet=True)
                    return
                run(i + 1)
            self.run_cli(["config", "set", k] + val, f"Set {k} = {' '.join(val)}", after=done)
        run(0)

    def show_status(self):
        s = self.status
        mode = s.get("mode", "?")
        if mode.startswith("internet"):
            self.mode_lbl.setText(f"INTERNET  ({mode.split()[1] if ' ' in mode else ''})")
            self.mode_lbl.setStyleSheet(f"color:{WARN}")
        else:
            self.mode_lbl.setText("FULL WFB")
            self.mode_lbl.setStyleSheet(f"color:{GOOD}")
        active = s.get("wfb_unit") == "active"
        self.wfb_lbl.setText(f"WFB {s.get('wfb_unit')} on: {s.get('wfb_nics')}")
        self.wfb_lbl.setStyleSheet(f"color:{GOOD if active else BAD}")
        cards = s.get("_cards", [])
        self.cards.setRowCount(len(cards))
        cur = self.card_combo.currentText()
        self.card_combo.clear()
        for i, c in enumerate(cards):
            for j, k in enumerate(("card", "role", "usb_port", "driver")):
                it = QTableWidgetItem(c.get(k, ""))
                if k == "role":
                    it.setForeground(Qt.green if c.get(k) == "wfb" else Qt.yellow if c.get(k) == "wifi" else Qt.red)
                self.cards.setItem(i, j, it)
            if c.get("role") != "absent":
                self.card_combo.addItem(c.get("card"))
        if cur:
            idx = self.card_combo.findText(cur)
            if idx >= 0:
                self.card_combo.setCurrentIndex(idx)
        elif self.card_combo.count() > 1:
            self.card_combo.setCurrentIndex(1)        # default: second adapter
        for k, lbl in self.w.items():
            lbl.setText(s.get(k) or "-")
        self.show_scan(s.get("_scan", []), s.get("scan_time"))
        st = s.get("txn_STATE")
        if st:
            col = GOOD if st == "committed" else BAD if "roll" in st or st == "failed" else WARN
            self.txn_lbl.setText(f"{s.get('txn_TARGET')} {s.get('txn_CARD', '')} → {st}: {s.get('txn_MSG')}")
            self.txn_lbl.setStyleSheet(f"color:{col}")
        self.update_buttons()

    def show_scan(self, scan, when=None):
        saved = {self.nets.item(i, 0).text() for i in range(self.nets.rowCount()) if self.nets.item(i, 0)}
        self.scan.setRowCount(len(scan))
        for i, n in enumerate(scan):
            fq = n.get("freq", "")
            f = int(fq) if fq.isdigit() else 0
            ch = str((f - 2407) // 5) if 0 < f < 3000 else str((f - 5000) // 5) if f > 5000 else fq
            for j, v in enumerate((n.get("ssid", ""), f"{n.get('signal', '')} dBm", ch)):
                it = QTableWidgetItem(v)
                if n.get("ssid") in saved:
                    it.setForeground(Qt.green)
                self.scan.setItem(i, j, it)
        if when:
            self.scan_lbl.setText(f"{len(scan)} network(s), scan {when}" + ("" if scan else " — card hears nothing"))

    def show_nets(self, code, out):
        rows = []
        for line in out.splitlines():
            if not line.startswith("net "):
                continue
            head, _, ssid = line.partition(" ssid=")
            kv = dict(f.split("=", 1) for f in head.split()[1:] if "=" in f)
            rows.append((ssid, kv.get("prio", ""), kv.get("hidden", ""), kv.get("secured", "")))
        self.nets.setRowCount(len(rows))
        for i, r in enumerate(rows):
            for j, v in enumerate(r):
                self.nets.setItem(i, j, QTableWidgetItem("yes" if (j == 2 and v == "1") else
                                                         "no" if (j == 2 and v == "0") else v))
        self.update_buttons()

    def update_buttons(self):
        if self.proc is not None:
            return
        mode = self.status.get("mode", "")
        internet = mode.startswith("internet")
        self.internet_btn.setEnabled(not internet and self.nets.rowCount() > 0 and self.card_combo.count() > 1)
        self.fullwfb_btn.setEnabled(internet)
        self.card_combo.setEnabled(not internet)
        self.internet_btn.setToolTip("" if self.nets.rowCount() else "add a Wi-Fi network first")

    # ── actions ──
    def mode_args(self, target):
        return ["mode", target] + (["--card", self.card_combo.currentText()] if target == "internet" else [])

    def dry_run(self):
        internet = not self.status.get("mode", "").startswith("internet")
        target = "internet" if internet else "full-wfb"
        self.run_cli(self.mode_args(target) + ["--dry-run"], f"Dry run: {target}")

    def change_mode(self, target):
        card = self.card_combo.currentText()
        what = (f"Switch to INTERNET mode?\n\nAdapter {card} becomes a 2.4 GHz Wi-Fi client.\n"
                f"WFB continues on the other adapter." if target == "internet" else
                "Switch back to FULL WFB mode?\n\nThe Wi-Fi uplink stops and all adapters return to WFB.")
        what += ("\n\nWFB restarts — the link drops for ~10–20 s. If anything fails or this PC cannot confirm "
                 "within 60 s, the companion rolls back automatically.")
        if QMessageBox.question(self, APP, what) != QMessageBox.Yes:
            return
        self.run_cli(self.mode_args(target) + ["-y"], f"Mode → {target}", after=lambda c, o: self.refresh(quiet=True))

    def rollback(self):
        if QMessageBox.question(self, APP, "Return the companion to its last committed state?\n"
                                "(WFB restarts — link drops briefly)") != QMessageBox.Yes:
            return
        self.run_cli(["rollback"], "Rollback", after=lambda c, o: self.refresh(quiet=True))

    def net_add(self, prefill=""):
        ssid = self.ssid.text()
        if not ssid.strip():
            QMessageBox.warning(self, APP, "Enter the SSID first.")
            return
        args = ["net", "add", "--ssid", ssid, "--priority", str(self.prio.value())]
        if self.hidden.isChecked():
            args.append("--hidden")
        stdin = None
        if self.open_net.isChecked():
            args.append("--open")
        else:
            if not (isinstance(prefill, str) and prefill):
                prefill = pc_wifi_key(ssid)          # this PC's saved profile for the typed SSID, if any
            dlg = PasswordDialog(self, ssid, prefill)
            if dlg.exec_() != QDialog.Accepted:
                return
            pw = dlg.password()
            if not 8 <= len(pw) <= 63:
                QMessageBox.warning(self, APP, "WPA password must be 8–63 characters.")
                return
            args.append("--password-stdin")
            stdin = pw + "\n"
        self.run_cli(args, f"Add network {ssid}", stdin=stdin, after=lambda c, o: self.refresh(quiet=True))

    def net_remove(self):
        r = self.nets.currentRow()
        if r < 0:
            QMessageBox.information(self, APP, "Select a network in the list first.")
            return
        ssid = self.nets.item(r, 0).text()
        if QMessageBox.question(self, APP, f"Remove saved network '{ssid}'?") != QMessageBox.Yes:
            return
        self.run_cli(["net", "remove", "--ssid", ssid], f"Remove network {ssid}",
                     after=lambda c, o: self.refresh(quiet=True))

    def closeEvent(self, e):
        if self.proc is not None and QMessageBox.question(
                self, APP, "An operation is still running. The companion finishes or rolls back on its own.\n"
                "Close anyway?") != QMessageBox.Yes:
            e.ignore()
            return
        e.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLE)
    w = Main()
    w.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
