"""[PXLABS] WFB Tool core (no Qt): WSL WFB-NG ground station debug + configuration.
USB adapter whitelist + attach (usbipd-win), standalone card selection (WSL `pxlabs-wfb-adapter`),
live link statistics (wfb-ng JSON API :8103), WSL diagnostics, G-Control connection profile.

Rules (operator, 2026-12-06):
  * Only WHITELISTED adapters (USB VID:PID) are ever attached to WSL; everything else stays on Windows.
  * Cluster mode is never touched: the WSL helper only changes standalone (wifibroadcast@gs) and refuses
    while wifibroadcast-cluster@gs runs. /etc/wifibroadcast.cfg is not edited.
  * G-Control profile: 'relay' = Relay Station pass-through, 'direct' = this laptop's WSL ground station.
    Passwords are not written (they live in Windows Credential Manager, per username).
GS manual: WSL_Ground_Station_Pxlabs system_wsl_gs.md §7.10. Window: wfb_tool.py.
"""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time

USBIPD = r"C:\Program Files\usbipd-win\usbipd.exe"
WSL_HELPER = "/usr/local/sbin/pxlabs-wfb-adapter"
WSL_DISTRO = "Ubuntu-24.04"            # the GS distro (Ubuntu-22.04 is also installed on this laptop)
GCONTROL_CFG = r"C:\Program Files\G-Control\config\ssh_config.json"

# VID:PID -> label. Only cards with a wfb-ng driver built for the WSL kernel belong here.
DEFAULT_WHITELIST = {"0bda:8812": "RTL8812AU (AWUS036ACH)"}

GCONTROL_PROFILES = {
    "relay": dict(primary_ip="10.5.6.101", primary_port="2222", secondary_ip=None, secondary_port="22",
                  username="roz", relay_ip="10.5.6.101", relay_ssh_port="22", relay_username="vind-admin"),
    "direct": dict(primary_ip="127.0.0.1", primary_port="2222", secondary_ip=None, secondary_port="22",
                   username="roz", relay_ip="127.0.0.1", relay_ssh_port="2200", relay_username="pxlabs"),
}
PROFILE_LABELS = {"relay": "Relay Station pass-through (10.5.6.101)",
                  "direct": "Direct ground station (WSL on this laptop, 127.0.0.1)"}
_PROFILE_KEYS = ("primary_ip", "primary_port", "username", "relay_ip", "relay_ssh_port", "relay_username")


def _flags():
    return subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


def _run(args, timeout=30):
    r = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=timeout, creationflags=_flags())
    return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()


# ── whitelist ──
def parse_whitelist(text):
    """'0bda:8812, 0bda:a81a' -> ['0bda:8812', '0bda:a81a'] (lower case, invalid entries dropped)."""
    return [t.lower() for t in re.split(r"[\s,;]+", text or "") if re.fullmatch(r"[0-9a-fA-F]{4}:[0-9a-fA-F]{4}", t)]


# ── usbipd (Windows) ──
def parse_usbipd_state(text):
    """`usbipd state` JSON -> list of devices with vidpid / attached / shared."""
    out = []
    for d in json.loads(text).get("Devices", []):
        inst = d.get("InstanceId") or ""
        m = re.search(r"VID_([0-9A-Fa-f]{4})&PID_([0-9A-Fa-f]{4})(?:\\(.*))?", inst)
        if not d.get("BusId") or not m:
            continue                                  # persisted but not connected
        out.append(dict(busid=d["BusId"], vidpid=f"{m.group(1)}:{m.group(2)}".lower(),
                        serial=m.group(3) or "", desc=d.get("Description") or "",
                        attached=bool(d.get("ClientIPAddress")), shared=bool(d.get("PersistedGuid")),
                        forced=bool(d.get("IsForced"))))
    return out


def usb_devices():
    rc, out, err = _run([USBIPD, "state"])
    if rc:
        raise RuntimeError(f"usbipd state failed: {err or out}")
    return parse_usbipd_state(out)


def _check_allowed(busid, whitelist):
    dev = next((d for d in usb_devices() if d["busid"] == busid), None)
    if dev is None:
        raise RuntimeError(f"no USB device at {busid}")
    if dev["vidpid"] not in whitelist:
        raise RuntimeError(f"{dev['vidpid']} ({dev['desc']}) is not whitelisted; not attaching it to WSL")
    return dev


def attach(busid, whitelist):
    dev = _check_allowed(busid, whitelist)
    if dev["attached"]:
        return f"{busid} {dev['vidpid']} is already attached to WSL; nothing to do"
    if not dev["shared"]:
        raise RuntimeError(f"{busid} is not shared yet: press 'Share (admin)' once for this adapter")
    rc, out, err = _run([USBIPD, "attach", "--wsl", "--busid", busid], timeout=60)
    if rc:
        raise RuntimeError(err or out or f"attach {busid} failed")
    return f"{busid} {dev['vidpid']} attached to WSL"


def detach(busid):
    dev = next((d for d in usb_devices() if d["busid"] == busid), None)
    if dev is not None and not dev["attached"]:
        return f"{busid} is not attached to WSL; nothing to do"
    rc, out, err = _run([USBIPD, "detach", "--busid", busid])
    if rc:
        raise RuntimeError(err or out or f"detach {busid} failed")
    return f"{busid} detached (back to Windows)"


