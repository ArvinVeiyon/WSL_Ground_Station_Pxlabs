#!/usr/bin/env python3
"""[PXLABS] WFB Tool tests, no hardware. Run: python3 tools/wfb_tool/test_wfb_tool.py
Also builds the window off-screen (QT_QPA_PLATFORM=offscreen) as a smoke test."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wfb_core as core  # noqa: E402

STATE = json.dumps({"Devices": [
    {"BusId": "2-2", "ClientIPAddress": "127.0.0.1", "Description": "Realtek 8812AU Wireless LAN",
     "InstanceId": "USB\\VID_0BDA&PID_8812\\123456", "IsForced": True, "PersistedGuid": "x"},
    {"BusId": "3-1", "ClientIPAddress": None, "Description": "802.11ac Wireless LAN Card",
     "InstanceId": "USB\\VID_0E8D&PID_7612\\5&1", "IsForced": False, "PersistedGuid": None},
    {"BusId": None, "Description": "persisted", "InstanceId": "USB\\VID_1111&PID_2222", "PersistedGuid": "y"}]})


class Core(unittest.TestCase):
    def test_usbipd_state(self):
        d = core.parse_usbipd_state(STATE)
        self.assertEqual([x["busid"] for x in d], ["2-2", "3-1"])
        self.assertEqual(d[0]["vidpid"], "0bda:8812")
        self.assertTrue(d[0]["attached"] and d[0]["shared"])
        self.assertFalse(d[1]["attached"] or d[1]["shared"])

    def test_whitelist(self):
        self.assertEqual(core.parse_whitelist("0BDA:8812, junk;0bda:a81a  12:34"), ["0bda:8812", "0bda:a81a"])

    def test_not_whitelisted_refused(self):
        orig = core.usb_devices
        core.usb_devices = lambda: core.parse_usbipd_state(STATE)
        try:
            with self.assertRaises(RuntimeError):
                core.attach("3-1", ["0bda:8812"])
            self.assertIn("already attached", core.attach("2-2", ["0bda:8812"]))
            self.assertIn("already shared", core.bind_elevated("2-2", ["0bda:8812"]))
            self.assertIn("not attached", core.detach("3-1"))
        finally:
            core.usb_devices = orig

    def test_gcontrol_profiles(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "ssh_config.json")
            with open(p, "w") as f:
                json.dump(dict(core.GCONTROL_PROFILES["relay"], extra_key=5), f)
            self.assertEqual(core.detect_profile(core.read_gcontrol(p)), "relay")
            core.write_gcontrol("direct", p)
            cfg = core.read_gcontrol(p)
            self.assertEqual(core.detect_profile(cfg), "direct")
            self.assertEqual(cfg["extra_key"], 5)
            self.assertEqual(cfg["relay_ssh_port"], "2200")
            self.assertEqual(core.detect_profile(core.read_gcontrol(p + ".bak")), "relay")
            self.assertEqual(core.detect_profile({"primary_ip": "1.2.3.4"}), "custom")

    def test_summarize(self):
        rx = {"type": "rx", "id": "video rx", "packets": {"all": [300, 9], "out": [280, 9], "dec_err": [0, 0],
              "lost": [2, 5]}, "session": {"fec_k": 8}, "rx_ant_stats": [{"ant": 0, "rssi_avg": -40, "snr_avg": 20},
                                                                           {"ant": 1, "rssi_avg": -35, "snr_avg": 22}]}
        r = core.summarize(rx)
        self.assertEqual((r["pkts"], r["out"], r["lost"], r["rssi"], r["ants"]), (300, 280, 2, -35, 2))
        tx = {"type": "tx", "id": "mavlink tx", "packets": {"injected": [4, 9], "incoming": [1, 2], "dropped": [0, 0]},
              "tx_ant_stats": [{"ant": 255}]}
        self.assertEqual(core.summarize(tx)["pkts"], 4)
        self.assertIsNone(core.summarize({"type": "settings"}))


class Ui(unittest.TestCase):
    def test_window_builds(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        core.usb_devices = lambda: core.parse_usbipd_state(STATE)
        core.wsl_status = lambda: {}
        from PyQt5.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        import wfb_tool
        wfb_tool.StatsReader.run = lambda self: None      # no live socket in tests
        w = wfb_tool.Tool()
        self.assertEqual([w.tabs.tabText(i) for i in range(w.tabs.count())],
                         ["Link", "Adapters", "G-Control", "Diagnostics"])
        w.on_row(core.summarize({"type": "rx", "id": "video rx", "packets": {"all": [5, 5], "out": [0, 0],
                                                                             "dec_err": [5, 5]}}))
        self.assertIn("decrypt", w.link_verdict.text())
        w.close()
        app.processEvents()


if __name__ == "__main__":
    unittest.main(verbosity=1)
