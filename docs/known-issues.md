# Known issues

## Media bar shows "Chua phat nhac" / buttons do nothing
Windows `GlobalSystemMediaTransportControlsSessionManager.RequestAsync()` times out for every client
(Python, PowerShell, the original MiniMediaController). Media keys also have no effect. System-level;
restarting Explorer/ShellExperienceHost did not help. Fix: sign out or reboot, then check
`media-controller\glass-media-bar.log`. Test with `archive\diag-smtc.py` (run with the venv python).
Confirmed 2026-11-11: a reboot fixed it; after the reboot the media bar's play/next/prev controls worked again.

## Media bar vanishes (not just faded)
Process keeps running; the window loses always-on-top and goes behind other windows. Since 0.6.7 it
re-asserts topmost on every foreground-window change and logs `bar lost ...` in
`media-controller\glass-media-bar.log`. If it still vanishes, check that log for what was lost.
Note for ctypes: pass HWND_TOPMOST as `wintypes.HWND(-1)` with argtypes set, a bare -1 fails on x64.

## Resolution change on battery
Rearranges open windows; DPI scaling may feel different at 1920x1200. Battery Saver threshold is not
available in this power plan; Best power efficiency overlay is used instead.


## media-controller: Moondrop DAWN PRO 2 hardware EQ (2026-11-13, research only)
- DAC HID: VID 35D8 PID 011D, interface MI_00, 64-byte reports, report id 75. Protocol from hub.moondroplab.tech JS: [OP, CMD, LEN, data]; OP read 0x80 / write 0x01; CMD 15 = active EQ slot (reads 9), 12 = firmware (1.5), 9 = PEQ band (bank byte ignored), 1 = save to flash.
- The DAC's hardware button profile switch is NOT visible over HID: active slot, all 8 PEQ bands and every read command 0-63 return identical bytes in both button profiles. So the bar cannot read or switch the button profiles.
- Helper media-controller\dawn_eq.py (ctypes, no packages): read slot/bands, write 8 PEQ bands (CMD 9, 33-byte payload, Q30 RBJ biquads at 96 kHz, ported and verified byte-exact against the DAC) + enable (CMD 10). RAM only, never saved to flash; replug restores the flash EQ. Write confirmed audible by the user 2026-11-13.
- The button's 'default' mode bypasses the PEQ bank; the other mode plays it. User's EQ saved in media-controller\eq-profiles\01-yeu-thich.txt (+ copy in versions\eq-profiles\).

## refresh-rate: no switch after lid-close + unplug (fixed 1.4.0)
On resume the power change was seen while the display was not ready; the one ChangeDisplaySettings attempt failed and was never retried. 1.4.0 retries until the display reports the target mode. Log: refresh-rate\auto-refresh.log.