def bind_elevated(busid, whitelist):
    """One-time share; needs admin, so Windows shows a UAC prompt the operator accepts."""
    dev = _check_allowed(busid, whitelist)
    if dev["shared"]:
        return f"{busid} is already shared; nothing to do"
    ps = (f"Start-Process -FilePath '{USBIPD}' -ArgumentList 'bind','--force','--busid','{busid}' "
          f"-Verb RunAs -Wait -WindowStyle Hidden")
    rc, out, err = _run(["powershell.exe", "-NoProfile", "-Command", ps], timeout=180)
    if rc:
        raise RuntimeError(err or out or "bind cancelled or failed")
    return f"{busid} shared (forced); a physical replug may be needed before the first attach"


# ── WSL helper (root) ──
def _wsl(*args, timeout=60):
    rc, out, err = _run(["wsl.exe", "-d", WSL_DISTRO, "-u", "root", "--", WSL_HELPER, *args], timeout=timeout)
    if rc:
        msg = err or out or f"exit {rc}"
        if "No such file" in msg or rc == 127:
            msg = f"{WSL_HELPER} not installed in WSL: run the GS installer (system_wsl_gs.md §7.10)"
        raise RuntimeError(msg)
    return out


def wsl_status():
    return json.loads(_wsl("status", "--json"))


def wsl_select(wlans):
    return _wsl("select", *(wlans or ["auto"]), timeout=120)


def wsl_restart():
    return _wsl("restart", timeout=120)


# ── G-Control connection profile ──
def detect_profile(cfg):
    for name, p in GCONTROL_PROFILES.items():
        if all(str(cfg.get(k)) == str(p[k]) for k in _PROFILE_KEYS):
            return name
    return "custom"


def read_gcontrol(path=GCONTROL_CFG):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_gcontrol(profile, path=GCONTROL_CFG):
    """Write the profile's fields, keep every other key; the previous file is kept as <path>.bak."""
    if profile not in GCONTROL_PROFILES:
        raise ValueError(profile)
    cfg = read_gcontrol(path) if os.path.exists(path) else {}
    if os.path.exists(path):
        shutil.copy2(path, path + ".bak")
    cfg.update(GCONTROL_PROFILES[profile])
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
        f.write("\n")
    os.replace(tmp, path)
    return f"G-Control set to {PROFILE_LABELS[profile]}; restart G-Control if it is open"


# ── debug: WSL diagnostics (read-only) ──
DIAG = {
    "WFB journal (last 80)": ["journalctl", "-u", "wifibroadcast@gs", "-u", "wifibroadcast-cluster@gs", "-n", "80",
                               "--no-pager", "-o", "short-iso"],
    "Cards (iw dev)": ["iw", "dev"],
    "Kernel log (wifi / usb, last 40)": ["sh", "-c", "dmesg -T | grep -iE 'usb|88xx|rtl|wlx|promisc' | tail -n 40"],
    "Units": ["systemctl", "--no-pager", "status", "wifibroadcast@gs", "wifibroadcast-cluster@gs",
              "pxlabs-wfb-driver", "mavlink.router"],
}


def wsl_diag(name):
    rc, out, err = _run(["wsl.exe", "-d", WSL_DISTRO, "-u", "root", "--", *DIAG[name]], timeout=30)
    return (out + ("\n" + err if err else "")).strip() or f"(no output, exit {rc})"


# ── debug: live link statistics (wfb-ng JSON API, line-delimited JSON) ──
STATS_ADDR = ("127.0.0.1", 8103)


def summarize(msg):
    """One rx/tx record -> table row; per-second counters are packets[k][0]."""
    p = msg.get("packets", {})
    cur = {k: v[0] for k, v in p.items() if isinstance(v, list) and v}
    if msg.get("type") == "rx":
        ants = msg.get("rx_ant_stats") or []
        rssi = [a.get("rssi_avg") for a in ants if a.get("rssi_avg") is not None]
        snr = [a.get("snr_avg") for a in ants if a.get("snr_avg") is not None]
        return dict(id=msg.get("id"), kind="rx", pkts=cur.get("all", 0), out=cur.get("out", 0), lost=cur.get("lost", 0),
                    dec_err=cur.get("dec_err", 0), fec_rec=cur.get("fec_rec", 0), bad=cur.get("bad", 0),
                    rssi=max(rssi) if rssi else None, snr=max(snr) if snr else None, ants=len(ants),
                    session=bool(msg.get("session")))
    if msg.get("type") == "tx":
        return dict(id=msg.get("id"), kind="tx", pkts=cur.get("injected", 0), out=cur.get("incoming", 0),
                    lost=cur.get("dropped", 0), dec_err=0, fec_rec=0, bad=cur.get("truncated", 0),
                    rssi=None, snr=None, ants=len(msg.get("tx_ant_stats") or []), session=True)
    return None


def stats_stream(on_row, on_settings=None, stop=lambda: False, addr=STATS_ADDR):
    """Blocking reader; calls on_row(row) per record until stop() or the socket closes."""
    with socket.create_connection(addr, timeout=5) as s:
        s.settimeout(1.0)
        buf = b""
        while not stop():
            try:
                chunk = s.recv(65536)
            except socket.timeout:
                continue
            if not chunk:
                return
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if msg.get("type") == "settings":
                    if on_settings:
                        on_settings(msg)
                    continue
                row = summarize(msg)
                if row:
                    on_row(row)
