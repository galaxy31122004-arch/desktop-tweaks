# Runs in the background and reacts to the power source:
#   plugged in  -> full resolution, high refresh rate, Balanced power mode
#   on battery  -> lower resolution, 60 Hz, "Best power efficiency" power mode
# Only acts when the power state changes, so manual changes are kept until the next plug/unplug.

# ---- settings (edit here) ----
$AC      = @{ Width = 2560; Height = 1600; Hz = 165 }
$Battery = @{ Width = 1920; Height = 1200; Hz = 60 }    # use 1920 x 1080 for classic Full HD (16:9, may letterbox/stretch)

# Windows power mode overlays: OVERLAY_SCHEME_MIN = Best power efficiency, OVERLAY_SCHEME_NONE = Balanced,
# OVERLAY_SCHEME_HIGH = Best performance. Set to '' to leave the power mode alone.
$BatteryPowerMode = 'OVERLAY_SCHEME_MIN'
$ACPowerMode      = 'OVERLAY_SCHEME_NONE'
# ------------------------------

$setter = Join-Path $PSScriptRoot 'set-refresh.ps1'
Add-Type -AssemblyName System.Windows.Forms

function Set-PowerMode($mode) {
    if ($mode) { try { powercfg /overlaysetactive $mode | Out-Null } catch {} }
}

$last = $null
while ($true) {
    $state = [System.Windows.Forms.SystemInformation]::PowerStatus.PowerLineStatus   # Online / Offline
    if ($state -ne $last) {
        $last = $state
        if ($state -eq 'Online') {
            Set-PowerMode $ACPowerMode
            & $setter -Width $AC.Width -Height $AC.Height -Hz $AC.Hz
        } elseif ($state -eq 'Offline') {
            Set-PowerMode $BatteryPowerMode
            & $setter -Width $Battery.Width -Height $Battery.Height -Hz $Battery.Hz
        }
    }
    Start-Sleep -Seconds 5
}
