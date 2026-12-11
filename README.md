# WSL_Ground_Station_Pxlabs

WFB-NG ground station running in WSL2 on the PXLABS ground-station laptop. Functional equivalent of
`Relay_Station_Pxlabs` (standalone and cluster mode, companion SSH forward, G-Control control tools),
without the relay hardware.

The governing document is **[system_wsl_gs.md](system_wsl_gs.md)** (PXLABS-WSLGS-001). It contains
the installation procedure, operating instructions and acceptance checklist, and takes precedence
over this file.

## Repository layout

| Path | Content |
|---|---|
| `system_wsl_gs.md` | System reference, installation and operating manual |
| `NEW_SYSTEM_SETUP.md` | **Start here for a new laptop** (PXLABS-WSLGS-002): ordered setup, per-laptop values, operator tools, acceptance |
| `tools/wfb_tool/` | PXLABS WFB Tool (runnable copy: `PXLABS_Projects\Tools\PXLABS_WFB_Tool`) |
| `tools/companion_wifi/` | PXLABS Companion Wi-Fi: WSL CLI, Windows window, companion script + installer (runnable copy: `PXLABS_Projects\Tools\PXLABS_Companion_WiFi`) |
| `System_files/` | Mirror of installed files under `/` in WSL |
| `System_files_list.txt` | Paths captured into `System_files/` |
| `Windows_files/` | Windows-side files (`.wslconfig`, `wfb-cli.bat`) |
| `prebuilt/` | Driver `88XXau_wfb` for kernel 6.6.87.2-microsoft-standard-WSL2 and the wfb-ng 25.4.27 package, with `SHA256SUMS` |
| `scripts/install_wsl_gs.sh` | Installs §6 (prebuilt) + §7; `--check` compares a live host with the repository |
| `Windows_files/setup_host.ps1` | Windows administrator steps of §5 |
| `Windows_files/alfa_autoattach_task.ps1` | Windows logon task that keeps the AWUS036ACH attached to WSL (§5.2.3, not elevated) |
| `scripts/system_files_sync.sh` | Copies live files into `System_files/`; does not commit |
| `scripts/gcontrol-ssh.sh` | Enables the G-Control SSH listener `127.0.0.1:2200` (operator-run) |

## Secrets

Master copies of all keys (including `drone.key` for vehicles) are in the Relay Station repository <https://github.com/ArvinVeiyon/Relay_Station_Pxlabs/tree/master> (WSL clone `/home/pxlabs/wfb/relay`); see `NEW_SYSTEM_SETUP.md` §3A.

This repository contains `gs.key` and the cluster SSH private key (same policy as
`Relay_Station_Pxlabs`). **The GitHub repository must remain private.**
