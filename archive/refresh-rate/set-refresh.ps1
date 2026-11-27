param(
    [int]$Hz = 0,
    [int]$Width = 0,
    [int]$Height = 0
)
# Usage:
#   set-refresh.ps1                       -> print current mode
#   set-refresh.ps1 -Hz 60                -> change refresh rate only
#   set-refresh.ps1 -Width 1920 -Height 1200 -Hz 60

Add-Type @"
using System;
using System.Runtime.InteropServices;
public class Disp {
    [DllImport("user32.dll", CharSet = CharSet.Ansi)]
    public static extern bool EnumDisplaySettings(string dev, int mode, byte[] dm);
    [DllImport("user32.dll", CharSet = CharSet.Ansi)]
    public static extern int ChangeDisplaySettingsEx(string dev, byte[] dm, IntPtr hwnd, int flags, IntPtr lParam);
}
"@

# DEVMODEA is 156 bytes: dmSize @36, dmFields @40, dmPelsWidth @108, dmPelsHeight @112, dmDisplayFrequency @120
Add-Type -AssemblyName System.Windows.Forms
$dev = [System.Windows.Forms.Screen]::PrimaryScreen.DeviceName
$dm = New-Object byte[] 156
[BitConverter]::GetBytes([int16]156).CopyTo($dm, 36)
if (-not [Disp]::EnumDisplaySettings($dev, -1, $dm)) { Write-Output "EnumDisplaySettings failed"; exit 1 }   # -1 = current settings
$curW = [BitConverter]::ToInt32($dm, 108)
$curH = [BitConverter]::ToInt32($dm, 112)
$curHz = [BitConverter]::ToInt32($dm, 120)

if ($Hz -le 0 -and $Width -le 0) { Write-Output "Current: $curW x $curH @ $curHz Hz"; return }
if ($Hz -le 0) { $Hz = $curHz }
if ($Width -le 0) { $Width = $curW; $Height = $curH }
if ($Width -eq $curW -and $Height -eq $curH -and $Hz -eq $curHz) { Write-Output "Already $Width x $Height @ $Hz Hz"; return }

[BitConverter]::GetBytes([int]$Width).CopyTo($dm, 108)
[BitConverter]::GetBytes([int]$Height).CopyTo($dm, 112)
[BitConverter]::GetBytes([int]$Hz).CopyTo($dm, 120)
[BitConverter]::GetBytes([int](0x80000 -bor 0x100000 -bor 0x400000)).CopyTo($dm, 40)   # DM_PELSWIDTH | DM_PELSHEIGHT | DM_DISPLAYFREQUENCY

if ([Disp]::ChangeDisplaySettingsEx($dev, $dm, [IntPtr]::Zero, 2, [IntPtr]::Zero) -ne 0) {   # 2 = CDS_TEST
    Write-Output "Mode $Width x $Height @ $Hz Hz not supported"; exit 1
}
$r = [Disp]::ChangeDisplaySettingsEx($dev, $dm, [IntPtr]::Zero, 1, [IntPtr]::Zero)   # 1 = CDS_UPDATEREGISTRY
if ($r -eq 0) { Write-Output "Changed $curW x $curH @ $curHz Hz -> $Width x $Height @ $Hz Hz" } else { Write-Output "Failed (code $r)" }
