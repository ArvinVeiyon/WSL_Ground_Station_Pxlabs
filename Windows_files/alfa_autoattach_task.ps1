# [PXLABS] WSL2 ground station — keep the AWUS036ACH attached to WSL (system_wsl_gs.md §5.2.3).
# Registers a per-user logon task "PXLABS Alfa auto-attach" that runs
#   usbipd attach --wsl --hardware-id 0bda:8812 --auto-attach
# usbipd then re-attaches the card after every WSL restart, replug or Windows logon.
# Run ONCE in a normal (NOT elevated) PowerShell as the operator account:
#   powershell -ExecutionPolicy Bypass -File alfa_autoattach_task.ps1
# Prerequisite: the card is bound once (setup_host.ps1, admin: usbipd bind --force --busid 2-2).
# Idempotent: an existing task of the same name is replaced. Remove with:
#   Unregister-ScheduledTask -TaskName 'PXLABS Alfa auto-attach' -Confirm:$false

$ErrorActionPreference = 'Stop'
$usbipd = 'C:\Program Files\usbipd-win\usbipd.exe'
if (-not (Test-Path $usbipd)) { Write-Error 'usbipd-win not installed (§5.2.1)' }

$name   = 'PXLABS Alfa auto-attach'
$action = New-ScheduledTaskAction -Execute 'conhost.exe' `
          -Argument "--headless `"$usbipd`" attach --wsl --hardware-id 0bda:8812 --auto-attach"
$trigger  = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
            -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
            -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings `
    -Principal $principal -Description 'PXLABS: keep the AWUS036ACH (0bda:8812) attached to WSL (system_wsl_gs.md 5.2.3)' `
    -Force | Out-Null
Start-ScheduledTask -TaskName $name
Start-Sleep -Seconds 3
Get-ScheduledTask -TaskName $name | Select-Object TaskName, State | Format-Table -AutoSize
& $usbipd list
