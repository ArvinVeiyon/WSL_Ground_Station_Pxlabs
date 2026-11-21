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
| `System_files/` | Mirror of installed files under `/` in WSL |
| `System_files_list.txt` | Paths captured into `System_files/` |
| `Windows_files/` | Windows-side files (`.wslconfig`, `wfb-cli.bat`) |
| `scripts/system_files_sync.sh` | Copies live files into `System_files/`; does not commit |
| `scripts/gcontrol-ssh.sh` | Enables the G-Control SSH listener `127.0.0.1:2200` (operator-run) |

## Secrets

`gs.key`, `drone.key` and the cluster SSH private key are not stored here. They are installed from
`Relay_Station_Pxlabs` as described in `system_wsl_gs.md` §7.2.
