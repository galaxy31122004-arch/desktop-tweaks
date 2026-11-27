# Runs in the background and reacts to the power source:
#   plugged in  -> full resolution, high refresh rate, "Best performance" power mode
#   on battery  -> lower resolution, 60 Hz, "Best power efficiency" power mode
# Applies once at start (every log on) and on each power change, so manual changes are kept until the next plug/unplug.

# ---- settings (edit here) ----
$AC      = @{ Width = 2560; Height = 1600; Hz = 165 }
$Battery = @{ Width = 1920; Height = 1200; Hz = 60 }    # use 1920 x 1080 for classic Full HD (16:9, may letterbox/stretch)

# Windows power mode overlays: OVERLAY_SCHEME_MIN = Best power efficiency, OVERLAY_SCHEME_NONE = Balanced,
# OVERLAY_SCHEME_HIGH = Better performance (3af9b8d9), OVERLAY_SCHEME_MAX = Best performance (ded574b5).
# Set to '' to leave the power mode alone.
$BatteryPowerMode = 'OVERLAY_SCHEME_MIN'
$ACPowerMode      = 'OVERLAY_SCHEME_MAX'

# Lid GPU Saver mode follows the power source: plugged in = auto, battery = save (max saving).
# This script is the only automatic writer of its flag files. Set to $false to leave them alone.
$LidAutoSwitch = $true
$LidSaverDir   = Join-Path (Split-Path $PSScriptRoot -Parent) 'lid-gpu-saver'
# ------------------------------

$setter = Join-Path $PSScriptRoot 'set-refresh.ps1'
Add-Type -AssemblyName System.Windows.Forms

function Set-PowerMode($mode) {
    if ($mode) { try { powercfg /overlaysetactive $mode | Out-Null } catch {} }
}

$log = Join-Path $PSScriptRoot 'auto-refresh.log'
function Log($msg) { try { Add-Content -Path $log -Value ("{0:yyyy-MM-dd HH:mm:ss} {1}" -f (Get-Date), $msg) -Encoding UTF8 } catch {} }

# A power change is only marked handled once the display really is in the target mode.
# After lid-close/sleep the display is often not ready yet, so failed attempts are retried
# every 5 s (up to ~5 min) instead of being given up after one try.
#
# Windows sometimes puts the panel back into the other power state's mode by itself, e.g. the power
# source changed while the lid was closed and the old mode comes back when the lid opens. When the
# current mode is exactly the OTHER profile's mode, it is set again. If it flips back again within
# 2 minutes of that, the user chose it on purpose: leave it alone until the next plug/unplug.
function Set-LidMode($mode) {
    if (-not $LidAutoSwitch -or -not (Test-Path -LiteralPath $LidSaverDir)) { return }
    $flagName = 'work-mode.flag'; $offName = 'work-mode.off'
    try {
        $wm = (Get-Content -LiteralPath (Join-Path $LidSaverDir 'config.json') -Raw -Encoding UTF8 | ConvertFrom-Json).workMode
        if ($wm.flagFile) { $flagName = $wm.flagFile }
        if ($wm.forceOffFile) { $offName = $wm.forceOffFile }
    } catch {}
    $flag = [IO.Path]::Combine($LidSaverDir, $flagName)
    $off  = [IO.Path]::Combine($LidSaverDir, $offName)
    try {
        if ($mode -eq 'save' -and -not (Test-Path -LiteralPath $off)) { Set-Content -LiteralPath $off -Value (Get-Date -Format s) -ErrorAction Stop }
        if (Test-Path -LiteralPath $flag) { Remove-Item -LiteralPath $flag -Force -ErrorAction Stop }
        if ($mode -eq 'auto' -and (Test-Path -LiteralPath $off)) { Remove-Item -LiteralPath $off -Force -ErrorAction Stop }
        Log "lid saver mode: $mode"
    } catch { Log "lid saver mode $mode failed: $_" }
}

function ModeText($m) { "Current: $($m.Width) x $($m.Height) @ $($m.Hz) Hz" }
$last = $null
$pending = $null; $tries = 0
$reassertAt = [datetime]::MinValue; $userOverride = $false
while ($true) {
    $state = [string][System.Windows.Forms.SystemInformation]::PowerStatus.PowerLineStatus   # Online / Offline
    if ($state -ne $last -and ($state -eq 'Online' -or $state -eq 'Offline')) {
        $last = $state; $pending = $state; $tries = 0; $userOverride = $false
        Log "power: $state"
        if ($state -eq 'Online') { Set-PowerMode $ACPowerMode; Set-LidMode 'auto' }
        else { Set-PowerMode $BatteryPowerMode; Set-LidMode 'save' }
    }
    if (-not $pending -and $last -and -not $userOverride) {
        $other = if ($last -eq 'Online') { $Battery } else { $AC }
        if (((& $setter) -join ' ') -eq (ModeText $other)) {
            if (((Get-Date) - $reassertAt).TotalSeconds -lt 120) {
                $userOverride = $true; Log "mode switched back again right after re-apply -> treating as manual, leaving it"
            } else {
                Log "display reverted to the other profile's mode (lid opened / display re-init?) -> re-applying"
                $pending = $last; $tries = 0; $reassertAt = Get-Date
            }
        }
    }
    if ($pending) {
        $t = if ($pending -eq 'Online') { $AC } else { $Battery }
        $out = (& $setter -Width $t.Width -Height $t.Height -Hz $t.Hz) -join ' '
        $now = (& $setter) -join ' '
        $tries++
        if ($now -eq "Current: $($t.Width) x $($t.Height) @ $($t.Hz) Hz") {
            Log "ok ($tries): $out"; $pending = $null
        } elseif ($tries -ge 60) {
            Log "gave up after $tries tries: $out / $now"; $pending = $null
        } elseif ($tries -eq 1) { Log "retrying: $out / $now" }
    }
    Start-Sleep -Seconds 5
}
