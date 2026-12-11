# PXLABS WSL2 Ground Station — System Reference and Installation Manual

| Document control | |
|---|---|
| Document type | System reference, installation and operating manual |
| Document ID | PXLABS-WSLGS-001 |
| Applicability | WFB-NG ground station running in WSL2 (Ubuntu 24.04) on the PXLABS ground-station laptop (Windows 11, host `Nilan-PC`) |
| Revision | 1.20 |
| Date | 2026-12-11 |
| Status | Released for bench use. Standalone and 2-node cluster mode verified on RF against the drone (§10). Deaf-card watchdog (§7.9) released **log-only**; recovery is manual (§11.23). |
| Precedence | Shared WFB-NG link parameters (channel, bandwidth, MCS, FEC, stream map, cluster node block) are owned by `Relay_Station_Pxlabs/system_relay.md` §6. This document owns everything specific to the WSL2 host. On conflict for a shared link parameter, `system_relay.md` takes precedence. |
| Related | `Relay_Station_Pxlabs` (relay Pi 5), `PXLABS_OpenWrt_CPE610` (cluster RX node), `PXLABS_qgroundcontrol` (G-Control), `PXLABS_Antenna-Tracker` (tracker hardware, firmware, bridge code — authoritative for everything on the tracker side; `docs/WIRING_AND_BRINGUP.md` there) |

The sections are ordered for execution: a new installation is performed by completing §5 to §7 in order and accepting it against §10. For a new laptop, follow the step-by-step procedure **`NEW_SYSTEM_SETUP.md`** (PXLABS-WSLGS-002), which lists the values that differ per laptop and the operator tools.

Fast path for a host on the same WSL kernel (`6.6.87.2-microsoft-standard-WSL2`):

1. Windows: `Windows_files/setup_host.ps1` (Administrator), plus `.wslconfig` and usbipd-win (§5.1, §5.2.1).
1a. Windows, normal (not elevated) PowerShell: `Windows_files/alfa_autoattach_task.ps1` once (§5.2.3).
2. WSL: clone this repository to `$HOME/wfb/WSL_Ground_Station_Pxlabs`, run `sudo scripts/install_wsl_gs.sh`.
2a. WSL: choose the mode once: `sudo wfb-rlyctl use-cluster` (CPE610 connected) or `use-standalone`. With the parent `wifibroadcast.service` enabled by the installer, it then starts at every boot (§8.1).
3. Operator: `wsl -u root sh scripts/gcontrol-ssh.sh` only if the sshd drop-in is changed (the tracked drop-in already contains it).
4. Accept: `sudo scripts/install_wsl_gs.sh --check` reports `RESULT: live system matches repository`, then §10.

CAUTION: This repository contains the WFB-NG GS key and the cluster SSH private key. The GitHub repository `ArvinVeiyon/WSL_Ground_Station_Pxlabs` must remain **private**.

---

## 1. Scope

1.1 This manual describes a WFB-NG ground station (GS) that runs inside WSL2 on the ground-station laptop. It replicates the functions of the relay station (Raspberry Pi 5, `vind-rly`) so that the drone link can be operated without the relay:

- standalone mode, one local RF adapter (`wifibroadcast@gs`);
- cluster mode, the local adapter plus the CPE610 OpenWrt node (`wifibroadcast-cluster@gs`);
- SSH forward to the drone companion computer (relay equivalent: `ssh-tunnel-to-companion.service`);
- control from G-Control through the same tools the relay provides (`wfb-rlyctl`, `wfb-cfg-apply`).

1.2 The WSL2 GS and the relay are alternatives. They use the same GS key and the same RF adapter model; only one is operated at a time.

CAUTION: Both ground stations hold `gs.key` and can transmit the uplink (MAVLink, tunnel). Do not run the relay and the WSL2 GS on the air at the same time.

---

## 2. System Overview

```
                 ┌───────────────────── Windows 11 host (Nilan-PC) ──────────────────────┐
  Drone          │  G-Control.exe ── UDP 14550 (MAVLink) / UDP 5600 (video)               │
  wfb-ng air ))) │       │  TCP 8103 (WFB JSON stats)  TCP 2200 (GS SSH)  TCP 2222 (drone) │
  ch161 HT20     │       ▼  ── mirrored localhost 127.0.0.1 ──                            │
     ((( ))) ────┼─► AWUS036ACH ─usbipd 2-2─► ┌──────── WSL2 Ubuntu 24.04 ───────────┐     │
                 │                            │ wlx00c0cab6db3b (88XXau_wfb, monitor)│     │
                 │                            │ wfb-server (gs profile)              │     │
                 │                            │ gs-wfb 10.5.5.78/24 ── drone .87     │     │
     ((( ))) ────┼─► CPE610 10.5.7.102 ═eth═► │ eth0 10.5.7.100/24 (cluster)         │     │
   (cluster RX)  │   Realtek Ethernet         └──────────────────────────────────────┘     │
                 └────────────────────────────────────────────────────────────────────────┘
```

2.1 Mode summary

| Item | Standalone | Cluster |
|---|---|---|
| systemd unit | `wifibroadcast@gs.service` (package unit) | `wifibroadcast-cluster@gs.service` (§7.4) |
| RF nodes | `wlx00c0cab6db3b` | `127.0.0.1` → `wlx00c0cab6db3b`; `10.5.7.102` → `phy0-mon0` |
| Config | `/etc/wifibroadcast.cfg` | same file, `[cluster]` section |
| Switch command | `sudo wfb-rlyctl use-standalone` | `sudo wfb-rlyctl use-cluster` |
| Outputs | MAVLink `127.0.0.1:14550`, video `127.0.0.1:5600`, stats TCP `8103`/`8003` | identical |

2.2 Differences from the relay station

| Function | Relay (`vind-rly`) | WSL2 GS |
|---|---|---|
| MAVLink path | `wfb-ng → 127.0.0.1:14560 → mavlink-router → 10.5.6.50:14550 + tracker 127.0.0.1:14551` | `wfb-ng → 127.0.0.1:14560 → mavlink-router v4 → G-Control 127.0.0.1:14550 + tracker 127.0.0.1:14551` (§7.7). Loopback only, TCP server disabled. |
| Video peer | `connect://10.5.6.50:5600` | `connect://127.0.0.1:5600` |
| Tunnel address | `10.5.5.77/24` | `10.5.5.78/24` |
| Companion SSH | autossh `0.0.0.0:2222 → 10.5.5.87:22` (key of `vind-admin`) | socat `127.0.0.1:2222 → 10.5.5.87:22` (no key required) |
| `wifi_txpower` | `3000` (RTL8812EU unit) | `None` (driver default) |
| Cluster server address | relay `eth0` `10.5.7.100` | laptop Realtek Ethernet `10.5.7.100` |
| G-Control login | `vind-admin@10.5.6.101:22` | `pxlabs@127.0.0.1:2200` |

---

## 3. Hardware and Software Baseline

| Item | Value |
|---|---|
| Laptop | Lenovo 82K2 (IdeaPad Gaming 3), 12 threads, 14.2 GB usable RAM |
| Windows | Windows 11; WSL2 distro `Ubuntu-24.04` (Ubuntu 24.04.3 LTS) |
| WSL kernel | `6.6.87.2-microsoft-standard-WSL2` |
| RF adapter | Alfa AWUS036ACH, RTL8812AU, `USB\VID_0BDA&PID_8812`, MAC `00:c0:ca:b6:db:3b`, usbipd BUSID `2-2` |
| RF driver | svpcom `rtl8812au` `v5.2.20` @ `3577999` → module `88XXau_wfb` |
| WFB-NG | svpcom `wfb-ng` @ `5779dbd` (branch `pxlabs-gs-25.4.27`), package `wfb-ng 25.4.27.73344-0~noble` (relay and drone: `25.4.27.73439`, same commit date) |
| usbipd-win | 5.3.0 |
| Cluster node | TP-Link CPE610 v2, OpenWrt, `10.5.7.102`, MAC `3c:6a:d2:66:3b:aa`, monitor `phy0-mon0` |
| Ethernet | Realtek PCIe GbE, MAC `e4:a8:df:c7:63:ae` (WSL interface name `eth0` at time of writing) |
| Second USB Wi-Fi | MT7612U, BUSID `3-1` — not used, not bound |

---

## 4. Addressing and Port Reference

This table is authoritative for the WSL2 GS.

