# Optional: creates the "LidSaver" power plan with USB selective suspend OFF (keeps ESP32 / serial ports alive).
# This laptop has no stock Power saver plan (Modern Standby), so Balanced is duplicated when Power saver is absent.
# Prints the new GUID: put it in config.json -> powerPlan.onLidClosed and set powerPlan.enabled = true.
# Run elevated. Not run automatically.
$ErrorActionPreference = 'Stop'
$saver = 'a1841308-3541-4fab-bc81-f71556f20b4a'
$balanced = '381b4222-f694-41f0-9685-ff5bb260df2e'
$src = if ((powercfg /list) -match $saver) { $saver } else { $balanced }
$out = powercfg /duplicatescheme $src
$guid = [regex]::Match($out, '[0-9a-fA-F-]{36}').Value
if (-not $guid) { throw "duplicatescheme failed: $out" }
powercfg /changename $guid LidSaver 'Lid GPU Saver: low power, USB selective suspend off'
$usb = '2a737441-1930-4402-8d77-b2bebba308a3'; $sel = '48e6b7a6-50f5-4782-a5d4-53bb8f07e226'
powercfg /setacvalueindex $guid $usb $sel 0
powercfg /setdcvalueindex $guid $usb $sel 0
if ($src -eq $balanced) {
    # Balanced copy: cap the CPU at 50 % on battery so it is actually a saving plan.
    powercfg /setdcvalueindex $guid SUB_PROCESSOR PROCTHROTTLEMAX 50
}
"LidSaver plan: $guid (from $src)"
