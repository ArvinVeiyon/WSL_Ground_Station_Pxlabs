# PXLABS WSL2 Ground Station — New System Setup Procedure

| Document control | |
|---|---|
| Document type | Installation procedure (new laptop) |
| Document ID | PXLABS-WSLGS-002 |
| Applicability | A second or replacement Windows 11 laptop that is to run the PXLABS WFB-NG ground station in WSL2 (Ubuntu 24.04) with an ALFA AWUS036ACH adapter bridged into WSL, plus the PXLABS operator tools |
| Revision | 1.3 |
| Date | 2026-12-11 |
| Status | Released. Procedure compiled from the verified reference host `Nilan-PC` (installer `--check` 2026-12-11: all system items match the repository). Not yet executed end to end on a second laptop; record the result in §7. |
| Parent document | [system_wsl_gs.md](system_wsl_gs.md) (PXLABS-WSLGS-001). It holds the full technical detail, the theory of operation and troubleshooting. On any conflict, PXLABS-WSLGS-001 takes precedence. |
| Related | [`Relay_Station_Pxlabs`](https://github.com/ArvinVeiyon/Relay_Station_Pxlabs) (Relay Station: owner of the shared WFB-NG link parameters, `system_relay.md` §6), `PXLABS_Projects` (`Software/` installers, `Tools/` runnable tool copies), `PXLABS_Antenna-Tracker` (tracker bridge code), `PXLABS_qgroundcontrol` (G-Control) |

This document is the short, ordered path for setting up a **new** laptop. Perform the sections in order. Each step names the section of PXLABS-WSLGS-001 that explains it.

---

## 1. Scope

At the end of this procedure the new laptop has:

1. WSL2 Ubuntu 24.04 with mirrored networking and a memory cap.
2. The AWUS036ACH bridged into WSL by usbipd-win, re-attached automatically at every logon and WSL restart.
3. The WFB-NG ground station (driver `88XXau_wfb`, wfb-ng 25.4.27, mavlink-router v4, companion SSH forward, relay control tools, deaf-card watchdog in log-only mode, antenna tracker bridge).
4. G-Control v3.3.1 connected to the WSL ground station.
5. The PXLABS operator tools: live link view (`wfb-cli`), **PXLABS WFB Tool**, **PXLABS Companion Wi-Fi**, **Tracker Station**.

Out of scope: building the driver or wfb-ng from source (only needed when the WSL kernel differs, §3.3), the CPE610 cluster node itself, and the relay station.

---

## 2. Prerequisites

### 2.1 Hardware

| Item | Requirement |
|---|---|
| Laptop | Windows 11, x86-64, at least 8 GB RAM (the reference host has 14.2 GB usable) |
| RF adapter | ALFA AWUS036ACH, USB ID `0bda:8812` (RTL8812AU). This is the only adapter the prebuilt driver supports |
| Ethernet (cluster mode only) | Wired adapter for the CPE610 RX node, `10.5.7.0/24` |

### 2.2 Software and installers

| Item | Version | Source |
|---|---|---|
| WSL distribution | `Ubuntu-24.04` (exact name; the launchers use it) | `wsl --install -d Ubuntu-24.04` |
| usbipd-win | 5.3.0 | GitHub release `dorssel/usbipd-win` |
| Git for WSL | Ubuntu package | `sudo apt install git` |
| Windows Python | 3.11, with the `py` launcher | python.org installer |
| PyQt5 (Windows) | 5.15 | `py -3.11 -m pip install PyQt5` |
| G-Control | v3.3.1 | `PXLABS_Projects\Software\G-Control\G-Control-Setup-v3.3.1.exe` |
| Tracker Station (optional) | 1.3.0-rc3 | `PXLABS_Projects\Software\Tracker_Station\PXLABS_TrackerStation_Setup_1.3.0-rc3.exe` |
| PXLABS_Projects | `main` | `C:\Users\<user>\OneDrive\Documents\GitHub\PXLABS_Projects` (OneDrive sync, or `git clone git@github.com:ArvinVeiyon/PXLABS_Projects.git`). Holds `Software\` (installers) and `Tools\` (operator tools, §5) |

### 2.3 Access

| Item | Requirement |
|---|---|
| GitHub | An SSH key on the new laptop's WSL user with read access to the **private** repositories `ArvinVeiyon/WSL_Ground_Station_Pxlabs` and `ArvinVeiyon/PXLABS_Antenna-Tracker`. Test with `ssh -T git@github.com` |
| Windows | One account with administrator rights (for §4.2 only); the operator account for everything else |
| Companion | The companion SSH password for user `roz` (kept by the operator, not in any repository) |

CAUTION: This repository contains the WFB-NG ground-station key (`gs.key`) and the cluster SSH private key. Clone it only onto PXLABS laptops. The GitHub repository must remain **private**.

---

## 3. Values That Differ Per Laptop

Check each item below on the new laptop **before** running any script. The scripts carry the reference host's values.

| # | Item | Reference host value | Where it is used | Action on the new laptop |
|---|---|---|---|---|
| 3.1 | WSL user name | `pxlabs` | `scripts/install_wsl_gs.sh` (`GS_USER="pxlabs"`), the `.bat` launchers (`\\wsl.localhost\Ubuntu-24.04\home\pxlabs\...`) | Create the WSL user as **`pxlabs`**. Any other name requires editing the installer and the three launchers |
| 3.2 | Windows profile folder | `C:\Users\Vinoth Pandiyan` | `.wslconfig` location | Copy `.wslconfig` into the new laptop's own `%USERPROFILE%` |
| 3.3 | WSL kernel | `6.6.87.2-microsoft-standard-WSL2` | `prebuilt/88XXau_wfb-<kernel>.ko` | Run `uname -r` in WSL. **If it differs, stop** and build the driver (PXLABS-WSLGS-001 §6.2–§6.3) before §4.4 |
| 3.4 | Alfa USB bus ID | `2-2` | `Windows_files/setup_host.ps1` (`usbipd bind --force --busid 2-2`) | Run `usbipd list` with the Alfa plugged into the USB port it will always use. If the BUSID is not `2-2`, edit that line or run the bind by hand (§4.2.3) |
| 3.5 | Alfa interface name | `wlx00c0cab6db3b` | Cluster config, `pxlabs-wfb-driver`, log-only watchdog | Name = `wlx` + MAC address of the adapter. Another adapter works in standalone mode (`select auto`, §5.2); cluster mode needs the name changed in PXLABS-WSLGS-001 §7.1 |
| 3.6 | Ethernet adapter alias | `Ethernet` | `setup_host.ps1` (cluster address `10.5.7.100`) | Check with `Get-NetAdapter`. Cluster mode only |
| 3.7 | WSL memory cap | `memory=5GB`, `processors=8`, `swap=4GB` | `Windows_files/.wslconfig` | Set `memory` to about one third of the laptop's RAM and `processors` to at most the core count |

NOTE: The WFB-NG keys, channel (161), and stream map are the same for every PXLABS vehicle and ground station. Do not change them on the new laptop. They are owned by [`Relay_Station_Pxlabs`](https://github.com/ArvinVeiyon/Relay_Station_Pxlabs), `system_relay.md` §6; on any conflict for a shared link parameter that document takes precedence.

---

## 3A. Key Custody (where the keys are)

The master copy of every WFB-NG and cluster key is the private repository [`Relay_Station_Pxlabs`](https://github.com/ArvinVeiyon/Relay_Station_Pxlabs) (web: <https://github.com/ArvinVeiyon/Relay_Station_Pxlabs/tree/master>; clone: `git@github.com:ArvinVeiyon/Relay_Station_Pxlabs.git`, branch `master`). On the reference laptop it is cloned in WSL at **`/home/pxlabs/wfb/relay`** (WSL only; no copy in `PXLABS_Projects` or on Windows).

| Key | Master copy in `Relay_Station_Pxlabs` | Copy in this repository | Installed on | SHA-256 prefix |
|---|---|---|---|---|
| WFB-NG ground-station key | `System_files/etc/gs.key` | `System_files/etc/gs.key` (byte-identical) | Ground stations: relay, WSL laptops, CPE610 | `3eed30d0a134` |
| WFB-NG vehicle key | `System_files/etc/drone.key` | **not tracked** (a ground station does not need it) | Vehicle companions (`/etc/drone.key`) | `018075cb0dbd` |
| Cluster SSH private key | `System_files/home/vind-admin/.ssh/wfb_cluster_ed25519` | `System_files/home/pxlabs/.ssh/wfb_cluster_ed25519` | Cluster server (relay or WSL laptop) | — |

Use:

1. **New laptop:** nothing to do. The installer (§4.4) installs `gs.key` and the cluster key from this repository.
2. **New vehicle companion:** take `drone.key` from `Relay_Station_Pxlabs` (`/home/pxlabs/wfb/relay/System_files/etc/drone.key`) and install it as `/etc/drone.key`, mode 600, owner root.
3. **Verify a key** on any host: `sudo sha256sum /etc/gs.key /etc/drone.key | cut -c1-12` and compare with the table.

CAUTION: Both repositories contain secret keys and must remain **private**. Never copy a key into `PXLABS_Projects`, a public repository, a chat or a document. Changing a key means re-keying every vehicle and ground station at the same time; the procedure belongs to [`Relay_Station_Pxlabs`](https://github.com/ArvinVeiyon/Relay_Station_Pxlabs), `system_relay.md`.

---

## 4. Installation Procedure

### 4.1 WSL (Windows, normal PowerShell)

4.1.1 Install the distribution and create the user `pxlabs` when prompted:

```powershell
wsl --install -d Ubuntu-24.04
```

4.1.2 Copy `Windows_files\.wslconfig` from this repository (for example from GitHub, or from the reference laptop) to `%USERPROFILE%\.wslconfig`. Adjust the memory values (§3.7).

4.1.3 Apply and verify:

```powershell
wsl --shutdown
wsl -d Ubuntu-24.04 -- bash -c "uname -r; free -h; nproc"
```

Expected: kernel `6.6.87.2-microsoft-standard-WSL2` (§3.3), memory close to the cap, `nproc` as configured.

NOTE: `wsl --shutdown` stops every WSL process. Closing the terminal does not apply `.wslconfig`.

### 4.2 Windows host (Administrator PowerShell)

4.2.1 Install usbipd-win 5.3.0 and G-Control v3.3.1 (§2.2). G-Control must be installed before 4.2.4, which sets its config folder permissions.

4.2.2 Plug the Alfa into its permanent USB port, then identify it:

```powershell
usbipd list
```

Find the line `0bda:8812  Realtek 8812AU ...` and note its BUSID.

4.2.3 If the BUSID is not `2-2`, either edit the `usbipd bind` line in `Windows_files\setup_host.ps1`, or bind by hand now:

```powershell
usbipd bind --force --busid <BUSID>
```

4.2.4 Run the host setup (window title must start with `Administrator:`):

```powershell
powershell -ExecutionPolicy Bypass -File setup_host.ps1
```

It binds the Alfa, adds the cluster address `10.5.7.100` on `Ethernet`, adds the Hyper-V firewall rule `PXLABS-WFB-Cluster`, grants Users modify rights on `C:\Program Files\G-Control\config`, and copies `wfb-cli.bat` to `C:\Users\Public\`. Detail: PXLABS-WSLGS-001 §5.

4.2.5 Unplug and replug the Alfa once (the stub driver needs it after the first forced bind).

### 4.3 Alfa auto-attach task (Windows, normal PowerShell, operator account)

```powershell
powershell -ExecutionPolicy Bypass -File alfa_autoattach_task.ps1
```

Expected: task `PXLABS Alfa auto-attach` state `Running`, and `usbipd list` shows the Alfa as `Attached`.

CAUTION: Run this as the operator account, **not** elevated. A task registered from an Administrator window belongs to the wrong user and does not run at the operator's logon.

### 4.4 Ground station (WSL)

4.4.1 Set up GitHub SSH access (§2.3), then clone both repositories into the exact paths the installer expects:

```bash
sudo apt update && sudo apt install -y git
mkdir -p ~/wfb
git clone git@github.com:ArvinVeiyon/WSL_Ground_Station_Pxlabs.git ~/wfb/WSL_Ground_Station_Pxlabs
git clone git@github.com:ArvinVeiyon/PXLABS_Antenna-Tracker.git ~/PXLABS_Antenna-Tracker
```

The installer deploys the tracker bridge from `~/PXLABS_Antenna-Tracker` at the tag pinned in the installer (`TRACKER_TAG`, currently `v1.3.0-rc2`).

4.4.2 Confirm the kernel once more (§3.3), then install:

```bash
cd ~/wfb/WSL_Ground_Station_Pxlabs
uname -r
sudo scripts/install_wsl_gs.sh
```

The installer is idempotent; it may be re-run.

4.4.3 Choose the WFB mode once (it then starts at every WSL start):

```bash
sudo wfb-rlyctl use-standalone     # laptop + Alfa only
# or
sudo wfb-rlyctl use-cluster        # CPE610 connected on Ethernet
```

4.4.4 Verify against the repository:

```bash
sudo scripts/install_wsl_gs.sh --check
```

Expected last line: `RESULT: live system matches repository`.

NOTE: On a new laptop `--check` can report `DIFF content /home/pxlabs/.tracker_mag_cal.json` after the tracker is calibrated on that laptop, and `DIFF antenna-tracker inactive` while no tracker is connected. Both are expected and do not affect the WFB link.

### 4.5 G-Control

4.5.1 Start G-Control. In **System Settings → Connection** use the **Direct** profile (WSL ground station):

| Field | Value |
|---|---|
| Companion SSH | `127.0.0.1`, port `2222`, user `roz` |
| Relay SSH | `127.0.0.1`, port `2200`, user `pxlabs` |

Or write the profile with **WFB Tool → G-Control → Direct** (§5.2) and restart G-Control. When the laptop is used through the Relay Station instead, use the Relay profile (`10.5.6.101:2222 roz` / `10.5.6.101:22 vind-admin`) and join the relay Wi-Fi; relay setup and operation: [`Relay_Station_Pxlabs`](https://github.com/ArvinVeiyon/Relay_Station_Pxlabs).

4.5.2 MAVLink reaches G-Control on UDP `14550` and video on UDP `5600` without further settings (mirrored networking).

---

## 5. Operator Tools

### 5.1 Tool overview

All operator tools are launched from **`PXLABS_Projects\Tools\`** (full path on the reference laptop: `C:\Users\Vinoth Pandiyan\OneDrive\Documents\GitHub\PXLABS_Projects\Tools\`). All installers are in **`PXLABS_Projects\Software\`**.

| Tool | Purpose | Launch / install (Windows) | Source of truth | Needs |
|---|---|---|---|---|
| **PXLABS WFB Tool** | Live link statistics with verdict, adapter whitelist and selection (standalone only), G-Control Relay/Direct profile, read-only diagnostics | `Tools\PXLABS_WFB_Tool\WFB_Tool.bat` | this repository, `tools/wfb_tool/` | Python 3.11 + PyQt5 |
| **PXLABS Companion Wi-Fi** | Switches one companion WFB adapter between WFB and a Wi-Fi uplink, with automatic rollback | `Tools\PXLABS_Companion_WiFi\Companion_WiFi.bat` | this repository, `tools/companion_wifi/` | Python 3.11 + PyQt5; this repository cloned in WSL (§4.4.1); companion part installed (§5.3.3) |
| Live link view | Text view of the WFB-NG link (`wfb-cli gs`) | `C:\Users\Public\wfb-cli.bat` (copied by `setup_host.ps1`) | this repository, `Windows_files/` | — |
| Tracker Station | Antenna tracker control (instruments, calibration, settings over BLE) | `Software\Tracker_Station\PXLABS_TrackerStation_Setup_1.3.0-rc3.exe` | `PXLABS_Antenna-Tracker` | Installer (operator runs it) |
| G-Control | Ground control station | `Software\G-Control\G-Control-Setup-v3.3.1.exe` | `PXLABS_qgroundcontrol` | Installer (operator runs it) |

NOTE: The folders in `PXLABS_Projects\Tools\` are runnable copies. The source of truth is this repository (`tools/`). After changing a tool here, copy the changed files into the matching `Tools\` folder (byte-identical as of 2026-12-11). The launchers `Windows_files\wfb-tool.bat` and `Windows_files\companion-wifi.bat` run the same tools directly from the WSL clone and are an alternative.

### 5.2 PXLABS WFB Tool

5.2.1 Install the Python dependency once (Windows): `py -3.11 -m pip install PyQt5`.

5.2.2 Start `PXLABS_Projects\Tools\PXLABS_WFB_Tool\WFB_Tool.bat` (a desktop shortcut to it is convenient). It needs the WSL side from §4.4 (`pxlabs-wfb-adapter` and its drop-in).

5.2.3 Tabs: **Link** (per-stream packets, lost, decode errors, FEC, RSSI, verdict), **Adapters** (whitelist by USB VID:PID, attach/detach, standalone card selection), **G-Control** (write Relay or Direct profile), **Diagnostics** (read-only). Rules and details: PXLABS-WSLGS-001 §7.10.

CAUTION: The WFB Tool never changes cluster mode. Adapter selection applies to standalone mode only.

### 5.3 PXLABS Companion Wi-Fi

5.3.1 Status: **working on Terra (2026-12-12)**. The companion's two 8812EU WFB cards do not receive 2.4 GHz (hardware). WFB sets Wi-Fi region `BO`, which disables 5 GHz ch36–48; in internet mode only, after WFB is healthy, the tool switches the region to `IN` (ch36–48 enabled, 5725–5875 MHz still 30 dBm), and rollback / `full-wfb` restarts WFB, which sets `BO` again. Allowed client channels: 2.4 GHz ch1–13 and 5 GHz ch36–64. Ch149–165 (the WFB band) are always refused, also by a ≥60 MHz distance check against the live WFB channel. NOTE: the rtl88x2eu driver ignores `disable_ht40`/`disable_vht` and connects at VHT 80 MHz; this is why ch149 is not allowed. First success: Nilan_5GHz ch36, 192.168.1.151, ~3.3 MB/s download, WFB video lost 0. Region and allowed channels can be changed from Windows (app 1.4 "Uplink settings") or from WSL with `pxlabs-companion-wifi config [show|set region|band24|ch5] [--json]`; the `--json` form is meant for later G-Control integration.

5.3.2 Laptop side: start `PXLABS_Projects\Tools\PXLABS_Companion_WiFi\Companion_WiFi.bat`. The window drives the CLI `tools/companion_wifi/pxlabs-companion-wifi` inside WSL at the fixed path `/home/pxlabs/wfb/WSL_Ground_Station_Pxlabs/` (user `pxlabs`, §3.1), so the clone of §4.4.1 must exist. The same CLI can be used directly in WSL:

```bash
tools/companion_wifi/pxlabs-companion-wifi status
tools/companion_wifi/pxlabs-companion-wifi net list
tools/companion_wifi/pxlabs-companion-wifi mode internet --card <wlx...>
tools/companion_wifi/pxlabs-companion-wifi mode full-wfb
tools/companion_wifi/pxlabs-companion-wifi rollback
```

It reaches the companion over the WFB tunnel forward `127.0.0.1:2222` (user `roz`, key login).

5.3.3 Companion side (once per companion, operator-run, sudo password asked on the companion):

```bash
tools/companion_wifi/pxlabs-companion-wifi install
```

It copies `tools/companion_wifi/companion/` and runs its `install.sh`, which installs `/usr/local/sbin/pxlabs-wfb-wifi` and the boot guard `pxlabs-wfb-wifi-guard.service`. Run it while the companion is in full-WFB mode: the install records the current `WFB_NICS` as the full-WFB set.

CAUTION: Every switch is a transaction with a confirm-or-rollback timer. If the companion does not confirm the new state in time, it restores the full-WFB configuration. Never leave the companion with zero WFB adapters; the tool refuses that.

### 5.4 Tracker Station and G-Control installers

The operator runs both installers (§5.1). No PXLABS-specific options are required during installation. After installing G-Control, re-run `setup_host.ps1` (§4.2.4) if G-Control was installed after it, so its config folder becomes writable.

---

## 6. Acceptance Checklist

Record each result with date and time (UTC). Items 6.1–6.7 are mandatory; 6.8–6.11 apply when the tool is used on this laptop.

| # | Check | Command / action | Expected |
|---|---|---|---|
| 6.1 | Kernel matches prebuilt | `uname -r` | `6.6.87.2-microsoft-standard-WSL2` |
| 6.2 | Adapter attached | `usbipd list` (Windows) | Alfa `Attached` |
| 6.3 | Auto-attach survives restart | `wsl --shutdown`, wait 30 s, `usbipd list` | Alfa `Attached` again without manual action |
| 6.4 | Installer check | `sudo scripts/install_wsl_gs.sh --check` | `RESULT: live system matches repository` (tracker items excepted, §4.4.4) |
| 6.5 | WFB link | Rover on; `ping 10.5.5.87` | Replies, no loss |
| 6.6 | Companion SSH | `ssh -p 2222 roz@127.0.0.1 hostname` | Companion host name |
| 6.7 | G-Control | Start G-Control (Direct profile) | Vehicle connects, parameters load fully, video shows |
| 6.8 | WFB Tool | `Tools\PXLABS_WFB_Tool\WFB_Tool.bat` → Link tab | Streams listed with packets and RSSI |
| 6.9 | WFB Tool profile | G-Control tab → write Direct, restart G-Control | Connection page shows §4.5.1 values |
| 6.10 | Companion Wi-Fi | `pxlabs-companion-wifi status` | Mode `full-wfb`, every WFB process healthy |
| 6.11 | Tracker Station | Start Tracker Station | Connects to the tracker bridge |

---

## 7. Troubleshooting (first actions)

| Symptom | First action | Reference |
|---|---|---|
| No WFB link after a WSL start; `wlx…` missing | `powershell.exe -NoProfile -Command "Start-ScheduledTask -TaskName 'PXLABS Alfa auto-attach'"` | PXLABS-WSLGS-001 §5.2.3 |
| Card attached, monitor mode on ch161, but 0 WFB packets ("deaf card") | `sudo systemctl stop wifibroadcast@gs; sudo systemctl start wifibroadcast@gs`, then immediately `sudo timeout 20 tcpdump -i <wlx…>` | PXLABS-WSLGS-001 §11.23 |
| Installer: driver missing or wrong kernel | Kernel differs from §3.3; build the driver | PXLABS-WSLGS-001 §6.2–§6.3 |
| G-Control Save fails with `PermissionError` | Re-run `setup_host.ps1` (config folder rights) | PXLABS-WSLGS-001 §5.4 |
| MAVLink but no video in G-Control | `netstat -ano -p udp \| findstr :5600`; end any stale second owner, restart G-Control | PXLABS-WSLGS-001 §11 |
| `ssh -T git@github.com` fails | Add the WSL user's public key to GitHub; check DNS (`resolvectl query github.com`) | — |

---

## 8. Execution Record

| Laptop (host name) | Date (UTC) | Operator | Kernel | Result | Notes |
|---|---|---|---|---|---|
| | | | | | |

---

## 9. Revision History

| Rev | Date | Change |
|---|---|---|
| 1.3 | 2026-12-11 | §3A: web link to the Relay Station repository `master` branch (https://github.com/ArvinVeiyon/Relay_Station_Pxlabs/tree/master). |
| 1.2 | 2026-12-11 | §3A Key custody: master keys in `Relay_Station_Pxlabs` (local WSL clone `/home/pxlabs/wfb/relay`), which key is where, `drone.key` source for new vehicles, fingerprint check. |
| 1.1 | 2026-12-11 | Reference to the Relay Station repository `https://github.com/ArvinVeiyon/Relay_Station_Pxlabs` (document control, §3 NOTE, §4.5.1). |
| 1.0 | 2026-12-11 | Initial release: new-laptop procedure, per-laptop values, operator tools (WFB Tool, Companion Wi-Fi, Tracker Station, G-Control), acceptance checklist. Companion Wi-Fi tool added to the repository (`tools/companion_wifi/`, `Windows_files/companion-wifi.bat`). |