| Endpoint | Address | Protocol | Bound by | Consumer |
|---|---|---|---|---|
| MAVLink from WFB | `127.0.0.1:14560` | UDP | mavlink-routerd (server) | wfb-server `gs_mavlink` peer |
| MAVLink out | `127.0.0.1:14550` | UDP | mavlink-routerd (client) | G-Control (two-way) |
| MAVLink to tracker | `127.0.0.1:14551` | UDP | mavlink-routerd (client) | antenna tracker bridge (receive) |
| Tracker control socket | `127.0.0.1:7411` | TCP | antenna tracker bridge | `tracker` CLI |
| Tracker viewer | `0.0.0.0:8090` | HTTP | `tracker_view.py` (started by hand) | browser on Windows |
| Tracker Pico link | `127.0.0.1:2323` (BLE helper), ESP on local /24 `:2323` (auto), `192.168.4.1:2323` | TCP (outbound) | ESP32-S3 on the tracker (§7.8.2) | antenna tracker bridge (`--port socket://…`) |
| Video out | `127.0.0.1:5600` | UDP | wfb-server (`gs_video` peer) | G-Control |
| WFB JSON API | `0.0.0.0:8103` | TCP | wfb-server | G-Control link chips, `wfb-cli`, antenna tracker bridge (signal tracking, read only) |
| WFB stats | `0.0.0.0:8003` | TCP | wfb-server | `wfb-cli gs` |
| GS tunnel | `gs-wfb 10.5.5.78/24` | IP | wfb-server | drone `10.5.5.87` |
| Drone SSH forward | `127.0.0.1:2222` | TCP | `pxlabs-companion-ssh-fwd` | G-Control Companion SSH |
| sshd (cluster) | `127.0.0.1:22` | TCP | sshd | wfb-server `--cluster ssh` (root, key) |
| sshd (G-Control) | `127.0.0.1:2200` | TCP | sshd | G-Control Relay SSH (`pxlabs`, password) |
| Cluster server | `10.5.7.100` UDP `10000`–`10099` | UDP | wfb-server | CPE610 → server |
| Cluster node | `10.5.7.102` UDP `11000`+ | UDP | node `wfb_tx` | server → CPE610 |

NOTE: Windows reaches WSL listeners bound to `127.0.0.1` through mirrored networking (verified for 2200, 2222 and 8103). Windows obtained no SSH banner from WSL `127.0.0.1:22`; port 2200 exists for that reason.

---

## 5. Windows Host Configuration

Perform in order. Steps marked **(Admin)** require PowerShell started with *Run as administrator*; the window title must begin with `Administrator:`. A non-elevated shell fails with `Access is denied` (Windows System Error 5).

### 5.1 WSL configuration

5.1.1 Install `Windows_files/.wslconfig` to `C:\Users\Vinoth Pandiyan\.wslconfig`. Required keys:

| Key | Value | Reason |
|---|---|---|
| `networkingMode` | `mirrored` | WSL shares the Windows network stack; required for localhost access and the cluster Ethernet |
| `hostAddressLoopback` | `true` | loopback between Windows and WSL |
| `memory` / `processors` / `swap` | `5GB` / `8` / `4GB` | prevents the VM starving Windows (§11.1) |

5.1.2 Apply with `wsl --shutdown` from Windows. Verify inside WSL: `free -h` reports approx. 4.8 GiB total and `nproc` reports `8`.

NOTE: Closing the terminal or `wsl --terminate` does not restart the VM and does not apply `.wslconfig`. A successful `wsl --shutdown` terminates every WSL process, including any Claude Code session.

### 5.2 RF adapter pass-through (usbipd-win)

5.2.1 Install usbipd-win 5.3.0.

5.2.2 **(Admin)** Bind once: `usbipd bind --force --busid 2-2`. The stub driver required a physical replug after the forced bind.

5.2.3 **Automatic attach (from rev 1.13).** Run `Windows_files/alfa_autoattach_task.ps1` once, in a normal (not elevated) PowerShell as the operator account:

```powershell
powershell -ExecutionPolicy Bypass -File alfa_autoattach_task.ps1
```

It registers the per-user logon task **`PXLABS Alfa auto-attach`**, which runs, hidden (`conhost --headless`):

```
usbipd attach --wsl --hardware-id 0bda:8812 --auto-attach
```

usbipd then attaches the card at logon (starting WSL if needed) and re-attaches it after every WSL restart, replug or USB reset. The task restarts every minute if it stops (`RestartCount 999`). Registered and verified on this host 2026-11-27 11:15 UTC (state `Running`, `usbipd list` → `2-2 … Attached`). Remove with `Unregister-ScheduledTask -TaskName 'PXLABS Alfa auto-attach' -Confirm:$false`.

5.2.4 Manual attach (fallback, no administrator rights required; may be run from WSL):

```bash
"/mnt/c/Program Files/usbipd-win/usbipd.exe" attach --wsl --busid 2-2
```

NOTE: The first attach after a replug can fail at USB SetAddress: the command exits without error but `lsusb` shows no `0bda:8812`. Repeat the command once (seen again 2026-11-27).

NOTE: Before rev 1.13 the card was not attached after a WSL start, so the WFB server, the MAVLink feed to G-Control and the tracker bridge did not come up (2026-11-27, §11.19).

### 5.3 Cluster Ethernet (cluster mode only)

5.3.1 **(Admin)** Assign the cluster server address to the Realtek adapter:

```powershell
New-NetIPAddress -InterfaceAlias "Ethernet" -IPAddress 10.5.7.100 -PrefixLength 24
```

5.3.2 **(Admin)** Permit inbound cluster UDP into WSL (Hyper-V firewall; WSL VM creator ID):

```powershell
New-NetFirewallHyperVRule -Name PXLABS-WFB-Cluster -DisplayName "PXLABS WFB cluster" -Direction Inbound -VMCreatorId '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}' -Protocol UDP -LocalPorts 10000-10099 -Action Allow
```

5.3.3 Verify: `ping 10.5.7.102` from Windows replies.

NOTE: The Realtek adapter also carries `192.168.137.1` (Windows Internet Connection Sharing). Mirrored networking carried only that address into WSL, not `10.5.7.100`. The cluster unit corrects this at every start (§7.6).

### 5.4 G-Control configuration directory (installed build v3.3.1)

5.4.1 **(Admin)** G-Control v3.3.1 writes its settings to `C:\Program Files\G-Control\config\ssh_config.json`, which is read-only for standard users. Grant Users modify rights:

```powershell
icacls "C:\Program Files\G-Control\config" /grant "*S-1-5-32-545:(OI)(CI)M"
```

Without this step every Connection Control *Save* fails with `PermissionError: [Errno 13]`.

### 5.5 Live link view launcher

5.5.1 Install `Windows_files/wfb-cli.bat` to `C:\Users\Public\wfb-cli.bat`. It opens a console running `wfb-cli gs` in distro `Ubuntu-24.04`.

---

## 6. WSL Build Procedure

Variables used in this section:

```bash
W=$HOME/wfb
KREL=6.6.87.2-microsoft-standard-WSL2
SAFEPATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
```

CAUTION: The Windows directories appended to the WSL `PATH` contain `(x86)` and break `make` recipes. Run every build with `env PATH=$SAFEPATH`.

CAUTION: Limit parallel jobs to `-j4`. A `-j12` kernel build grew the VM to approx. 6.7 GB and drove Windows to 92 % memory use (§11.1).

NOTE: `prebuilt/` holds the driver and package produced by this procedure (`SHA256SUMS`). `scripts/install_wsl_gs.sh` installs them when the running kernel is `6.6.87.2-microsoft-standard-WSL2`; §6.2–§6.4 are needed only for another kernel or a different WFB-NG revision.

| File | SHA-256 |
|---|---|
| `88XXau_wfb-6.6.87.2-microsoft-standard-WSL2.ko` | `2f1d9194f1a2ee54403c9d3d75201a1cbecc9134ad0e499296bb3b3046e6711c` |
| `wfb-ng_25.4.27.73344-0~noble_amd64.deb` | `97c5d8c1de19db5bbf2eca4d05ad70ae69525fef30d5b7c28e36caf988f7fb16` |

### 6.1 Build dependencies

```bash
sudo apt-get install -y build-essential flex bison libssl-dev libelf-dev bc dwarves cpio git usbutils iw wireless-tools \
  python3-dev python3-all python3-all-dev libpcap-dev libsodium-dev libevent-dev python3-pip python3-pyroute2 \
  python3-msgpack python3-twisted python3-serial python3-jinja2 virtualenv debhelper dh-python fakeroot socat \
  libgstrtspserver-1.0-dev rsync
```

### 6.2 Kernel tree (for `Module.symvers`)

The WSL kernel is built with `CONFIG_MODVERSIONS=y`; an out-of-tree module needs a full build to obtain `Module.symvers`.

