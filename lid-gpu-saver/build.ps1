# Builds LidGpuSaver.exe with the .NET Framework 4 compiler that ships with Windows (no SDK needed).
# -Out <path> builds elsewhere (e.g. to test while the running copy keeps the exe locked).
param([string]$Out)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $Out) { $Out = "$here\LidGpuSaver.exe" }
$csc = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$fw = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
$src = Get-ChildItem "$here\src\*.cs" | ForEach-Object { $_.FullName }
& $csc /nologo /target:winexe /platform:x64 /optimize+ /codepage:65001 `
    "/out:$Out" `
    "/r:$fw\System.Web.Extensions.dll" /r:System.Windows.Forms.dll /r:System.Drawing.dll /r:System.Core.dll `
    $src
if ($LASTEXITCODE -ne 0) { throw "build failed" }
Write-Host "built $Out"
