# Lid GPU Saver

Lid closed (lid action = Do nothing): keep the laptop running but cut GPU use. Lid opened: undo everything.
C# (.NET Framework 4, built with the `csc.exe` that ships with Windows, no SDK). x64 only.

## Files
| File | What |
|---|---|
| `src\*.cs` | Source (Native, Config+Log, ProcessTree, GpuDetector, FreezeController, WorkModeGuard, Controllers, Saver, Program) |
| `build.ps1` | Builds `LidGpuSaver.exe` |
| `config.json` | All settings (see the spec keys below) |
| `install-task.ps1` / `uninstall-task.ps1` | Scheduled task "LidGpuSaver" (at log on, highest privileges). Run elevated. |
| `setup-lidsaver-plan.ps1` | Optional LidSaver power plan (USB selective suspend off). Run elevated. |
| `logs\lid-gpu-saver.log` | Log (rotates at 2 MB) |
| `state\frozen.json` | What is currently frozen / locked; read on start to recover after a crash or kill |
| `work-mode.flag` / `work-mode.off` | Manual work mode on / forced off (toggled from the tray icon, or the laptop icon on the glass media bar since bar 0.27.0) |

## Main power flow (since 0.2.0)
This program is the only place that decides the power state. At start and on every plug/unplug it applies `profiles.ac` or `profiles.battery` from `config.json`:

| | Display | Windows power mode | Lid mode |
|---|---|---|---|
| Plugged in | 2560x1600 @ 165 Hz | Best performance | auto |
| Battery | 1920x1200 @ 60 Hz | Best power efficiency | save |

Since 0.3.0 the battery profile also disables the NVIDIA GPU (`dGpu: off`, pnputil) and AC enables it again; exit always re-enables it. Since 0.3.4 the battery profile is `dGpu: on` too: battery drain was much higher in every run with the GPU disabled (see docs/known-issues.md); with its driver loaded the GPU reaches D3 by itself. The Intel GPU is never touched: it drives the internal panel.

## CPU cap while saving (since 0.3.0)
Lid closed + saving + mode `save`: each scan measures CPU per process. One over `thresholdPercentOfCore` goes into one shared job object capped at `capPercentOfMachine` of ALL CPUs (1 % here = 1/5 of a core on 20 CPUs; 5 % would be a whole core and did not slow a 100 % process). Exempt: `exemptRoots` (Claude) with their descendants and the chain that started them, `exemptNames`, serial holders, the system blacklist. Lifted on lid open, work mode, exit, and on the next start after a crash. A process that is already in a job (Chromium renderers, sandboxed apps) cannot join the shared job, so since 0.3.3 it gets its own job `Local\LidGpuSaver_cpucap-<pid>` with the same cap (log shows "(own job)").

- A manual lid mode lasts until the next plug/unplug or restart.
- If Windows puts the panel back to the other profile's mode, it is set again. If it flips back within 2 minutes, it counts as manual and is left alone until the next plug/unplug.
- `status.json`: published state (power, lid, mode, saving, display). Written atomically, only when something changes. Other tools read it.
- `mode.request`: another tool writes `auto`, `work` or `save` here; the saver applies it and deletes the file. Only this program writes the `work-mode.*` flags.

## Lid closed
1. Display off (`SC_MONITORPOWER 2`, posted).
2. Work mode? (`work-mode.off` wins > COM-port scan failed > `work-mode.flag` > trigger process > process holding a USB serial port > CPU busy if enabled). On: display off only.
3. Otherwise: `nvidia-smi -lgc min,max` (fallback commands if set), LidSaver plan only on battery and only if enabled, suspend the static list.
4. After `settleDelayMs`: `minConsecutiveScans` back-to-back GPU scans, then one every `rescanIntervalMs`. A process over `thresholdPercent` on every scan is frozen (with its same-name ancestors and all descendants when `freezeProcessTree`), unless it is: this program, another session, on the hard-coded system blacklist, on `freeze.whitelist`, in a `protectedRoots` subtree, or holding a serial port.
5. Each scan re-checks work mode: turning on undoes everything (display stays off); turning off applies saving again.

Lid opened: unfreeze, `nvidia-smi -rgc`, restore plan, display on (1 px mouse move). Exit / session end restores too; a hard kill is recovered on the next start from `state\frozen.json` (PID + start time checked).

## Freeze levels
- `suspend`: `NtSuspendProcess`. The only level that brings a render loop's GPU use to 0.
- `eco`: EcoQoS + IDLE priority. Throttles CPU only; a GPU-bound app keeps rendering (test: 90% -> 64%).
- `throttle`: Job Object hard CPU cap. `throttleCpuPercent` = % of ONE core (converted to the Job's whole-machine rate). Falls back to `eco` if the job cannot be assigned.
- Level: `perProcessLevel[name]`, else `chromiumLevel` (eco) for Chromium/Electron trees (`--type=` in the command line), else `defaultLevel`. The static list defaults to `suspend`.

## Differences from the spec (deliberate)
- Lives in `D:\Tools\desktop-tweaks\lid-gpu-saver\`, not `C:\Tools\LidGpuSaver\` (drive D: rule).
- `node.exe` removed from `freeze.whitelist` (spec test 19: an unrelated node dev server must not be exempt; claude-related node is still covered by `protectedRoots`).
- Serial ports are never opened to test them (opening a COM port toggles DTR/RTS and can reset an ESP32). Holders are found from the system handle table (device type `FILE_DEVICE_SERIAL_PORT`); Bluetooth `BthModem` ports are ignored.
- The first lid notification after start is only taken as the baseline (no action).
- Stock Power saver GUID is refused for `powerPlan.onLidClosed`.
- PresentMon is not implemented (`usePresentMon` only logs a note).
- `gpu snapshot` in the log comes from the GPU counters, not `nvidia-smi` (polling nvidia-smi wakes the dGPU on Optimus).

## Test commands
```
LidGpuSaver.exe --dry-run                          what a lid close would do now (changes nothing; output in the log)
LidGpuSaver.exe --test-gpu                         -lgc then -rgc (elevated)
LidGpuSaver.exe --test-freeze <pid> <level> [sec]  freeze one process, then restore
LidGpuSaver.exe --scan-serial                      list processes holding a USB serial port
LidGpuSaver.exe --simulate <sec>                   full close/open cycle without the lid (use a test copy with its own config)
LidGpuSaver.exe --test-cpucap <pid> [sec]          measure a process, cap it, measure again, lift the cap
LidGpuSaver.exe --test-display                     ask the driver if both profile modes are valid (screen does not change)
LidGpuSaver.exe --test-profile <ac|battery>        apply one profile once (use a test copy with no display/overlay values)
```

## Note for this laptop
`claude.exe` is almost always running here, so with the default `triggerProcesses` work mode is on at nearly every lid close: display off only. To save GPU even with Claude open, create `work-mode.off` (tray menu); processes in Claude's tree stay exempt either way.