```bash
cd $W && git clone --depth 1 -b linux-msft-wsl-6.6.87.2 https://github.com/microsoft/WSL2-Linux-Kernel.git wsl-kernel
cd $W/wsl-kernel && zcat /proc/config.gz > .config && make olddefconfig
env PATH=$SAFEPATH make -j4 LOCALVERSION= > $W/kbuild.log 2>&1
make -s kernelrelease LOCALVERSION=        # must print $KREL exactly (no trailing '+')
```

### 6.3 RF driver

```bash
cd $W && git clone https://github.com/svpcom/rtl8812au.git && cd rtl8812au   # v5.2.20 @ 3577999
env PATH=$SAFEPATH make -j4 KSRC=$W/wsl-kernel KVER=$KREL > $W/drvbuild.log 2>&1
sudo install -D -m 644 88XXau_wfb.ko /usr/local/lib/pxlabs/88XXau_wfb-$KREL.ko         # persistent copy
sudo install -D -m 644 88XXau_wfb.ko /lib/modules/$KREL/extra/88XXau_wfb.ko && sudo depmod -a
sudo install -m 644 System_files/etc/modules-load.d/wfb-8812au.conf /etc/modules-load.d/   # from this repo
sudo install -m 755 System_files/usr/local/sbin/pxlabs-wfb-driver /usr/local/sbin/
sudo install -m 644 System_files/etc/systemd/system/pxlabs-wfb-driver.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now pxlabs-wfb-driver.service
sudo sh -c 'echo 3 > /proc/sys/vm/drop_caches'
```

### 6.4 WFB-NG package

```bash
cd $W && git clone https://github.com/svpcom/wfb-ng.git && cd wfb-ng
git checkout -b pxlabs-gs-25.4.27 5779dbd
rm -rf env && env PATH=$SAFEPATH make deb > $W/wfbbuild.log 2>&1
sudo apt-get install -y ./deb_dist/wfb-ng_25.4.27.73344-0~noble_amd64.deb
```

CAUTION: A WSL kernel update invalidates the driver. Repeat §6.2 and §6.3 for the new kernel release.

NOTE: WSL mounts `/lib/modules/$KREL` as an overlay that is reset at every WSL start, so a module installed there does not survive a restart (§11.16). The persistent copy is `/usr/local/lib/pxlabs/88XXau_wfb-$KREL.ko`. `pxlabs-wfb-driver.service` (oneshot, before both WFB units) copies it back, runs `depmod` and loads `88XXau_wfb` at every start. `wfb-8812au.conf` therefore lists only `cfg80211`. The service never fails the boot; on a kernel without a matching driver it logs `no driver for kernel …`.

---

## 7. WSL Installation

Variables used in this section:

```bash
REPO=$HOME/wfb/WSL_Ground_Station_Pxlabs
SF=$REPO/System_files
RELAY=$HOME/wfb/relay          # clone of git@github.com:ArvinVeiyon/Relay_Station_Pxlabs.git
```

`sudo scripts/install_wsl_gs.sh` performs §7.1–§7.8 from `System_files/` (and the prebuilt part of §6). The individual steps below are the reference for that script and for manual recovery.

NOTE: Run the root steps of this section as one script (`sudo bash <script>`). Piping a password into `sudo -S` while a heredoc feeds `sudo tee` writes the password into the target file once sudo credentials are cached.

### 7.1 WFB-NG configuration

```bash
sudo install -m 644 $SF/etc/wifibroadcast.cfg /etc/wifibroadcast.cfg
sudo install -m 644 $SF/etc/wifibroadcast-cluster-localtest.cfg /etc/wifibroadcast-cluster-localtest.cfg
```

`/etc/default/wifibroadcast` is the package default (`WFB_NICS="$(wfb-nics)"`, auto-detect).

| Section | WSL value | Note |
|---|---|---|
| `[common]` | ch `161`, region `BO`, `wifi_txpower = None`, `radio_mtu 1445`, `set_nm_unmanaged = False` | no NetworkManager in WSL |
| `[base]` | BW `20`, `stbc 1`, `ldpc 1`, `mcs_index 1` | from relay |
| streams FEC | video 8/12, mavlink 1/3, tunnel 2/4 delay 500 | from relay |
| `[gs_video]` / `[gs_mavlink]` | `connect://127.0.0.1:5600` / `:14560` | MAVLink goes through mavlink-router (§7.7) |
| `[gs_tunnel]` | `gs-wfb 10.5.5.78/24`, `default_route = False` | |
| `[cluster]` | relay block (system_relay.md §6) with `ssh_key = /home/pxlabs/.ssh/wfb_cluster_ed25519`, `server_address = 10.5.7.100` | |

NOTE: G-Control switches modes by editing `/etc/wifibroadcast.cfg` in place (newer builds apply a cluster RF baseline). After such a change the live file is the reference; re-run §12.1 to capture it.

### 7.2 Keys

Keys are tracked in this repository, byte-identical to `Relay_Station_Pxlabs` (verified with `cmp`, 2026-11-21):

| Repository file | Installed as | Mode | Relay origin |
|---|---|---|---|
| `System_files/etc/gs.key` | `/etc/gs.key` | 600 root | `System_files/etc/gs.key` |
| `System_files/home/pxlabs/.ssh/wfb_cluster_ed25519` | `/home/pxlabs/.ssh/wfb_cluster_ed25519` | 600 pxlabs | `System_files/home/vind-admin/.ssh/wfb_cluster_ed25519` |
| `System_files/home/pxlabs/.ssh/wfb_cluster_ed25519.pub` | same path `.pub` | 644 pxlabs | derived (`ssh-keygen -y`) |
| `System_files/root/.ssh/authorized_keys` | `/root/.ssh/authorized_keys` | 600 root | cluster public key, `from="127.0.0.1"` |

