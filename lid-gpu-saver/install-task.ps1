# Registers the "LidGpuSaver" scheduled task: at log on, current user, highest privileges, no time limit,
# runs on battery. Run this from an ELEVATED PowerShell. Remove with uninstall-task.ps1.
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$exe = Join-Path $here 'LidGpuSaver.exe'
if (-not (Test-Path $exe)) { throw "build first: $here\build.ps1" }
$user = "$env:USERDOMAIN\$env:USERNAME"

$action    = New-ScheduledTaskAction -Execute $exe -WorkingDirectory $here
$trigger   = New-ScheduledTaskTrigger -AtLogOn -User $user
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Highest
$settings  = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
               -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -StartWhenAvailable
Register-ScheduledTask -TaskName 'LidGpuSaver' -Action $action -Trigger $trigger -Principal $principal `
    -Settings $settings -Description 'Lid GPU Saver (D:\Tools\desktop-tweaks\lid-gpu-saver)' -Force | Out-Null
Start-ScheduledTask -TaskName 'LidGpuSaver'
Start-Sleep 2
Get-Process LidGpuSaver -ErrorAction SilentlyContinue | Select-Object Id, StartTime
Get-Content (Join-Path $here 'logs\lid-gpu-saver.log') -Tail 4
