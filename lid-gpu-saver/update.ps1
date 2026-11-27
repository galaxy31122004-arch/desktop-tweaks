# Stop the running Lid GPU Saver (it restores everything on exit), rebuild, start the task again.
# Run ELEVATED (the task runs with highest privileges, so a normal shell cannot stop it).
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
Stop-ScheduledTask -TaskName 'LidGpuSaver' -ErrorAction SilentlyContinue
Get-Process LidGpuSaver -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep 1
& nvidia-smi -rgc | Out-Null      # in case it was killed while the lid was closed
& "$here\build.ps1"
Start-ScheduledTask -TaskName 'LidGpuSaver'
Start-Sleep 2
Get-Content (Join-Path $here 'logs\lid-gpu-saver.log') -Tail 4
