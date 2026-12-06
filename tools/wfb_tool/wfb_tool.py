#!/usr/bin/env python3
"""[PXLABS] WFB Tool — debug and configuration for the WSL WFB-NG ground station (Windows window).

Tabs: Link (live :8103 statistics) · Adapters (whitelisted USB → WSL, standalone card) ·
G-Control (Relay / Direct connection profile) · Diagnostics (WSL journal, iw, dmesg, units).
Cluster mode is never changed. Launch: Windows_files/wfb-tool.bat. Manual: system_wsl_gs.md §7.10.
"""
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt5.QtCore import QSettings, QThread, QTimer, Qt, pyqtSignal  # noqa: E402
from PyQt5.QtGui import QFont  # noqa: E402
from PyQt5.QtWidgets import (  # noqa: E402
    QApplication, QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
    QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QSplitter, QTableWidget, QTableWidgetItem, QTabWidget,
    QVBoxLayout, QWidget,
)

import wfb_core as core  # noqa: E402

APP = "PXLABS WFB Tool"
VERSION = "1.0"
STYLE = """
QWidget { background:#141a24; color:#e6ebf5; font-size:10pt; }
QGroupBox { border:1px solid #33405a; border-radius:8px; margin-top:12px; padding:8px; background:#1d2533; }
QGroupBox::title { subcontrol-origin: margin; left:10px; color:#29b6f6; }
QPushButton { background:#26324a; border:1px solid #33405a; border-radius:6px; padding:5px 12px; }
QPushButton:hover { background:#2f3d5a; } QPushButton:disabled { color:#5c6880; }
QPushButton#primary { background:#0d47a1; border-color:#29b6f6; }
QLineEdit, QComboBox, QListWidget, QPlainTextEdit, QTableWidget { background:#0f141c; border:1px solid #33405a;
  border-radius:4px; }
QHeaderView::section { background:#1d2533; color:#8b97ad; border:0; padding:4px; }
QTabBar::tab { background:#1d2533; padding:6px 16px; border-top-left-radius:6px; border-top-right-radius:6px; }
QTabBar::tab:selected { background:#0d47a1; }
"""
GOOD, WARN, BAD, MUTED = "#2ecc71", "#f5a623", "#ff4d4f", "#8b97ad"


def hint(text):
    lbl = QLabel(text)
    lbl.setWordWrap(True)
    lbl.setStyleSheet(f"color:{MUTED}; background:transparent")
    return lbl


class Worker(QThread):
    done = pyqtSignal(bool, object)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.done.emit(True, self.fn())
        except Exception as e:                        # never crash the window
            self.done.emit(False, f"{e}" or traceback.format_exc().splitlines()[-1])


class StatsReader(QThread):
    row = pyqtSignal(dict)
    settings = pyqtSignal(dict)
    state = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self._run = True

    def run(self):
        while self._run:
            try:
                self.state.emit("connected")
                core.stats_stream(self.row.emit, self.settings.emit, stop=lambda: not self._run)
                self.state.emit("closed by WFB (restart?)")
            except OSError as e:
                self.state.emit(f"no WFB API on 127.0.0.1:8103 ({e.__class__.__name__})")
            for _ in range(20):                       # retry every 2 s
                if not self._run:
                    return
                time.sleep(0.1)

    def stop(self):
        self._run = False
        self.wait(3000)


