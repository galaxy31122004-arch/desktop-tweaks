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


## media-controller: ghost image with clear glass (fixed 0.24.0)
Captured-backdrop glass + window alpha < 1 shows the desktop twice (live through the alpha, and the captured copy, shifted by the refraction warp and up to 1 s stale). Clear glass must use a per-pixel-alpha layered window instead; Tk -alpha/-transparentcolor must not be set in that mode or UpdateLayeredWindow fails.


## media-controller: bar disappears after sleep/wake (crash, fixed 0.25.9)
pythonw died with 0xc0000005 in `_ctypes.pyd` (offset 0x73e7, Application log event 1000; dumps in `%LOCALAPPDATA%\CrashDumps`). The instruction reads a COM vtable from a freed object. Cause: `ctypes.cast(iface, POINTER(IAudioEndpointVolume))` on a comtypes pointer gives a second pointer that never AddRefs but Releases on `__del__`, so each volume re-bind (default audio device changes on sleep/wake, DAC plug/unplug) over-released the endpoint. Use `iface.QueryInterface(...)`, never `ctypes.cast`, for comtypes interfaces. Since 0.25.9 native crashes also leave a Python stack in `media-controller\glass-media-bar.crash.txt`.

## lid-gpu-saver: findings (0.1.0, 2026-11-20)
- `claude.exe` runs nearly all the time on this laptop, so with the default `workMode.triggerProcesses` a lid close usually means display off only. Use `work-mode.off` (tray) to save anyway; Claude's process tree stays exempt.
- `eco` level does not stop a GPU-bound render loop (WPF dummy 90% -> 64% GPU); only `suspend` brings it to 0.
- Job Object CPU rate is a share of all 20 logical CPUs: 5% = one full core. `throttleCpuPercent` is therefore converted to "% of one core" (verified: 5% -> 156 ms CPU in 3 s on a busy loop).
- Only the Balanced plan exists (Modern Standby, no stock Power saver); `setup-lidsaver-plan.ps1` duplicates Balanced. `powercfg /q` does not show the lid-close action here, check it in Control Panel > Power Options.
- Laptop is Optimus (Iris Xe + RTX A2000 Laptop). `nvidia-smi -q -d SUPPORTED_CLOCKS` lists only 2100 MHz graphics; whether `-lgc` is accepted is unknown until `--test-gpu` is run elevated.

## lid-gpu-saver: max saving barely saved power (0.1.2, cause not yet confirmed)
Battery report 2026-11-21 18:56-19:23 (mostly lid closed, clocks locked): 17.3 W average, about the same as lid open with the screen on (16-21 W). With the lid open and clocks unlocked the NVIDIA GPU sits in D3. `nvidia-smi` itself wakes the GPU (it then reads about 12 W), so read the D-state from `DEVPKEY_Device_PowerData` instead. Suspected: `-lgc` keeps the GPU awake. 0.1.2 turns `lockClocks` off and suspends `CrossDeviceService.exe`; a real lid-closed battery run is still needed to confirm.

## lid-gpu-saver: display off = Modern Standby (fixed 0.1.1)
This laptop is Modern Standby (S0 low-power idle). `SC_MONITORPOWER 2` makes Windows enter standby right away (Kernel-Power 506 in the same second), which drops Wi-Fi and Remote Control sessions and pauses desktop apps (no scans ran while closed). With lid action = Do nothing the panel backlight is already off, so the display step is skipped on AoAc systems. nvidia-smi -lgc 300,600 / -rgc confirmed working (elevated).

## lid-gpu-saver: CPU cap skipped processes already in a job (fixed 0.3.3)
Chromium renderers (Cốc Cốc `browser.exe`, Edge, Chrome) run inside the browser's sandbox job. `AssignProcessToJobObject` into the shared cap job fails once that job has members outside their hierarchy, and the failure was not logged, so a renderer at 98% of one core ran uncapped with the lid closed (2026-11-26, battery 78% -> 64% in about 25 min). 0.3.3 gives each such process its own nested job. Side effect: a process that stayed in the old (now unlimited) shared job after an earlier cap is also capped through its own job next time.

## lid-gpu-saver: restart with the lid closed does not save (fixed 0.3.2 for mode save)
0.3.2: in mode `save` it now starts saving at once; in `auto`/`work` it still waits for a lid change.
On start the first lid event is only taken as the baseline ("closed (not acting until it changes)"), and recovery resumes everything the old run froze. So restarting the task while the lid is closed leaves the laptop unsaved until the lid is opened and closed again. Seen 2026-11-26 12:48 (0.3.1 config change).

## Laptop hot and draining with the lid closed on battery (since lid-gpu-saver 0.3.0)
Battery report: 2026-11-29 11:39-12:22 lid closed, saving, 23 W with about 0% GPU; then Modern Standby at about 18 W until Windows hibernated (standby budget exceeded); 21 W standby on 2026-11-26. Before 0.3.0: 0.5-0.9 W standby. Suspected cause: `pnputil /disable-device` on the NVIDIA GPU leaves it powered, as no driver puts it in D3. 0.3.4 keeps it enabled on battery. Not yet confirmed by an A/B run. Separate: on AC, lid mode `auto` plus any claude.exe = work mode, so nothing is saved.

## lid-gpu-saver: hung powercfg froze the saver, stuck in Best power efficiency (fixed 0.3.6)
2026-12-16 07:58: resumed from Modern Standby on battery, Windows very slow (DCOM timeouts, Wi-Fi limited connectivity, biometric service crash). 08:06:31 plugged in: log stops after `profile: AC`; `powercfg /overlaysetactive OVERLAY_SCHEME_MAX` hung, and `Controllers.Run` read stdout to the end before its 15 s wait, so the worker never came back. Power mode stayed Best power efficiency on AC (felt like a CPU clock lock), every later event queued; at reboot (08:07:48) Windows listed powercfg.exe and LidGpuSaver.exe as delaying shutdown. No Kernel-Processor-Power ID 37 (firmware/thermal limit) events. 0.3.6 reads both streams async and kills after 15 s. Why powercfg hung (slow resume) is not known.
