# Stops Lid GPU Saver (it restores everything on a normal exit) and removes its scheduled task. Run elevated.
$ErrorActionPreference = 'Continue'
Stop-ScheduledTask -TaskName 'LidGpuSaver' -ErrorAction SilentlyContinue
Get-Process LidGpuSaver -ErrorAction SilentlyContinue | ForEach-Object { $_.CloseMainWindow() | Out-Null; Stop-Process -Id $_.Id -Force }
Unregister-ScheduledTask -TaskName 'LidGpuSaver' -Confirm:$false
# A hard kill skips the exit restore; undo GPU clock locking just in case (frozen apps are restored on next start).
& nvidia-smi -rgc
