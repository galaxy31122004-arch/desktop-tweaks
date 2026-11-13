# Lists the 1920-wide display modes the primary screen supports (read-only).
Add-Type @"
using System.Runtime.InteropServices;
public class M {
    [DllImport("user32.dll", CharSet = CharSet.Ansi)]
    public static extern bool EnumDisplaySettings(string dev, int mode, byte[] dm);
}
"@
Add-Type -AssemblyName System.Windows.Forms
$dev = [System.Windows.Forms.Screen]::PrimaryScreen.DeviceName
$seen = @{}
for ($i = 0; ; $i++) {
    $dm = New-Object byte[] 156
    [BitConverter]::GetBytes([int16]156).CopyTo($dm, 36)
    if (-not [M]::EnumDisplaySettings($dev, $i, $dm)) { break }
    $w = [BitConverter]::ToInt32($dm, 108); $h = [BitConverter]::ToInt32($dm, 112); $f = [BitConverter]::ToInt32($dm, 120)
    if ($w -in 1920, 2560) { $seen["$w x $h @ $f Hz"] = 1 }
}
$seen.Keys | Sort-Object
