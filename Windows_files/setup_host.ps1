# [PXLABS] WSL2 ground station — Windows host setup (system_wsl_gs.md §5).
# Run in PowerShell started with "Run as administrator". Idempotent: existing items are kept.
#   powershell -ExecutionPolicy Bypass -File setup_host.ps1
# Does not install usbipd-win or .wslconfig; see §5.1 and §5.2.

$ErrorActionPreference = 'Stop'
if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Error 'Run this script from an elevated (Administrator) PowerShell.'
}

# §5.2.2 — bind the AWUS036ACH (BUSID 2-2) for WSL pass-through
$usbipd = 'C:\Program Files\usbipd-win\usbipd.exe'
if (Test-Path $usbipd) { & $usbipd bind --force --busid 2-2 } else { Write-Warning 'usbipd-win not installed (§5.2.1)' }

# §5.3.1 — cluster server address on the Realtek Ethernet
if (-not (Get-NetIPAddress -InterfaceAlias 'Ethernet' -IPAddress 10.5.7.100 -ErrorAction SilentlyContinue)) {
    New-NetIPAddress -InterfaceAlias 'Ethernet' -IPAddress 10.5.7.100 -PrefixLength 24 | Out-Null
}

# §5.3.2 — inbound cluster UDP into the WSL VM (Hyper-V firewall)
if (-not (Get-NetFirewallHyperVRule -Name 'PXLABS-WFB-Cluster' -ErrorAction SilentlyContinue)) {
    New-NetFirewallHyperVRule -Name 'PXLABS-WFB-Cluster' -DisplayName 'PXLABS WFB cluster' -Direction Inbound `
        -VMCreatorId '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}' -Protocol UDP -LocalPorts 10000-10099 -Action Allow | Out-Null
}

# §5.4.1 — G-Control v3.3.1 config directory writable by Users
$gcCfg = 'C:\Program Files\G-Control\config'
if (Test-Path $gcCfg) { icacls $gcCfg /grant '*S-1-5-32-545:(OI)(CI)M' | Out-Null }

# §5.5.1 — wfb-cli launcher
Copy-Item -Force (Join-Path $PSScriptRoot 'wfb-cli.bat') 'C:\Users\Public\wfb-cli.bat'

Write-Host 'Verification:'
Get-NetIPAddress -InterfaceAlias 'Ethernet' -AddressFamily IPv4 | Format-Table IPAddress, PrefixLength
Get-NetFirewallHyperVRule -Name 'PXLABS-WFB-Cluster' | Format-Table Name, Enabled, Action
icacls 'C:\Program Files\G-Control\config\ssh_config.json'