`drone.key` is not required on a ground station and is not tracked. Master copies of all keys, including `drone.key` for vehicles: [`Relay_Station_Pxlabs`](https://github.com/ArvinVeiyon/Relay_Station_Pxlabs), `System_files/` (<https://github.com/ArvinVeiyon/Relay_Station_Pxlabs/tree/master>, WSL clone `/home/pxlabs/wfb/relay`). Key custody table: `NEW_SYSTEM_SETUP.md` §3A.

```bash
sudo install -m 600 $SF/etc/gs.key /etc/gs.key
install -m 600 $SF/home/pxlabs/.ssh/wfb_cluster_ed25519 $HOME/.ssh/wfb_cluster_ed25519
install -m 644 $SF/home/pxlabs/.ssh/wfb_cluster_ed25519.pub $HOME/.ssh/wfb_cluster_ed25519.pub
```

Evidence of a correct `gs.key`: the journal reports `New session detected [mavlink rx]` and `[tunnel rx]` once the drone transmits.

### 7.3 sshd for cluster mode and G-Control

7.3.1 WFB-NG 25.4.27 `--cluster ssh` opens an SSH session to every node, including `127.0.0.1`, as `ssh_user` (root). `SSHClientProtocol` assigns `self.port = 22` and ignores `ssh_port`; sshd must therefore listen on port 22.

```bash
sudo apt-get install -y openssh-server
sudo install -m 644 $SF/etc/ssh/sshd_config.d/10-pxlabs-wfb-cluster.conf /etc/ssh/sshd_config.d/
sudo systemctl disable --now ssh.socket            # socket activation ignores ListenAddress
sudo systemctl enable --now ssh.service
sudo chmod 700 /root                                # sshd refuses keys if /root is group/world writable
sudo install -d -m 700 /root/.ssh
sudo install -m 600 $SF/root/.ssh/authorized_keys /root/.ssh/authorized_keys
```

7.3.2 Resulting policy (`10-pxlabs-wfb-cluster.conf`):

| Listener | Users | Authentication |
|---|---|---|
| `127.0.0.1:22`, `127.0.0.1:2200` | root | public key only, restricted `from="127.0.0.1"` |
| same | `pxlabs` | password permitted from `127.0.0.1` only (`Match User pxlabs Address 127.0.0.1`) |
| same | all others | public key only |

CAUTION: Never bind sshd to `0.0.0.0` on this host. Mirrored networking would expose it on every Windows network adapter.

NOTE: The `pxlabs` password section is applied by `scripts/gcontrol-ssh.sh`, run by the operator (`wsl -u root sh scripts/gcontrol-ssh.sh` from PowerShell). It backs up the drop-in and restores it if `sshd -t` fails.

### 7.4 Relay control tools and cluster unit

```bash
sudo install -m 644 $SF/etc/systemd/system/wifibroadcast-cluster@.service /etc/systemd/system/
sudo install -m 755 $SF/usr/local/sbin/wfb-rlyctl /usr/local/sbin/
sudo install -m 755 $SF/usr/local/sbin/wfb-cfg-apply /usr/local/sbin/
```

These three files are unmodified copies from `Relay_Station_Pxlabs`, so that G-Control drives both ground stations identically.

### 7.5 Companion SSH forward

```bash
sudo install -m 644 $SF/etc/systemd/system/pxlabs-companion-ssh-fwd.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now pxlabs-companion-ssh-fwd.service
```

The unit runs in both modes; both bring up `gs-wfb`. It forwards TCP only and requires no key on the drone.

### 7.6 Cluster Ethernet address helper

```bash
sudo install -m 755 $SF/usr/local/sbin/pxlabs-cluster-eth /usr/local/sbin/
sudo install -D -m 644 $SF/etc/systemd/system/wifibroadcast-cluster@gs.service.d/10-pxlabs-eth.conf \
  /etc/systemd/system/wifibroadcast-cluster@gs.service.d/10-pxlabs-eth.conf
sudo systemctl daemon-reload
```

`pxlabs-cluster-eth` locates the Realtek interface by MAC `e4:a8:df:c7:63:ae` and adds `10.5.7.100/24` if absent, then pins the source of the `10.5.7.0/24` route to `10.5.7.100` (`ip route replace 10.5.7.0/24 dev <if> src 10.5.7.100 metric 291`). It runs as `ExecStartPre=-` and never fails the unit.

### 7.7 MAVLink router

Provides the antenna tracker feed (UDP 14551) next to G-Control, as on the relay. Built from `https://github.com/mavlink-router/mavlink-router` tag `v4` (`meson setup build . --buildtype=release && ninja -C build`); the binary is in `prebuilt/mavlink-routerd-v4`.

```bash
sudo install -m 755 $REPO/prebuilt/mavlink-routerd-v4 /usr/bin/mavlink-routerd
sudo install -D -m 644 $SF/etc/mavlink-router/main.conf /etc/mavlink-router/main.conf
sudo install -m 644 $SF/etc/systemd/system/mavlink.router.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now mavlink.router.service
```

The unit name matches the relay. `[gs_mavlink] peer` in `/etc/wifibroadcast.cfg` must be `connect://127.0.0.1:14560`; restart the active WFB unit after changing it. Expected journal lines: `Opened UDP Server [8]WFB-input: 127.0.0.1:14560`, `Opened UDP Client …GControl: 127.0.0.1:14550`, `…tracker: 127.0.0.1:14551`.

### 7.8 Antenna tracker bridge

The bridge aims the tracker from the MAVLink feed of §7.7 and drives the tracker's Pico 2 over Wi-Fi through the ESP32-S3 on the tracker head. Tracker hardware, firmware, ESP32-S3 bridge and the bridge source are owned by `PXLABS_Antenna-Tracker` (`docs/WIRING_AND_BRINGUP.md`, `docs/ANTENNA_TRACKER.md`); this section covers only the deployment on this host.

| Item | Location on this host | Source |
|---|---|---|
| Bridge code | `/home/pxlabs/antenna_tracker/` (`antenna_tracker_bridge.py`, `pico_ota.py`, `signal_track.py`, `aim_mode.py`, `tracker`, `tracker_view.py`, `tracker_route.py`, `VERSION`) | `PXLABS_Antenna-Tracker` release tag `v1.3.0-rc2` (bridge code identical to `v1.3.0-test10`), installed by `install_wsl_gs.sh` |
| Tracker repository clone | `/home/pxlabs/PXLABS_Antenna-Tracker` | `git@github.com:ArvinVeiyon/PXLABS_Antenna-Tracker.git` |
| Service | `/etc/systemd/system/antenna-tracker.service` | `System_files/` |
| Wi-Fi link drop-in | `/etc/systemd/system/antenna-tracker.service.d/wifi.conf` (`--port socket://127.0.0.1:2323,socket://auto:2323,socket://192.168.4.1:2323`, §7.8.2) | `System_files/` |
| CLI | `/usr/local/bin/tracker` | `relay_bridge/tracker` at the pinned tag, installed by `install_wsl_gs.sh` (until rev 1.9 a separate `System_files/` copy, which went stale) |
| Magnetometer calibration and mounting angle `k` | `/home/pxlabs/.tracker_mag_cal.json` | `System_files/` (unit-specific; recreate per tracker `WIRING_AND_BRINGUP.md` §8.2–8.3 after a sensor change) |
| Home position | `/home/pxlabs/.tracker_home.json` | not tracked (site-specific, set with `tracker home`) |

Installation (performed by `sudo scripts/install_wsl_gs.sh`):

```bash
git clone git@github.com:ArvinVeiyon/PXLABS_Antenna-Tracker.git /home/pxlabs/PXLABS_Antenna-Tracker
sudo $REPO/scripts/install_wsl_gs.sh        # deploys v1.3.0-rc2 into /home/pxlabs/antenna_tracker
```

Python dependencies (`pyserial`, `pymavlink`) are installed for user `pxlabs`; user `pxlabs` is in group `dialout` for the USB fallback.

To change the bridge version, set `TRACKER_TAG` in `scripts/install_wsl_gs.sh`, re-run the installer and commit.

7.8.1 **Signal tracking (from `v1.3.0-test8`).** The bridge reads the WFB-NG JSON stats API (`127.0.0.1:8103`, §4) and uses the RSSI of the CPE610 cluster node `10.5.7.102` to correct and, without GPS, replace the GPS aim (tracker `docs/WIRING_AND_BRINGUP.md` §8.5, `docs/SOFTWARE_DESIGN_DESCRIPTION.md` §5.9). Defaults need no change to `wifi.conf`: `--signal on --signal-stats 127.0.0.1:8103 --signal-node 10.5.7.102 --signal-metric rssi`. Signal tracking works only in **cluster mode** with the CPE610 present; in standalone mode (or with the CPE610 absent) the bridge tracks by GPS only. The AWUS036ACH reports a constant RSSI of 16 and is not on the tracker; it is not a signal source.

NOTE: The service is enabled with `WantedBy=wifibroadcast-cluster@gs.service` and is deliberately not `PartOf` it: a cluster restart must not restart the bridge, because a bridge restart clears zero and alignment. After a bridge-only restart use `tracker zero keep`.

NOTE: USB fallback: remove `wifi.conf`, `sudo systemctl daemon-reload`, attach the Pico (`usbipd.exe attach --wsl --busid 3-3`), restart the service. The bridge then uses `/dev/ttyACM0`.

7.8.2 **Field link (from `v1.3.0-test9`).** `wifi.conf` gives the bridge three links, tried in order on every (re)connect (tracker `docs/WIRING_AND_BRINGUP.md` §7.2, §7.5, §7.6):

| Order | Port | Used when |
|---|---|---|
| 1 | `socket://127.0.0.1:2323` | Windows `BLE_LINK.bat` is running and the BLE link to the ESP32-S3 is up (it listens only while BLE is connected). WSL mirrored networking makes the Windows listener reachable on `127.0.0.1` |
| 2 | `socket://auto:2323` | ESP32-S3 has joined the same Wi-Fi as the laptop (home router, phone hotspot, field router). The bridge sweeps the local /24 for the ESP setup page (`PXLABS tracker`, ~2.4 s) |
| 3 | `socket://192.168.4.1:2323` | Laptop has joined the ESP access point `PXLABS-TRACKER` (last resort: the laptop then has no internet) |

NOTE: A DHCP reservation for the ESP32-S3 is no longer required. The former fixed address `192.168.1.149` (lease on network `Nilan`, MAC `7c:4f:ad:15:33:d0`) is found by `auto`.

### 7.9 RF card start-up settle and deaf-card watchdog

7.9.1 **Fault.** After a WSL start or a USB/IP re-attach the AWUS036ACH can go *deaf*: it stays attached, in monitor mode on ch161 and keeps receiving other Wi-Fi (legacy 12 Mb/s frames), but receives no WFB frames (MCS 1) from the drone. Each WFB start shows a burst of 40–90 packets, then the `:8103` counters stay flat. Seen 2026-11-28 and 2026-11-29 (§11.23).

CAUTION: Foreign Wi-Fi frames on the card do **not** prove the card is healthy. Count WFB frames (`SA:57:42:…`), §11.23.

7.9.2 **Components (rev 1.14).**

| Item | Location | Function |
|---|---|---|
| Settle wait | `/usr/local/sbin/pxlabs-wfb-card-settle`, `ExecStartPre=-` in `/etc/systemd/system/wifibroadcast@gs.service.d/05-pxlabs-settle.conf` and `wifibroadcast-cluster@gs.service.d/05-pxlabs-settle.conf` | Delays WFB start until `wlx00c0cab6db3b` has existed for 10 s (sysfs ctime), max 60 s; never fails the unit. No delay for a card attached earlier. |
| Driver reload | `pxlabs-wfb-driver --reload` = `sudo systemctl reload pxlabs-wfb-driver` | Stops the running WFB unit, `rmmod`/`modprobe 88XXau_wfb`, starts it again. `systemctl restart pxlabs-wfb-driver` only re-runs `modprobe`, a no-op while the module is loaded. |
| Watchdog | `/usr/local/sbin/pxlabs-wfb-watchdog`, `/etc/systemd/system/pxlabs-wfb-watchdog.service` | Reads `127.0.0.1:8103` once per second, counts local-card `pkt_recv` (cluster: node `7F000001`). Triggers: CPE610 hears the drone while the local card is silent 15 s; local card heard WFB then silent 15 s; nothing for 60 s after start. Recovery cycle: restart, restart, stop + USB replug + start; back-off 20 s → 300 s; reset after 30 s of local packets. |
| Manual replug | `sudo pxlabs-wfb-watchdog --replug` | Stops WFB, `usbipd.exe detach` (the §5.2.3 task re-attaches), starts WFB. |

7.9.3 **Log-only.** The unit sets `Environment=WD_ACT=0`: the watchdog logs `LOG-ONLY would run recovery …` and acts on nothing. Enabled acting on the live link on 2026-11-29 08:10 UTC it restarted WFB twice and replugged the card within 2 min and the link was down afterwards (§11.23). Acting (`WD_ACT=1` in a drop-in) requires §10 item 31 to pass and the operator's agreement. Its restart and replug actions are not a verified fix (§11.23).

```bash
journalctl -u pxlabs-wfb-watchdog -f                 # decisions, LOG-ONLY lines
sudo touch /run/pxlabs-wfb-watchdog.pause            # suspend (cleared at WSL start)
```

### 7.10 WFB Tool: adapter selection, link debug and G-Control profile

7.10.1 **Purpose.** Use another whitelisted USB adapter for the standalone ground station (for example, to bench-test another vehicle) without editing files, and switch G-Control between the Relay Station and this laptop's WSL ground station. All PXLABS vehicles use the same WFB-NG keypair (`gs.key` / `drone.key`, §7.2) and channel, so a vehicle change needs no key or channel change.

7.10.2 **Rules.**

- Only adapters on the whitelist (USB VID:PID) are attached to WSL. Default `0bda:8812` (RTL8812AU), the only wfb-ng driver built for this WSL kernel (§6.2) and the same ID the §5.2.3 auto-attach task uses. Other adapters stay on Windows. Whitelisting is by VID:PID because AWUS036ACH units report the same USB serial (`123456`).
- Cluster mode is never changed. The selection is written to `/etc/pxlabs/wfb-standalone.env`, which only `wifibroadcast@gs` reads (drop-in `20-pxlabs-adapter.conf`). `/etc/wifibroadcast.cfg` is not edited. `select` and `restart` are refused while `wifibroadcast-cluster@gs` is active. The cluster local node keeps its configured card (`wlx00c0cab6db3b`); `status` warns when that card is not attached.

| Item | Path | Function |
|---|---|---|
| Helper (root) | `/usr/local/sbin/pxlabs-wfb-adapter` | `status [--json]`: cards, mode, selection, running cards, channel, `gs.key` SHA-256 prefix, warnings. `select auto` or `select <wlx…>`: writes the env file, restarts standalone if it runs. `restart`. |
| Standalone drop-in | `/etc/systemd/system/wifibroadcast@gs.service.d/20-pxlabs-adapter.conf` | `EnvironmentFile=-/etc/pxlabs/wfb-standalone.env` (read last, so its `WFB_NICS` overrides `$(wfb-nics)`) |
| Selection (host state, not tracked) | `/etc/pxlabs/wfb-standalone.env` | `WFB_NICS="<wlx…>"` + `PXLABS_WFB_WLAN=<first card>`, or `PXLABS_WFB_WLAN=auto` only |
| Settle | `/usr/local/sbin/pxlabs-wfb-card-settle` | Waits for `$1`, else `PXLABS_WFB_WLAN` (standalone; `auto` = first wfb-ng card), else `wlx00c0cab6db3b` (cluster path unchanged) |
| Operator UI | **PXLABS WFB Tool** `tools/wfb_tool/wfb_tool.py` (core `wfb_core.py`, tests `test_wfb_tool.py`), launcher `Windows_files/wfb-tool.bat` (Windows Python 3.11 + PyQt5). Separate from the antenna tracker software | Tabs: **Link** (live `:8103` per-stream pkt/out/lost/dec-err/FEC/RSSI with a verdict line), **Adapters** (USB list + whitelist, Attach / Detach / Share (admin, UAC, once per adapter); standalone card + restart via `wsl.exe -d Ubuntu-24.04 -u root pxlabs-wfb-adapter`), **G-Control** (profile write), **Diagnostics** (read-only: WFB journal, `iw dev`, dmesg, unit status) |

7.10.3 **G-Control profiles** (`C:\Program Files\G-Control\config\ssh_config.json`; other keys kept, previous file saved as `ssh_config.json.bak`; passwords are not written, they stay in Windows Credential Manager per user name). Restart G-Control after a write.

| Profile | Companion SSH | Relay SSH | Use |
|---|---|---|---|
| Relay | `10.5.6.101:2222` `roz` | `10.5.6.101:22` `vind-admin` | Laptop on the Relay Station Wi-Fi (relay pass-through) |
| Direct | `127.0.0.1:2222` `roz` | `127.0.0.1:2200` `pxlabs` | This laptop's WSL ground station (§7.3, §7.5) |

```bash
sudo pxlabs-wfb-adapter status                        # human-readable JSON
sudo pxlabs-wfb-adapter select wlx00c0cab6db1a        # standalone on this card only
sudo pxlabs-wfb-adapter select auto                   # back to every wfb-ng card
```

NOTE: `pxlabs-wfb-driver` (§7.9) and the log-only watchdog still name `wlx00c0cab6db3b`. With another card the watchdog reports the card absent; it acts on nothing (log-only).

---

## 8. Operation

### 8.1 Start-up after a WSL start

8.1.1 From rev 1.13 the ground station comes up without operator action, provided the one-time items are in place: Windows task `PXLABS Alfa auto-attach` (§5.2.3), `wifibroadcast.service` enabled (installer), mode chosen once with `wfb-rlyctl` (§8.2), CPE610 powered and on the Realtek port for cluster mode.

| Order | What happens | Owner |
|---|---|---|
| 1 | Windows logon: task attaches the AWUS036ACH to WSL (starts WSL if needed) | §5.2.3 |
| 2 | `pxlabs-wfb-driver.service` restores and loads `88XXau_wfb`; `wlx00c0cab6db3b` appears | §6.3 |
| 2a | Mode unit `ExecStartPre=-pxlabs-wfb-card-settle` waits until the card has been attached 10 s | §7.9 |
| 3 | `wifibroadcast.service` (enabled parent) pulls in the enabled mode unit `wifibroadcast-cluster@gs` | §8.2 |
| 4 | Cluster `ExecStartPre=-/usr/local/sbin/pxlabs-cluster-eth`: adds `10.5.7.100/24` and pins the route source | §7.6 |
| 5 | wfb-server starts both nodes over SSH (`127.0.0.1`, `10.5.7.102`); if the card is not attached yet the unit fails and retries every 5 s | §7.4 |
| 6 | `antenna-tracker.service` (wanted by the cluster unit) starts; `mavlink.router` already runs | §7.7, §7.8 |
| 7 | `pxlabs-wfb-watchdog` (log-only) follows `:8103`; check the link per §11.23 if it logs a deaf card | §7.9 |

8.1.2 Verify:

```bash
iw dev | grep wlx00c0cab6db3b
systemctl is-active wifibroadcast-cluster@gs antenna-tracker mavlink.router
ip route get 10.5.7.102                 # ... src 10.5.7.100
wfb-cli gs                              # [RX: gs mavlink]: antennas 7F000001:* and 0A050766:*
tracker signal                          # "feed": true, "usable": true with the vehicle on
```

8.1.3 The tracker zero does not survive a Pico power cycle; after a bridge-only restart use `tracker zero keep` (tracker `WIRING_AND_BRINGUP.md` §8.4).

CAUTION: `wfb-rlyctl use-standalone` and `use-cluster` **enable** the mode unit (relay behaviour), but the mode unit is `WantedBy=wifibroadcast.service`. Until rev 1.13 the installer did not enable that parent, so the enabled mode never started at boot (2026-11-27, §11.19).

### 8.2 Mode control

| Action | Command |
|---|---|
| Status | `wfb-rlyctl status` |
| Standalone, persistent | `sudo wfb-rlyctl use-standalone` |
| Cluster, persistent | `sudo wfb-rlyctl use-cluster` |
| Standalone, this boot only | `sudo systemctl stop wifibroadcast-cluster@gs && sudo systemctl start wifibroadcast@gs` |
| Cluster, this boot only | `sudo systemctl stop wifibroadcast@gs && sudo systemctl start wifibroadcast-cluster@gs` |
| Logs | `journalctl -u wifibroadcast@gs -u wifibroadcast-cluster@gs -f` |
| Live view | `wfb-cli gs`, or `C:\Users\Public\wfb-cli.bat` |

### 8.3 Local-only cluster test (no CPE610)

Exercises the cluster code path using only the local adapter. The drop-in is in `/run` and disappears at the next WSL start.

```bash
sudo mkdir -p /run/systemd/system/wifibroadcast-cluster@gs.service.d
printf '[Service]\nEnvironment=WIFIBROADCAST_CFG=/etc/wifibroadcast-cluster-localtest.cfg\n' | \
  sudo tee /run/systemd/system/wifibroadcast-cluster@gs.service.d/localtest.conf >/dev/null
sudo systemctl daemon-reload && sudo systemctl stop wifibroadcast@gs && sudo systemctl start wifibroadcast-cluster@gs
# end of test:
sudo rm -rf /run/systemd/system/wifibroadcast-cluster@gs.service.d && sudo systemctl daemon-reload
```

### 8.4 Identifying nodes in the stats feed

In the `:8103` JSON `rx_ant_stats`, the antenna ID carries the node IPv4 address in bits 63–32: `0x7F000001xxxxxxxx` = `127.0.0.1` (local adapter), `0x0A050766xxxxxxxx` = `10.5.7.102` (CPE610).

---

## 9. G-Control Integration (installed build v3.3.1, 2026-07-27)

### 9.1 Connection Control settings for the WSL2 GS

| Section | Field | Value |
|---|---|---|
| Relay SSH | IP / Port / Username | `127.0.0.1` / `2200` / `pxlabs` |
| Companion SSH | Primary IP / Port / Username | `127.0.0.1` / `2222` / `roz` |
| Video | Source / Port | UDP h.264 or h.265 / `5600` |
| MAVLink | — | UDP 14550 auto-connect, no change |

For the relay station, the values are `10.5.6.101` / `22` / `vind-admin` and `10.5.6.101` / `2222` / `roz`.

### 9.2 Credential storage

Passwords are stored in Windows Credential Manager, keyring service `Drone-Control`, one entry per username. The relay password is stored only when *Save* runs with the password field filled in. If it is missing, every relay command fails with `relay password not found`. To store it directly:

```powershell
& "C:\Program Files\G-Control\tools\pxlabs_cli.exe" config set --relay-username pxlabs --relay-password <password>
```

### 9.3 Mode switching

G-Control v3.3.1 calls `pxlabs_cli relay wfb switch --mode <standalone|cluster>`, which runs `sudo wfb-rlyctl use-<mode>` over SSH. The status indicator is derived from `systemctl is-active` of both units. Verified against the WSL2 GS in both directions (§10).

NOTE: The newer source on `PXLABS-integration` (`203e63e`) replaces this with `wfb-config mode-switch` and per-mode RF profiles (`/etc/wfb-profile.<mode>`, cluster baseline STBC 0 / LDPC 0 / MCS 0). It is not in the installed build.

### 9.4 Known limitation

Changing between the relay and the WSL2 GS requires re-entering the Relay SSH and Companion SSH fields. A ground-station profile switch is planned on branch `feature/PXLABS-gs-profile-switch` of `PXLABS_qgroundcontrol`.

---

## 10. Acceptance Checklist

Results recorded 2026-11-21 (UTC).

| # | Check | Command / method | Expected | Result |
|---|---|---|---|---|
| 1 | Adapter attached | `usbipd.exe list` | `2-2 … Attached` | Pass |
| 2 | Driver loaded | `lsmod \| grep 88XXau_wfb` | module listed | Pass |
| 2a | Driver survives a WSL restart | `wsl --shutdown`, start WSL, `journalctl -b -u pxlabs-wfb-driver` | `restored …`, `88XXau_wfb loaded` | **Open** (rev 1.5) |
| 3 | Monitor interface | `iw dev` | `wlx00c0cab6db3b type monitor` | Pass |
| 4 | Key pairing | `journalctl -u wifibroadcast@gs` | `New session detected [mavlink rx]`, `[tunnel rx]` | Pass (04:57:58) |
| 5 | MAVLink output | bind `127.0.0.1:14550` for 3 s | packets received | Pass (1121 / 3 s) |
| 6 | Stats from Windows | `curl.exe telnet://127.0.0.1:8103` | JSON `settings` record | Pass |
| 7 | Drone over tunnel | `ping 10.5.5.87` | replies | Pass |
| 8 | Companion forward | TCP `127.0.0.1:2222` | `SSH-2.0-OpenSSH_9.6p1 Ubuntu` | Pass, both modes |
| 9 | sshd scope | `ss -lnt` | `127.0.0.1:22`, `127.0.0.1:2200` only | Pass |
| 10 | Root key login | `ssh -i ~/.ssh/wfb_cluster_ed25519 root@127.0.0.1` | login | Pass |
| 11 | Local-only cluster | §8.3 | `ssh 127.0.0.1: WFB-ng init done`, sessions detected | Pass (05:16) |
| 12 | CPE610 reachable | `ping 10.5.7.102`, root SSH with cluster key | replies, `phy0-mon0 monitor ch161` | Pass |
| 13 | 2-node cluster | start cluster unit | `init done` for `127.0.0.1` and `10.5.7.102`; both node IDs in `rx_ant_stats` | Pass (05:22) |
| 14 | `:8103` mode flag | JSON `settings` | `"is_cluster": true` in cluster | Pass |
| 15 | G-Control login | sshd journal | `Accepted password for pxlabs from 127.0.0.1` | Pass (05:34) |
| 16 | G-Control status | `pxlabs_cli relay wfb status` | correct active unit reported | Pass |
| 17 | G-Control switch | `pxlabs_cli relay wfb switch --mode standalone` then `cluster` | `OK: … enabled and running`; cluster `init done` ×2 | Pass (05:36) |
| 18 | `.wslconfig` limits | `free -h`, `nproc` | ~4.8 GiB, 8 | **Open** — VM not yet restarted |
| 20 | Tracker MAVLink feed | `pymavlink` listener on `udpin:127.0.0.1:14551`, 8 s | rover messages | Pass (2784 msgs, sys 1; indoors `GPS_RAW_INT` fix 0 → no `GLOBAL_POSITION_INT`) |
| 21 | G-Control via router | G-Control link after reroute | telemetry live | Pass (operator) |
| 22 | Tracker bridge deployed | `sudo scripts/install_wsl_gs.sh --check` | `antenna_tracker … = v1.3.0-rc2` (incl. `pico_ota.py`, `signal_track.py`, `aim_mode.py`), `/usr/local/bin/tracker = v1.3.0-rc2`, `antenna-tracker active` | Partial 2026-11-26 19:00 UTC: installer run with `v1.3.0-test6`; the 5 bridge files and `~/.tracker_mag_cal.json` (2026-11-26, `plane`) verified equal to the tag / repository; bridge active and connected to the Pico (`VER v6.4`). `/usr/local/bin/tracker` was the stale `System_files/` copy (no `ota` follow-up) — fixed in rev 1.10; re-run the installer, then `--check`. Previous: Pass against `v1.3.0-test5` |
| 23 | Tracker over Wi-Fi | `tracker status` | `reachable True`; journal `Pico 2 connected on socket://…:2323` | Pass (2026-11-22, fixed address). From rev 1.15 re-test with the port list of §7.8.2: **Open** |
| 24 | Tracker sensors | `tracker sensor V`, `tracker sensor I` | `VER v6 …`, `I2C: 0x14 0x68` | Pass (2026-11-22) |
| 25 | North from magnetometer | `tracker north mag` (EL 0) | `OK north offset …`, spread < 3° | Pass (129.8°, spread 0.2°) |
| 26 | ESP32-S3 DHCP reservation | router table | `7c:4f:ad:15:33:d0` → 192.168.1.149 | Not required from rev 1.15 (§7.8.2 `auto`) |
| 27 | Cluster with the CPE610 after the route fix | `ip route get 10.5.7.102`; `wfb-cli gs`; journal | `src 10.5.7.100`; antennas `0A050766:0:0/1` present; no `Exiting with code 1` | Pass 2026-11-27 11:10–11:25 UTC: route `src 10.5.7.100`, CPE610 RSSI 35…60, Diversity 1.33, CPE610 carries 22 of 25 pkt/s uplink, no cluster restart. Before the fix: 4 aborts in 10 min |
| 28 | Alfa auto-attach task | Windows: `Get-ScheduledTask 'PXLABS Alfa auto-attach'`; `usbipd list` | `Running`; `2-2 … Attached` | Pass 2026-11-27 11:15 UTC (registered from WSL, no elevation) |
| 29 | Unattended start-up | `wsl --shutdown`, log on / open WSL, wait 1 min, §8.1.2 | all active, both nodes, `tracker signal` feed true | **Open** — needs the installer run (rev 1.13) and a WSL restart |
| 30 | Tracker signal feed | `tracker signal` | `"feed": true`, node `10.5.7.102` heard | Partial 2026-11-27: bridge `v1.3.0-test8` run by hand on spare ports: `usable: true`, value 50, 20 pkt/s, loss 5 %. Installed service still on `v1.3.0-test7` until the installer is run |
| 31 | Watchdog log-only verification | `journalctl -u pxlabs-wfb-watchdog` over normal use incl. one real deaf-card event, compared with the operator's link state | every `deaf card suspected` line matches a real outage; no line while the link is good | **Open** — watchdog disabled 2026-11-29 08:12 UTC; to be enabled log-only by the installer |
| 32 | Deaf-card recovery | §11.23 procedure on a real deaf-card event | WFB frames at ~330 /s, all three sessions `out` > 0 after the capture ends | Partial 2026-11-29: worked 08:00 and 08:16 UTC; mechanism unproven |
| 33 | Adapter selection, standalone | WFB Tool → Adapters: select a card, Apply; `sudo pxlabs-wfb-adapter status` | `running_wlans` = selected card; WFB sessions up (`:8103`) | **Open** |
| 34 | Cluster untouched | With cluster active: WFB Tool Apply / Restart | Refused with "cluster mode is running"; cluster unit and `/etc/wifibroadcast.cfg` unchanged | **Open** |
| 35 | G-Control profile | WFB Tool → G-Control: write Relay, then Direct; restart G-Control each time | `ssh_config.json` = §7.10.3 table; Connection page shows the values; companion SSH works on each path | **Open** |
| 19 | Video | `journalctl` + `:8103` video rx; G-Control video | `New session detected [video rx]` FEC 8/12; picture in G-Control | Pass (05:40:48; approx. 190 pkt/s out, 15 lost of 217 658; picture confirmed by operator) |

---

## 11. Known Issues and Troubleshooting

| # | Symptom | Cause | Resolution |
|---|---|---|---|
| 11.1 | Windows at 92 % memory, PowerShell frozen during build | kernel `make -j12` grew the VM to approx. 6.7 GB | `.wslconfig` limits (§5.1); `-j4`; `drop_caches` after builds |
| 11.2 | `make deb` fails in the shell | Windows `PATH` entries containing `(x86)` | `env PATH=$SAFEPATH` (§6) |
| 11.3 | Module version mismatch / kernel release ends in `+` | build without `LOCALVERSION=` | rebuild with `LOCALVERSION=` (§6.2) |
| 11.4 | `powershell.exe` launched from WSL hangs | interop behaviour | use `cmd.exe /c` from `/mnt/c` |
| 11.5 | `Cluster is empty!` | `[cluster]` block missing or commented | restore from `System_files/etc/wifibroadcast.cfg` |
| 11.6 | Cluster: `Authentication refused: bad ownership or modes for directory /root` | `/root` mode 777 | `chmod 700 /root` |
| 11.7 | sshd on `0.0.0.0:22` despite `ListenAddress` | `ssh.socket` socket activation | disable `ssh.socket`, use `ssh.service` |
| 11.8 | Cluster node `10.5.7.102` unreachable from WSL, reachable from Windows | mirrored networking omitted `10.5.7.100` | `pxlabs-cluster-eth` (§7.6) |
| 11.8a | `10.5.7.100` present on `eth0` but `ssh 10.5.7.102` times out; cluster aborts every ~2 min (`Connection to 10.5.7.102 closed, aborting`); `ip route get 10.5.7.102` shows `src 192.168.137.1` | mirrored `10.5.7.0/24` route has no source address, kernel picks the ICS address; CPE610 cannot reply | `pxlabs-cluster-eth` rev 2026-11-27 pins `src 10.5.7.100` (§7.6). Check: `ping -I 10.5.7.100 10.5.7.102` answers |
| 11.9 | No CPE610 packets at server | Hyper-V firewall blocks inbound UDP | rule §5.3.2 |
| 11.10 | G-Control *Save*: `PermissionError: [Errno 13]` | config under Program Files read-only | §5.4 |
| 11.11 | G-Control mode switch has no effect | relay password not in Credential Manager | §9.2 |
| 11.12 | `New-NetIPAddress` / `New-NetFirewallHyperVRule`: `Access is denied` | non-elevated PowerShell | run as administrator |
| 11.13 | `Unsupported mavlink flags: 0x..` in journal | malformed frame skipped by the stats parser | informational |
| 11.15 | Cluster unit `failed`: `Connection to 10.5.7.102 closed, aborting` | wfb-ng `--cluster ssh` aborts the whole server (local adapter included) when any node's SSH session ends, e.g. CPE610 unplugged or rebooted | restore the node link; the unit restarts after 5 s (`Restart=on-failure`). CAUTION: on the tracker mount the CPE610 Ethernet and power must not drop during rotation |
| 11.16 | After a WSL restart: `install_wsl_gs.sh --check` reports `88XXau_wfb.ko differs or missing`; no monitor interface | WSL resets the `/lib/modules/$KREL` overlay at every start, removing the installed module (found 2026-11-22 after the 01:25 UTC restart) | from rev 1.5 `pxlabs-wfb-driver.service` restores and loads it (§6.3). Before rev 1.5: re-run `sudo scripts/install_wsl_gs.sh` |
| 11.17 | `ssh.service inactive` after a WSL restart | `ssh.service` was started but never enabled; the check tested only `active` | installer enables it; from rev 1.5 the check also reports `ssh.service enabled` |
| 11.18 | Installer stops at `== services`: `Missing privilege separation directory: /run/sshd` | `/run/sshd` exists only after `ssh.service` has started once in the current boot; `sshd -t` requires it | from rev 1.5 the installer creates `/run/sshd` before `sshd -t`; re-run the installer |
| 11.19 | After a Windows/WSL restart: no link in G-Control; `wifibroadcast-cluster@gs` and `antenna-tracker` `inactive (dead)` with no journal entries; `iw dev` empty; `usbipd list` shows `2-2 … Shared (forced)` | (a) the AWUS036ACH is not re-attached after a WSL start; (b) the mode unit is enabled only under `wifibroadcast.service`, which was disabled, so nothing started it (found 2026-11-27) | (a) Windows task §5.2.3; (b) installer rev 1.13 enables `wifibroadcast.service`. Immediate recovery: §5.2.4, then `sudo systemctl start wifibroadcast-cluster@gs antenna-tracker` |
| 11.20 | `wfb-cli gs` shows only `7F000001:*` antennas in cluster mode | the CPE610 is not in the cluster (route source §11.8a, CPE610 unpowered, cable) | check §11.8a first; `journalctl -u wifibroadcast-cluster@gs \| grep 10.5.7.102` must show `WFB-ng init done` and `Listen on 11001 for phy0-mon0` |
| 11.21 | CPE610 RSSI positive (35…60) with SNR 0 | the CPE610 driver reports signal above the noise floor, not dBm | informational; the tracker uses it as a relative value (tracker SDD §5.9.3) |
| 11.22 | CPE610 shows more packet loss than the laptop card on the bench | the 23 dBi antenna overloads the receiver at a few metres | keep the vehicle ≥ 3–5 m away or turn the dish away on the bench; not a fault |
| 11.23 | No link in G-Control; `wifibroadcast@gs` active, card in monitor ch161, `usbipd list` `Attached`; `:8103` counters: one burst of 40–90 packets after start, then flat | **Deaf card** (§7.9.1): the AWUS036ACH receives other Wi-Fi but no WFB frames. Cause unknown (rtl8812au over USB/IP suspected). At each WFB start dmesg shows `entered`/`left`/`entered promiscuous mode` | **Diagnose:** `sudo timeout 10 tcpdump -i wlx00c0cab6db3b -nn -e \| grep -c 57:42` = 0 with the drone on. **Recover (worked 2026-11-29 08:00 and 08:16 UTC):** `sudo systemctl stop wifibroadcast@gs; sudo systemctl start wifibroadcast@gs`, wait until `iw dev wlx00c0cab6db3b info` shows `channel 161`, then **immediately** `sudo timeout 20 tcpdump -i wlx00c0cab6db3b -nn -e > /dev/null`; the link stays up after the capture ends. Did **not** recover it: `systemctl restart pxlabs-wfb-driver` (no reload, §7.9.2), `rmmod`/`modprobe`, USB replug (`pxlabs-wfb-watchdog --replug`), plain restarts. Hypothesis (unproven): the capture's promiscuous reference holds the card through the start-up toggle. If it recurs, try the capture step alone first |
| 11.14 | `curl.exe telnet://127.0.0.1:2200` prints nothing under `timeout` | output lost when the process is killed | test with `ssh.exe -o BatchMode=yes -p 2200 pxlabs@127.0.0.1` (expect `Permission denied (publickey,password)`) |

---

## 12. Maintenance

12.1 Capture live files into the repository after any change on the host:

```bash
sudo $REPO/scripts/system_files_sync.sh && git -C $REPO diff
```

The script copies the paths in `System_files_list.txt` (keys included, permissions preserved) and never commits. Review the diff and commit by hand.

12.2 Verify a host against the repository at any time (read-only): `sudo $REPO/scripts/install_wsl_gs.sh --check`. Recorded 2026-11-21: all 15 files, driver, package and services match. Recorded 2026-11-22 (rev 1.5): all 23 files, persistent driver, driver service, ssh.service and tracker bridge `v1.3.0-test1` match (bridge code identical in `v1.3.0-test2`).

12.3 After a WSL kernel update: rebuild per §6.2–§6.3, then run checklist items 1–3.

12.4 After a G-Control update: re-check §5.4 and §9.2, then run checklist items 15–17.

---

## 13. Revision History

| Rev | Date | Change |
|---|---|---|
| 1.0 | 2026-11-21 | Initial release: standalone and 2-node cluster verified on RF; G-Control v3.3.1 integration verified. |
| 1.1 | 2026-11-21 | Keys tracked (§7.2); `prebuilt/` driver and package with SHA-256 (§6); installer `scripts/install_wsl_gs.sh` with `--check` (§7, §12.2); Windows `setup_host.ps1` (§5); fast-path summary. |
| 1.2 | 2026-11-21 | Checklist item 19 (video) passed. |
| 1.3 | 2026-11-21 | mavlink-router v4 MAVLink fan-out (§7.7): G-Control 14550 + tracker 14551; checklist items 20–21. |
| 1.4 | 2026-11-22 | Antenna tracker bridge deployment (§7.8): service, Wi-Fi drop-in, CLI, magnetometer calibration file tracked; installer deploys `PXLABS_Antenna-Tracker` tag `v1.3.0-test1`; ports §4; checklist items 22–26. |
| 1.5 | 2026-11-22 | WFB driver persistence across WSL restarts: `pxlabs-wfb-driver.service` + persistent copy in `/usr/local/lib/pxlabs/` (§6.3, §11.16); `ssh.service` enablement checked (§11.17); checklist item 2a. | Installer pins tracker tag `v1.3.0-test2` (bridge code identical to `v1.3.0-test1`); installer creates `/run/sshd` (§11.18); checklist 22 passed.
| 1.6 | 2026-11-22 | Installer pins tracker tag `v1.3.0-test3` (replacement Pico, firmware v6.1 with the ESP32-S3 link on GP16/GP17; bridge code unchanged). |
| 1.7 | 2026-11-22 | Installer pins tracker tag `v1.3.0-test4` (labelled `POS` position reply, firmware v6.2; bridge changed — re-run the installer or restart the service). |
| 1.8 | 2026-11-26 | Installer pins tracker tag `v1.3.0-test5` (firmware v6.4, `tracker ota` Wi-Fi firmware update through the bridge) and deploys the new bridge module `relay_bridge/pico_ota.py`. Installer run 2026-11-26: check 22 pass against `v1.3.0-test5`. |
| 1.9 | 2026-11-26 | Installer pins tracker tag `v1.3.0-test6` (tilt-free magnetometer heading); `System_files/home/pxlabs/.tracker_mag_cal.json` replaced by the 2026-11-26 calibration (`plane` model, no mounting angle `k` yet: run `tracker north mag learn <bearing>` after installation, then copy the file back here). Check 22 to be repeated against `v1.3.0-test6`. |
| 1.10 | 2026-11-26 | `/usr/local/bin/tracker` installed from the pinned tracker tag and checked by `--check` (the `System_files/` copy had not followed `v1.3.0-test5` and was removed; `System_files_list.txt` 22 paths) |
| 1.11 | 2026-11-26 | Installer pins tracker tag `v1.3.0-test7` (axis setup; travel limits saved in `/home/pxlabs/.tracker_limits.json`, unit-specific, not managed by the installer) |
| 1.12 | 2026-11-27 | `pxlabs-cluster-eth` pins the `10.5.7.0/24` route source to `10.5.7.100` (cluster crash-loop with source `192.168.137.1`); troubleshooting 11.8a |
| 1.13 | 2026-11-27 | Unattended start-up: Windows logon task `PXLABS Alfa auto-attach` (`Windows_files/alfa_autoattach_task.ps1`, §5.2.3; manual attach now §5.2.4); installer enables the parent `wifibroadcast.service` and `--check` reports it, the CPE610 route source, the card and the Windows task; §8.1 rewritten (boot sequence, verification). Installer pins tracker tag `v1.3.0-test8` (signal tracking) and deploys `relay_bridge/signal_track.py`; §7.8.1. Port table: `:8103` consumer tracker bridge. Checklist 22 updated, 27–30 added; troubleshooting 11.19–11.22 |
| 1.14 | 2026-11-29 | Deaf AWUS036ACH (§7.9, §11.23): start-up settle wait `pxlabs-wfb-card-settle` (drop-ins for both mode units); `pxlabs-wfb-driver --reload` / `systemctl reload` = real driver reload; watchdog `pxlabs-wfb-watchdog` released **log-only** (`WD_ACT=0`) after the acting version took the live link down on 2026-11-29; manual recovery procedure with the start-up capture. §8.1 steps 2a and 7; checklist 31–32; installer installs and enables the watchdog (log-only) and `--check` reports it. `System_files_list.txt` 27 paths |
| 1.20 | 2026-12-11 | §7.2 points to the master key copies in `Relay_Station_Pxlabs` (WSL clone `/home/pxlabs/wfb/relay`) and `NEW_SYSTEM_SETUP.md` §3A |
| 1.19 | 2026-12-11 | New-laptop procedure `NEW_SYSTEM_SETUP.md` (PXLABS-WSLGS-002) referenced from the fast path; Companion Wi-Fi tool (`tools/companion_wifi/`, `Windows_files/companion-wifi.bat`) added to the repository (experimental) |
| 1.18 | 2026-12-06 | §7.10: PXLABS WFB Tool (debug + configuration window, `tools/wfb_tool/`): live link statistics, standalone adapter selection (`pxlabs-wfb-adapter`, drop-in `20-pxlabs-adapter.conf`, settle follows the selected card), G-Control Relay/Direct profile, read-only WSL diagnostics. Adapter whitelist by USB VID:PID; cluster mode not changed. Checklist 33–35 |
| 1.17 | 2026-12-05 | Installer pins the release tag `v1.3.0-rc2` (bridge files identical to test10; `--check` 2026-12-05: all bridge files = rc2, service active). `System_files` calibration updated to the operator's north learn of 06:50 UTC after the re-zero: k = 10.93 (was 72.24) |
| 1.16 | 2026-12-05 | Installer pins tracker tag `v1.3.0-test10` (aim mode level with height-change alert, tracker `WIRING_AND_BRINGUP.md` §8.6) and deploys `relay_bridge/aim_mode.py`; the aim mode is kept in `~/.tracker_aim.json` (host state, not tracked). `System_files/home/pxlabs/.tracker_mag_cal.json` carries the learned mounting angle k = 72.24 (`b1a9e9d`) |
| 1.15 | 2026-12-05 | Installer pins tracker tag `v1.3.0-test9` (field link). `wifi.conf` port list BLE → Wi-Fi auto-search → ESP access point (§7.8.2); DHCP reservation for the ESP32-S3 no longer required. Port table, checklist 22, 23, 26 updated. Not yet hardware-verified |