class Tool(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP} {VERSION}")
        self.cfg = QSettings("PXLABS", "WfbTool")
        self.workers = []
        self.rows = {}
        self.tabs = QTabWidget()
        self.tabs.addTab(self._link_tab(), "Link")
        self.tabs.addTab(self._adapter_tab(), "Adapters")
        self.tabs.addTab(self._gcontrol_tab(), "G-Control")
        self.tabs.addTab(self._diag_tab(), "Diagnostics")
        split = QSplitter(Qt.Vertical)
        split.addWidget(self.tabs)
        self.log = QPlainTextEdit(readOnly=True)
        self.log.setMaximumBlockCount(2000)
        split.addWidget(self.log)
        split.setSizes([620, 110])
        self.setCentralWidget(split)
        self.resize(980, 760)
        self.reader = StatsReader()
        self.reader.row.connect(self.on_row)
        self.reader.settings.connect(self.on_settings)
        self.reader.state.connect(lambda s: (self.api_state.setText(s), self.say(f"stats: {s}")))
        self.reader.start()
        self.age = QTimer(self, interval=1000, timeout=self.mark_stale)
        self.age.start()
        self.say(f"{APP} {VERSION} — cluster mode is never changed by this tool")
        QTimer.singleShot(0, self.refresh)
        QTimer.singleShot(0, self.gc_read)

    # ── helpers ──
    def say(self, text, color=None):
        line = time.strftime("%H:%M:%S ") + text
        self.log.appendHtml(f"<span style='color:{color}'>{line}</span>" if color else line.replace("<", "&lt;"))

    def run(self, title, fn, after=None, buttons=()):
        for b in buttons:
            b.setEnabled(False)
        self.say(f"── {title}")
        w = Worker(fn)

        def finished(ok, res):
            for b in buttons:
                b.setEnabled(True)
            self.workers.remove(w)
            if hasattr(self, "b_attach"):
                self.usb_buttons()
            if ok:
                if isinstance(res, str) and res:
                    self.say(f"OK {title}: {res}", GOOD)
            else:
                self.say(f"FAILED {title}: {res}", BAD)
                QMessageBox.warning(self, title, str(res))
            if after:
                after(ok, res)
        w.done.connect(finished)
        self.workers.append(w)
        w.start()

    def confirm(self, title, text):
        return QMessageBox.question(self, title, text, QMessageBox.Yes | QMessageBox.No,
                                    QMessageBox.No) == QMessageBox.Yes

    # ── Link (debug) ──
    COLS = ("Stream", "pkt/s", "out/s", "lost/s", "dec err/s", "FEC rec/s", "bad/s", "RSSI", "SNR", "ants", "updated")

    def _link_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        top = QHBoxLayout()
        self.api_state = QLabel("—")
        self.link_cards = QLabel("cards: —")
        self.link_verdict = QLabel("—")
        self.link_verdict.setFont(QFont("Segoe UI", 12, QFont.Bold))
        top.addWidget(self.link_verdict, 1)
        top.addWidget(self.link_cards)
        top.addWidget(QLabel("  API:"))
        top.addWidget(self.api_state)
        lay.addLayout(top)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        lay.addWidget(self.table, 1)
        lay.addWidget(hint("Live from the wfb-ng API 127.0.0.1:8103, per second. rx pkt/s > 0 with out/s > 0 = vehicle "
                           "heard and decrypted. pkt/s > 0 but out/s 0 and dec err > 0 = key mismatch. tx rows: pkt/s = "
                           "injected, out/s = incoming from G-Control, lost/s = dropped. A card that stays at 0 rx "
                           "while the vehicle transmits = deaf card (system_wsl_gs.md §11.23)."))
        return w

    def on_settings(self, msg):
        self.link_cards.setText(f"cards: {' '.join(msg.get('wlans') or []) or '—'}"
                                f"{'  (CLUSTER)' if msg.get('is_cluster') else ''}")

    def on_row(self, r):
        r["t"] = time.time()
        rid = r["id"]
        if rid not in self.rows:
            self.table.insertRow(self.table.rowCount())
        self.rows[rid] = r
        i = list(self.rows).index(rid)
        vals = (rid, r["pkts"], r["out"], r["lost"], r["dec_err"], r["fec_rec"], r["bad"],
                "—" if r["rssi"] is None else r["rssi"], "—" if r["snr"] is None else r["snr"], r["ants"],
                time.strftime("%H:%M:%S"))
        for c, v in enumerate(vals):
            it = QTableWidgetItem(str(v))
            if c == 0 and r["kind"] == "rx":
                it.setForeground(Qt.green if r["out"] else Qt.yellow if r["pkts"] else Qt.red)
            if c == 4 and r["dec_err"]:
                it.setForeground(Qt.red)
            self.table.setItem(i, c, it)
        self.update_verdict()

    def update_verdict(self):
        rx = [r for r in self.rows.values() if r["kind"] == "rx" and time.time() - r["t"] < 3]
        if not rx:
            txt, col = "no statistics", MUTED
        elif any(r["out"] for r in rx):
            n = sum(1 for r in rx if r["out"])
            txt, col = f"LINK UP — {n}/{len(rx)} rx streams decoding", GOOD
        elif any(r["dec_err"] for r in rx):
            txt, col = "RF heard but cannot decrypt — check gs.key / drone.key pair", BAD
        elif any(r["pkts"] for r in rx):
            txt, col = "packets heard, nothing out yet", WARN
        else:
            txt, col = "NO RX — vehicle off, wrong channel, or deaf card", BAD
        self.link_verdict.setText(txt)
        self.link_verdict.setStyleSheet(f"color:{col}")

    def mark_stale(self):
        if self.rows:
            self.update_verdict()

    # ── Adapters ──
    def _adapter_tab(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        usb = QGroupBox("USB Wi-Fi adapters on this laptop (Windows → WSL)")
        ul = QVBoxLayout(usb)
        wl = QHBoxLayout()
        wl.addWidget(QLabel("Whitelist (VID:PID)"))
        self.white = QLineEdit(self.cfg.value("whitelist", ", ".join(core.DEFAULT_WHITELIST)))
        self.white.editingFinished.connect(self.white_changed)
        wl.addWidget(self.white, 1)
        ul.addLayout(wl)
        self.usb = QListWidget()
        self.usb.setMaximumHeight(140)
        self.usb.currentItemChanged.connect(lambda *_: self.usb_buttons())
        ul.addWidget(self.usb)
        ub = QHBoxLayout()
        self.b_refresh = QPushButton("Refresh", clicked=self.refresh)
        self.b_attach = QPushButton("Attach to WSL", clicked=lambda: self.usb_action("attach"))
        self.b_attach.setObjectName("primary")
        self.b_detach = QPushButton("Detach", clicked=lambda: self.usb_action("detach"))
        self.b_bind = QPushButton("Share (admin, once)", clicked=lambda: self.usb_action("bind"))
        for b in (self.b_refresh, self.b_attach, self.b_detach, self.b_bind):
            ub.addWidget(b)
        ul.addLayout(ub)
        ul.addWidget(hint("Only whitelisted adapters can be attached; every other adapter stays on Windows. "
                          "0bda:8812 = RTL8812AU (AWUS036ACH), the only wfb-ng driver built for this WSL kernel and the "
                          "ID the 'PXLABS Alfa auto-attach' task uses. Share = one-time admin step per adapter "
                          "(UAC prompt); replug once afterwards if the first attach fails."))
        lay.addWidget(usb)

        wsl = QGroupBox("WSL standalone WFB (cluster mode is never changed)")
        wf = QFormLayout(wsl)
        self.mode = QLabel("—")
        wf.addRow("Mode", self.mode)
        self.info = QLabel("—")
        self.info.setWordWrap(True)
        wf.addRow("Link", self.info)
        self.card = QComboBox()
        wf.addRow("Card for standalone", self.card)
        wb = QHBoxLayout()
        self.b_apply = QPushButton("Apply card + restart standalone", clicked=self.apply)
        self.b_apply.setObjectName("primary")
        self.b_restart = QPushButton("Restart standalone", clicked=self.restart)
        wb.addWidget(self.b_apply)
        wb.addWidget(self.b_restart)
        wf.addRow(wb)
        self.warn = QLabel("")
        self.warn.setWordWrap(True)
        self.warn.setStyleSheet(f"color:{WARN}")
        wf.addRow(self.warn)
        wf.addRow(hint("All PXLABS vehicles share one WFB keypair and channel, so another rover only needs its adapter. "
                       "Auto = every wfb-ng card in WSL. Stored in /etc/pxlabs/wfb-standalone.env, read only by "
                       "wifibroadcast@gs. Apply / Restart are refused while cluster mode runs."))
        lay.addWidget(wsl)
        lay.addStretch(1)
        self.buttons = (self.b_refresh, self.b_attach, self.b_detach, self.b_bind, self.b_apply, self.b_restart)
        return page

    def whitelist(self):
        return core.parse_whitelist(self.white.text())

    def white_changed(self):
        self.cfg.setValue("whitelist", ", ".join(self.whitelist()))
        self.refresh()

    def refresh(self):
        white = self.whitelist()

        def fn():
            out = {}
            try:
                out["usb"] = core.usb_devices()
            except Exception as e:
                out["usb_err"] = str(e)
            try:
                out["wsl"] = core.wsl_status()
            except Exception as e:
                out["wsl_err"] = str(e)
            return out

        def after(ok, res):
            if not ok:
                return
            for k in ("usb_err", "wsl_err"):
                if k in res:
                    self.say(f"{'usbipd' if k == 'usb_err' else 'WSL'}: {res[k]}", BAD)
            self.usb.clear()
            for d in res.get("usb", []):
                wifi = any(t in d["desc"].lower() for t in ("wireless", "802.11", "wlan", "wi-fi"))
                if not wifi and d["vidpid"] not in white:
                    continue                          # keyboards, cameras … not shown
                allowed = d["vidpid"] in white
                state = "attached to WSL" if d["attached"] else "shared" if d["shared"] else "Windows only"
                self.usb.addItem(f"{d['busid']}   {d['vidpid']}   {d['desc']}   — {state}"
                                 + ("" if allowed else "   (not whitelisted)"))
                it = self.usb.item(self.usb.count() - 1)
                it.setData(Qt.UserRole, d["busid"])
                it.setData(Qt.UserRole + 1, d)
                if not allowed:
                    it.setFlags(it.flags() & ~Qt.ItemIsEnabled)
            self.usb_buttons()
            self.card.clear()
            self.card.addItem("Auto (every wfb-ng card)", "auto")
            st = res.get("wsl")
            if not st:
                self.mode.setText("WSL helper not reachable — see log")
                self.info.setText("—")
                self.warn.setText("")
                return
            cl = st.get("cluster_active")
            self.mode.setText({"cluster": "CLUSTER (not changed by this tool)", "standalone": "standalone",
                               "stopped": "stopped"}.get(st.get("mode"), "?"))
            sel = st.get("selection")
            self.info.setText(f"ch {st.get('channel')} · key {st.get('key_fp') or '?'} · running on "
                              f"{' '.join(st.get('running_wlans') or []) or '—'} · selection "
                              f"{sel if isinstance(sel, str) else ' '.join(sel)}")
            for c in st.get("cards", []):
                if c.get("wfb"):
                    self.card.addItem(f"{c['name']}  {c['mac']}  {c['usb_id']}  ({c['state']}, {c.get('type')})",
                                      c["name"])
            if isinstance(sel, list) and sel:
                i = self.card.findData(sel[0])
                if i >= 0:
                    self.card.setCurrentIndex(i)
            self.b_apply.setEnabled(not cl)
            self.b_restart.setEnabled(not cl)
            self.warn.setText("\n".join("⚠ " + x for x in st.get("warnings", [])))
        self.run("Refresh adapters + WSL status", fn, after=after, buttons=self.buttons)

    def usb_buttons(self):
        """Attach only when not attached, Detach only when attached, Share only when not shared yet."""
        it = self.usb.currentItem()
        d = it.data(Qt.UserRole + 1) if it is not None and (it.flags() & Qt.ItemIsEnabled) else None
        self.b_attach.setEnabled(bool(d) and not d["attached"])
        self.b_detach.setEnabled(bool(d) and d["attached"])
        self.b_bind.setEnabled(bool(d) and not d["shared"])

    def usb_action(self, what):
        it = self.usb.currentItem()
        if it is None or not (it.flags() & Qt.ItemIsEnabled):
            QMessageBox.information(self, "Adapter", "Select a whitelisted adapter first.")
            return
        busid = it.data(Qt.UserRole)
        white = self.whitelist()
        if what == "detach" and not self.confirm("Detach adapter", f"Detach {busid} from WSL? A WFB link on it stops. "
                                                 "The auto-attach task may re-attach a whitelisted card."):
            return
        fn = {"attach": lambda: core.attach(busid, white), "detach": lambda: core.detach(busid),
              "bind": lambda: core.bind_elevated(busid, white)}[what]
        self.run(f"USB {what} {busid}", fn, after=lambda ok, r: self.refresh(), buttons=self.buttons)

    def apply(self):
        card = self.card.currentData()
        if not self.confirm("Standalone card", f"Use '{card}' for standalone WFB and restart it if it runs? "
                            "MAVLink and video drop for a few seconds. Cluster mode is not changed."):
            return
        self.run("Standalone card", lambda: core.wsl_select(None if card == "auto" else [card]),
                 after=lambda ok, r: self.refresh(), buttons=self.buttons)

    def restart(self):
        if self.confirm("Restart standalone WFB", "Restart wifibroadcast@gs? The link drops for a few seconds."):
            self.run("Restart standalone", core.wsl_restart, after=lambda ok, r: self.refresh(), buttons=self.buttons)

    # ── G-Control ──
    def _gcontrol_tab(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        gc = QGroupBox("G-Control connection (ssh_config.json)")
        gl = QFormLayout(gc)
        self.gc_now = QLabel("—")
        gl.addRow("Current", self.gc_now)
        self.gc_prof = QComboBox()
        for k, v in core.PROFILE_LABELS.items():
            self.gc_prof.addItem(v, k)
        self.gc_prof.currentIndexChanged.connect(self.gc_preview)
        gl.addRow("Set to", self.gc_prof)
        self.gc_vals = QLabel("—")
        self.gc_vals.setTextInteractionFlags(Qt.TextSelectableByMouse)
        gl.addRow("Values", self.gc_vals)
        self.gc_path = QLineEdit(self.cfg.value("gc_path", core.GCONTROL_CFG))
        self.gc_path.editingFinished.connect(lambda: (self.cfg.setValue("gc_path", self.gc_path.text()), self.gc_read()))
        gl.addRow("File", self.gc_path)
        row = QHBoxLayout()
        self.b_gc = QPushButton("Write profile", clicked=self.gc_write)
        self.b_gc.setObjectName("primary")
        row.addWidget(self.b_gc)
        row.addWidget(QPushButton("Re-read", clicked=self.gc_read))
        gl.addRow(row)
        gl.addRow(hint("Relay = laptop on the Relay Station Wi-Fi: companion 10.5.6.101:2222 roz, relay 10.5.6.101:22 "
                       "vind-admin. Direct = this laptop's WSL ground station: companion 127.0.0.1:2222 roz, relay "
                       "127.0.0.1:2200 pxlabs. Passwords are not touched (Windows Credential Manager, per user name). "
                       "Other keys are kept; the previous file is saved as ssh_config.json.bak. Restart G-Control "
                       "after writing."))
        lay.addWidget(gc)
        lay.addStretch(1)
        self.gc_preview()
        return page

    def gc_preview(self):
        p = core.GCONTROL_PROFILES[self.gc_prof.currentData()]
        self.gc_vals.setText(f"companion {p['primary_ip']}:{p['primary_port']} {p['username']}   ·   "
                             f"relay {p['relay_ip']}:{p['relay_ssh_port']} {p['relay_username']}")

    def gc_read(self):
        try:
            cfg = core.read_gcontrol(self.gc_path.text())
        except (OSError, ValueError) as e:
            self.gc_now.setText(f"cannot read: {e}")
            return
        name = core.detect_profile(cfg)
        self.gc_now.setText(core.PROFILE_LABELS.get(name, f"custom (companion {cfg.get('primary_ip')}:"
                                                          f"{cfg.get('primary_port')}, relay {cfg.get('relay_ip')})"))
        i = self.gc_prof.findData(name)
        if i >= 0:
            self.gc_prof.setCurrentIndex(i)

    def gc_write(self):
        prof = self.gc_prof.currentData()
        path = self.gc_path.text()
        if self.confirm("G-Control profile", f"Write '{core.PROFILE_LABELS[prof]}' to\n{path}?\n"
                        "Restart G-Control afterwards."):
            self.run("G-Control profile", lambda: core.write_gcontrol(prof, path),
                     after=lambda ok, r: self.gc_read(), buttons=(self.b_gc,))

    # ── Diagnostics ──
    def _diag_tab(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        row = QHBoxLayout()
        self.diag_btns = []
        for name in core.DIAG:
            b = QPushButton(name, clicked=lambda _=False, n=name: self.diag(n))
            row.addWidget(b)
            self.diag_btns.append(b)
        lay.addLayout(row)
        self.diag_out = QPlainTextEdit(readOnly=True)
        self.diag_out.setFont(QFont("Consolas", 9))
        lay.addWidget(self.diag_out, 1)
        lay.addWidget(hint("Read-only commands run in WSL (Ubuntu-24.04) as root. Nothing is restarted or changed."))
        return page

    def diag(self, name):
        def after(ok, res):
            if ok:
                self.diag_out.setPlainText(f"# {name}\n{res}")
                self.diag_out.verticalScrollBar().setValue(self.diag_out.verticalScrollBar().maximum())
        self.run(name, lambda: core.wsl_diag(name), after=after, buttons=self.diag_btns)

    def closeEvent(self, e):
        self.reader.stop()
        for w in list(self.workers):
            w.wait(2000)
        super().closeEvent(e)


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLE)
    win = Tool()
    win.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
