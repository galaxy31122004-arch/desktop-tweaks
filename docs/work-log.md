
## 2026-11-15 09:28 — Glass media bar 0.25.0 → 0.25.5: roll animation, clearer glass, fixes
- Request: roll animation on expand/collapse, more see-through glass, then fixes for off-screen, EQ stutter, flicker, hidden/unclickable bar.
- Actions: media-controller/glass-media-bar.py (morph → SetWindowRgn roll, layout_height, set_clip, ULW explicit position, draw hold, topmost re-assert + WindowFromPoint cover check), settings.json glass_opacity 0.25, VERSION, CHANGELOG.md; backup versions/media-controller/v0.24.0/.
- Result: bar restarted, no log errors; window inside screen; hit-test now lands on the bar (was falling through to Zalo); idle use ≈0.4 % CPU, ~98 MB RAM.
- Not verified: animation smoothness / flicker by eye; no separate backups for 0.25.0–0.25.4.

## 2026-11-15 11:22 — Glass media bar 0.25.6: anti-freeze guards
- Request: bar often freezes.
- Actions: glass-media-bar.py tick/fade wrapped (exceptions logged, loop rescheduled), watchdog resets stuck roll animation after 2 s, "stall" log when main loop blocked > 2 s, covered-log throttled; VERSION 0.25.6, CHANGELOG.
- Result: bar restarted via run-glass-bar.vbs and visible after 60 s; no errors in log. During one restart the bar exited right after start (likely restart race with the old instance); relaunch with a 2 s gap worked.
- Not verified: root cause of the user's freezes (no stall logged yet); RAM/CPU tracking 09:50–11:10 showed no leak.

## 2026-11-15 13:59 — Glass media bar 0.25.7: bar disappeared (GDI)
- Request: bar vanished.
- Found: process gone; log 13:40 tick error OverflowError in push_layered -> CreateCompatibleDC (no argtypes for 64-bit DC handle); screen DC leaked on each failure.
- Actions: argtypes for CreateCompatibleDC/CreateDIBSection, GDI objects released in finally, failed SetWindowRgn frees region; VERSION 0.25.7, CHANGELOG.
- Result: bar relaunched, visible; GDI objects steady at 27 over 30 s.
- Not verified: exact reason the process exited (no traceback for the exit itself; GDI exhaustion is the likely cause).

## 2026-11-15 14:10 — Media bar 0.25.8: drop upstream GPL notice
- Request: remove third-party licences; user says the bar is their own rewrite.
- Actions: line comparison vs upstream Windows_Media_Controller.py (0 shared non-trivial lines); removed "Derived from..." header, README Credits, updated AGENTS.md rule; VERSION 0.25.8, CHANGELOG; bar restarted and visible.
- Not done (permission denied): move root LICENSE to versions\media-controller\LICENSE-GPL-3.0.txt, delete media-controller\src\MiniMediaController-Windows-main\.

## 2026-11-15 14:20 — Removed upstream licence
- Request: delete the GPL licence file.
- Actions: deleted versions\media-controller\LICENSE-GPL-3.0.txt and media-controller\src\ (upstream copy); AGENTS.md rule updated.
- Open: old copies in versions\media-controller\ (0.4.1-0.25.7) still carry the 'Derived from ... GPL-3.0' header.

## 2026-11-15 14:30 — Added MIT licence
- Request: licence so others can reuse the code.
- Actions: LICENSE (MIT, Copyright (c) 2026 Trung), README License section.
- Note: versions\media-controller\ up to 0.25.7 excluded (early copies GPL-3.0 derived).

## 2026-11-16 22:00 — media-controller 0.25.9: crash after sleep/wake
- Request: media bar breaks every time the laptop sleeps.
- Findings: bar process was dead since 12:15. Application log: pythonw APPCRASH 0xc0000005 in _ctypes.pyd+0x73e7 (11/15 13:41 and 11/16 12:15). Minidump read with a scratch parser: the faulting instruction loads a COM vtable from a freed object. Cause: Volume.refresh used ctypes.cast on a comtypes pointer (no AddRef, double Release) -> each audio-device re-bind (sleep/wake, DAC plug) over-released IAudioEndpointVolume.
- Actions: backup versions\media-controller\v0.25.8\; glass-media-bar.py: QueryInterface instead of cast, one cached device enumerator, faulthandler -> media-controller\glass-media-bar.crash.txt; VERSION 0.25.9; CHANGELOG; docs\known-issues.md. Restarted via run-glass-bar.vbs (running, log "start, power: AC").
- Tests: separate refcount test: old cast pattern -> access violation, QueryInterface -> refcount correct 50/50. 300 forced re-binds of the new Volume class: OK, volume unchanged (0.340).
- Not verified: a real sleep/wake + DAC replug with the new build; the old build did not crash in the forced re-bind test either, so the end-to-end crash was not reproduced, only the over-release.

## 2026-11-17 08:20 — media-controller 0.26.0: hide bar from screenshots
- Request: the bar still shows up in screenshots.
- Cause: clear-glass mode (default, glass_blur 0) deliberately skipped WDA_EXCLUDEFROMCAPTURE; only frosted mode set it.
- Actions: backup versions\media-controller\v0.25.9\; glass-media-bar.py sets SetWindowDisplayAffinity(0x11) in both modes, new setting hide_from_screenshots (default true); VERSION 0.26.0; CHANGELOG. Bar restarted via run-glass-bar.vbs.
- Verified: from another process GetWindowDisplayAffinity of the bar window = 0x11; no UpdateLayeredWindow/affinity errors in the log.
- Not verified: an actual screenshot taken by the user (Win+Shift+S / Snipping Tool).

## 2026-11-20 16:00 — lid-gpu-saver 0.1.0: new tool from the "Lid GPU Saver" spec
- Request: implement the pasted spec (lid closed -> display off, GPU clocks locked, GPU-heavy apps frozen, work mode for Claude Code / builds / ESP32 serial; lid opened -> restore).
- Actions: new `lid-gpu-saver\` (src\*.cs, build.ps1, config.json, install-task.ps1, uninstall-task.ps1, setup-lidsaver-plan.ps1, README.md, VERSION 0.1.0); built with C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe (no .NET SDK on the machine). Root README, CHANGELOG, .gitignore, docs\known-issues.md updated. Placed on D: instead of the spec's C:\Tools\LidGpuSaver.
- Tests (non-elevated): --dry-run (work mode ON via claude.exe, 144 protected processes, GPU per-PID matches Task Manager); --test-freeze on a busy-loop dummy: suspend 0 ms CPU, eco priority Idle, throttle 156 ms/3 s, all restored; --simulate with test copies in the session scratchpad: ping in Claude's tree exempt, ping started via WMI suspended then resumed; kill while closed -> next start recovered it from frozen.json; WPF GPU dummy (~90% 3D) detected after 2 scans and frozen (eco), creating work-mode.flag mid-close undid it; --scan-serial: no USB serial port, 51 ms. Background mode: registered lid + AC/DC notifications, baseline lid=open, second instance exits. Process stopped afterwards.
- Not verified: a real lid close/open; display off/on; nvidia-smi -lgc/-rgc (needs admin); power plan switching and AC/DC changes while closed; serial-holder detection with a real ESP32 attached; external-monitor detection with a monitor; scheduled task (not installed: needs an elevated shell and the user's go-ahead).

## 2026-11-20 16:10 — media-controller 0.27.0: Lid GPU Saver work-mode switch on the glass bar
- Request: put the work-mode switch (Lid GPU Saver) on the glass bar too.
- Actions: backup versions\media-controller\v0.26.0\; glass-media-bar.py: LidSwitch class + laptop icon button in the top row (cycles auto -> work -> save via work-mode.flag / work-mode.off), toast in the artist line, faint when LidGpuSaver.exe is not running; settings lid_switch, lid_saver_dir; VERSION 0.27.0; CHANGELOG; lid-gpu-saver\README.md. Bar restarted via run-glass-bar.vbs (running, log "start, power: AC").
- Tests: rendered the bar offscreen in all states (with/without EQ, toasts) and checked the image; LidSwitch.cycle() three times: flag/off files created/removed correctly, ended back on auto (no flag files left). Mutex check: not running -> False, non-elevated LidGpuSaver.exe running -> True.
- Not verified: an actual click on the live bar; detection when LidGpuSaver runs elevated (relies on OpenMutex returning ACCESS_DENIED).

## 2026-11-20 16:20 — media-controller 0.27.1: lid switch icon did not change
- Request: the 3 lid-switch states look identical.
- Findings: clicks worked (log "lid work mode -> work/save/auto", files toggled), but with LidGpuSaver.exe not running render() replaced the mode colour with one faint colour, so only a tiny dot differed.
- Actions: render() keeps per-mode colour and shape (auto grey outline, work white outline + dot, save green filled), not running = dimmer alpha only; VERSION 0.27.1; CHANGELOG. No separate backup of 0.27.0 (same day, 0.26.0 backup kept). Bar restarted.
- Verified: offscreen render of all 6 states (3 modes x running/not running), zoomed: all distinct.

## 2026-11-20 16:22 — lid-gpu-saver 0.1.1: lid close put the laptop to sleep
- Request: after installing the task and closing the lid, the remote session dropped.
- Findings: task LidGpuSaver running elevated (admin=True). Log: LID_CLOSED 16:13:46.6, display off 16:13:46.75, -lgc 300,600 ok; System log Kernel-Power 506 "entering Modern Standby" 16:13:46 (and again 16:16:26 after the second close), 507 exit on each lid open. No scans were logged while closed. Cause: SC_MONITORPOWER off on a Modern Standby laptop = standby.
- Actions: backup versions\lid-gpu-saver\v0.1.0\ (src, config.json); Native.IsModernStandby (GetPwrCapabilities AoAc); Saver skips display off/on on AoAc unless displayOffOnModernStandby; config.json displayOffOnModernStandby=false; build.ps1 -Out; update.ps1; VERSION 0.1.1; CHANGELOG; known-issues.
- Verified: test build in the scratchpad: dry-run modernStandby=True; --simulate 3 s: "skip display off", no Kernel-Power 506 in the following minute.
- Not done: the running elevated copy still is 0.1.0 (exe locked, cannot be stopped from a non-elevated shell); the user must run update.ps1 elevated. Real lid close with 0.1.1 not yet tested.
- 16:22 update (user allowed): Stop-ScheduledTask worked from the non-elevated shell (lid was open, nothing locked/frozen: last log LID_OPENED + -rgc). Rebuilt LidGpuSaver.exe, Start-ScheduledTask: running v0.1.1 pid 23900, admin=True, lid baseline open.
- 16:24 real lid close with 0.1.1 (mode: work-mode.off = max saving): skip display off, -lgc 300,600 ok, no Kernel-Power 506/507, Remote Control session stayed connected. Scans ran at +12 s and +15 s (WindowsTerminal 3.9%, Code 1.1%: nothing to freeze). nvidia-smi while closed: 600 MHz (was 1177 MHz at idle before), 11.1 W (was ~12.3 W), 0 %, P0. state\frozen.json: clocksLocked=true, frozen=[].
- 16:49 lid opened after ~25 min closed: scans every ~33 s the whole time (highest: WindowsTerminal 3.9%, Code 1.1%; nothing frozen), no Kernel-Power 506/507 in the window, LID_OPENED -> -rgc ok, state\frozen.json removed, nvidia-smi back to 1177 MHz / 12.1 W. Display on skipped (Modern Standby path), as designed.

## 2026-11-21 09:13 — refresh-rate 1.4.1: không về Full HD sau khi mở nắp
- Yêu cầu: user nghi Windows Update làm lỗi tool; rút sạc mà màn không chuyển 1920x1200.
- Kiểm tra: Windows Update gần nhất chỉ là Defender definitions (20/11 22:28) + WindowsAppRuntime; LidGpuSaver vẫn chạy bình thường (LID_OPENED 09:09:09, -rgc ok). Nguyên nhân thật: auto-refresh.log 07:11 rút sạc khi nắp đóng -> đổi sang 1920x1200@60 ok, mở nắp 09:09 Windows tự trả về 2560x1600@165; script chỉ phản ứng khi đổi nguồn.
- Sửa: auto-refresh.ps1 - nếu mode hiện tại đúng bằng mode của trạng thái nguồn kia thì đặt lại; bị đổi lại trong 2 phút sau khi đặt lại = user chủ động, để yên tới lần cắm/rút sau. Backup versions\refresh-rate\v1.4.0\, VERSION 1.4.1, CHANGELOG.
- Kết quả: restart (PID 26724), tự về 1920x1200@60 lúc 09:11:56; test đổi tay sang 2560@165 -> tự đặt lại sau ~5 s; đổi lại lần 2 trong 2 phút -> để yên (đúng thiết kế); đã trả về 1920x1200@60.
- Chưa kiểm chứng: chu kỳ thật rút sạc khi gập -> mở nắp.

## 2026-11-21 — Cho máy sleep theo yêu cầu
- Yêu cầu: "cho vào chế độ sleep đi" (đã xác nhận: sleep ngay).
- Thực hiện: tắt màn hình bằng SC_MONITORPOWER (trên máy Modern Standby lệnh này đưa máy vào standby, như đã thấy ngày 20/11). Phiên Remote Control dự kiến mất kết nối.

## 2026-11-22 00:15 — lid-gpu-saver 0.1.2: chế độ tiết kiệm tối đa gần như không tiết kiệm
- Yêu cầu: user thấy chế độ tối đa không tiết kiệm, đồng ý 3 bước đề xuất (tắt khóa xung, đóng băng Phone Link, đo lại).
- Đo: battery report 21/11 18:56-19:23 trung bình 17,3 W (phần lớn gập nắp, có khóa xung); mở nắp không khóa xung 16-21 W, dGPU ở D3. Log: không app nào bị đóng băng; power plan đang tắt.
- Thực hiện: backup versions\lid-gpu-saver\v0.1.1\; config.json lockClocks=false, thêm CrossDeviceService.exe vào suspendProcesses; Program.cs + VERSION 0.1.2; CHANGELOG; known-issues. Chạy update.ps1: lần 1 Stop-Process báo Access denied nhưng task đã dừng process; lần 2 build và start task thành công, lid baseline open.
- Kiểm tra: --test-freeze trên CrossDeviceService (suspend 5 s, undo ok, không còn thread Suspended).
- Chưa kiểm chứng: gập nắp thật khi dùng pin với 0.1.2, nên chưa biết mức xả mới và chưa xác nhận khóa xung là nguyên nhân.

## 2026-11-22 12:17 — refresh-rate 1.5.0: cắm sạc thì dùng Best performance
- Yêu cầu: mỗi lần mở lên, nếu đang cắm sạc thì chọn chế độ Best performance.
- Thực hiện: backup versions\refresh-rate\v1.4.1\; auto-refresh.ps1 đổi $ACPowerMode từ OVERLAY_SCHEME_NONE sang OVERLAY_SCHEME_MAX, sửa comment; VERSION 1.5.0; CHANGELOG. Thử OVERLAY_SCHEME_HIGH trước: registry ra 3af9b8d9 (không phải Best performance), MAX ra ded574b5.
- Kết quả: đang cắm sạc, hạ overlay AC về Balanced (00000000...) rồi restart qua run-hidden.vbs (PID 25896): overlay AC tự lên ded574b5, overlay pin giữ 961cc777, màn 2560x1600@165.
- Chưa kiểm chứng: khởi động lại máy thật, rút/cắm sạc thật với bản 1.5.0.

## 2026-11-22 12:25 — refresh-rate 1.6.0: chế độ Lid GPU Saver theo nguồn điện
- Yêu cầu: cắm sạc thì để auto, không cắm sạc thì để tiết kiệm tối đa, để các luồng không xung đột.
- Thực hiện: backup versions\refresh-rate\v1.5.0\; auto-refresh.ps1 thêm $LidAutoSwitch, $LidSaverDir, Set-LidMode (cắm sạc: xóa work-mode.flag và work-mode.off; pin: tạo work-mode.off, xóa work-mode.flag); VERSION 1.6.0; CHANGELOG; README. LidGpuSaver.exe không đổi, không restart.
- Kết quả: test Set-LidMode trên thư mục scratch 6/6 PASS. Restart qua run-hidden.vbs (PID 21864), log 12:24:42 "lid saver mode: auto", không còn file cờ; LidGpuSaver vẫn chạy (PID 12908).
- Chưa kiểm chứng: rút sạc thật (nhánh pin mới chỉ test trên thư mục scratch), gập nắp thật sau khi đổi chế độ, xóa file cờ do tray chạy quyền admin tạo ra.
- Câu hỏi đang mở: user muốn gộp auto-refresh và LidGpuSaver thành một luồng; chưa làm, chờ user chọn.

## 2026-11-22 12:33 — lid-gpu-saver 0.2.0 + media-controller 0.28.0: gộp về một luồng chính
- Yêu cầu: LidGpuSaver là nhánh chính, glass bar lấy thông tin từ nó, phần còn lại làm theo đề xuất.
- Thực hiện: backup versions\lid-gpu-saver\v0.1.2\, versions\media-controller\v0.27.1\, versions\refresh-rate\v1.6.0\. Thêm src\SaverProfiles.cs (profile AC/pin, đổi màn hình có thử lại, status.json, mode.request), sửa Saver/Program/Config/Controllers, config.json thêm profiles. Glass bar đọc status.json, nút gập máy gửi mode.request. Dừng auto-refresh, chuyển AutoRefreshRate.lnk sang archive\startup-shortcuts\, refresh-rate sang archive\refresh-rate\. Cập nhật AGENTS, README, CHANGELOG, .gitignore.
- Kết quả: LidGpuSaver 0.2.0 chạy qua task (PID 30544, admin), profile AC áp dụng: 2560x1600@165, Best performance (ded574b5), lid auto. Glass bar khởi động lại, log không lỗi. Test LidSwitch thật với saver đang chạy: auto -> work -> save -> auto đều xác nhận trong khoảng 1 s, không còn mode.request. Bản test riêng: 6/6 PASS (profile pin/AC, request hợp lệ, request sai, request quá dài). --test-display: driver nhận cả 2560x1600@165 và 1920x1200@60 (chỉ CDS_TEST).
- Chưa kiểm chứng: rút/cắm sạc thật, đổi màn hình thật sang 1920x1200@60 bằng code C#, gập/mở nắp thật với 0.2.0, đăng nhập lại sau reboot, click chuột thật trên bar.

## 2026-11-25 11:33 — lid-gpu-saver 0.3.0: giới hạn CPU khi gập máy, tắt NVIDIA khi dùng pin
- Yêu cầu: gập máy dùng pin xong còn 3% và máy rất nóng; user chọn giới hạn CPU (1% tổng sau khi xem số đo), NVIDIA chỉ dùng khi cắm sạc.
- Kiểm tra: log 0.2.0 vào save đúng lúc 07:30. Battery report: 71 180 -> 2 880 mWh từ 07:30 tới 11:17 = 18,1 W trung bình. Không có standby. Code.exe renderer PID 17712 (chạy từ 22/11) khoảng 99% một nhân, Code utility khoảng 31%; Code.exe nằm trong protectedRoots nên không bị đụng.
- Thực hiện: backup versions\lid-gpu-saver\v0.2.0\; src\CpuCap.cs mới; Config (cpuLimit, gpu.dGpuInstanceId, profile dGpu), Controllers.SetDevice (pnputil), Saver/SaverProfiles/Program; config.json; VERSION 0.3.0; CHANGELOG; README. Build, khởi động lại task 2 lần (lần 2 sửa nhận diện "already enabled/disabled").
- Test: --test-cpucap trên tiến trình giả 100%: cap 5% của 20 CPU -> vẫn 100% một nhân (không tác dụng); cap 1% -> 22% một nhân; gỡ cap -> 98%. Saver 0.3.0 chạy (PID 23952, admin), profile AC: enable NVIDIA trả về "already enabled", status.json có cpuCapped/dGpu.
- Không làm: tắt Intel Iris Xe (nó xuất hình ra màn hình laptop, bật lại hỏng = màn đen); đã giải thích cho user.
- Chưa kiểm chứng: tắt NVIDIA thật bằng pnputil (cần rút sạc; shell của mình không có quyền admin), cap CPU trên VS Code thật khi gập máy, Claude Code còn chạy bình thường khi các tiến trình khác bị cap.

## 2026-11-26 12:50 — lid-gpu-saver 0.3.1: tạm dừng Cloudflare WARP khi gập máy
- Yêu cầu: giới hạn thêm, tắt hoặc tạm dừng WARP (app khay WARP dùng GPU ~5% khi gập máy dùng pin).
- Kiểm tra trước: 12:45:50 rút sạc, profile pin áp dụng đủ (OVERLAY_SCHEME_MIN exit 0, pnputil tắt NVIDIA thành công, 1920x1200@60), cap CPU 1% cho wallpaper64/WARP/Zalo/msedge. Kiểm chứng được tắt NVIDIA thật và Claude Code vẫn chạy khi có tiến trình bị cap.
- Thực hiện: backup versions\lid-gpu-saver\v0.3.0\config.json; config.json suspendProcesses.names thêm "Cloudflare WARP.exe" (không đụng warp-svc, đường hầm mạng vẫn chạy); VERSION 0.3.1; CHANGELOG. Stop/Start-ScheduledTask LidGpuSaver.
- Kết quả: saver chạy lại PID 1232 admin, profile pin áp dụng lại; RECOVERY gỡ cap cũ và resume CrossDeviceService/wallpaper64/WARP. Nhưng khởi động lúc đang gập máy -> "lid baseline: closed (not acting until it changes)" nên chưa tiết kiệm (saving=false) tới khi mở/gập lại.
- status.json vẫn ghi version 0.3.0 vì số phiên bản nằm trong exe (chỉ đổi config, không build lại).
- Chưa kiểm chứng: WARP bị tạm dừng theo danh sách tĩnh (cần mở rồi gập máy lại).

## 2026-11-26 12:55 — Wi-Fi: đổi mạng ưu tiên
- Yêu cầu: chuyển sang một mạng đã lưu khác vì sắp rời chỗ đang ngồi.
- Kiểm tra: mạng hiện tại còn nối tốt; mạng muốn chuyển chưa trong vùng phủ. Profile đã lưu sẵn, Connect automatically.
- Thực hiện: netsh wlan set profileorder name="<mạng>" interface="Wi-Fi" priority=1 -> thành công, mạng đó đứng đầu danh sách. Không ngắt mạng hiện tại (nối bây giờ sẽ thất bại và làm rớt phiên).
- Chưa kiểm chứng: máy tự nối mạng đó khi tới nơi.
- (Tên mạng không ghi ở đây vì repo public.)

## 2026-11-26 12:51 — lid-gpu-saver 0.3.2: tiết kiệm ngay khi khởi động lúc đang gập máy
- Yêu cầu: user đồng ý sửa ("làm luôn đi").
- Thực hiện: backup versions\lid-gpu-saver\v0.3.1\ (src, exe, config, VERSION, README); Saver.OnLidEvent: baseline lid đóng + CurrentMode()=="save" -> _lidClosed=true, OnClosed(), PublishStatus; Program.Version 0.3.2; VERSION 0.3.2; CHANGELOG; known-issues. Build thử ra scratchpad OK, Stop-ScheduledTask, build.ps1, Start-ScheduledTask.
- Kết quả: start v0.3.2 PID 24580 admin; "lid baseline: closed, mode save -> saving now"; tạm dừng CrossDeviceService và Cloudflare WARP (static list), wallpaper64 (GPU 45%); cap CPU wallpaper64 + Zalo. status.json saving=true, version 0.3.2. Claude Code và mạng vẫn chạy. Như vậy đã kiểm chứng WARP bị tạm dừng theo danh sách tĩnh.
- Chưa kiểm chứng: mở máy ra thì WARP chạy lại (resume), khởi động lúc gập ở mode auto/work (giữ hành vi cũ, không test).

## 2026-11-26 13:15 — lid-gpu-saver 0.3.3: cap CPU được cả tab Chromium
- Yêu cầu: gập máy dùng pin vẫn hơi nóng.
- Kiểm tra: renderer Cốc Cốc browser.exe PID 5244 khoảng 98% một nhân, không bị cap (không có dòng log nào); MsMpEng 41% (Defender, nằm trong blacklist hệ thống, không đụng). Pin 78% -> 64% trong khoảng 25 phút. Probe quyền: OpenProcess đủ quyền, tiến trình đang nằm trong một job -> AssignProcessToJobObject vào job chung thất bại.
- Thực hiện: backup versions\lid-gpu-saver\v0.3.2\ (src 0.3.2, exe, config, VERSION, README); Native.IsProcessInJob; CpuCap: tiến trình đã ở trong job -> job riêng Local\LidGpuSaver_cpucap-<pid> có cap 1%, park handle, gỡ ở Release, Recover quét các job riêng; log lỗi 1 lần mỗi tiến trình. Program.Version/VERSION 0.3.3; CHANGELOG; README; known-issues. Build thử ra scratchpad OK, Stop-ScheduledTask, build.ps1, Start-ScheduledTask.
- Kết quả: v0.3.3 PID 24740 admin, tiết kiệm ngay khi khởi động. Cap "(own job)": wallpaper64, pythonw 21064, browser.exe 19724 và 5244. Đo lại 5 s: browser 21.8% một nhân (trước 98%), đúng mức cap 1% của 20 CPU.
- Chưa kiểm chứng: gỡ cap job riêng khi mở máy, khôi phục job riêng sau crash.

## 2026-11-27 10:00 — Đồng bộ sang máy khác: claude-config, push repo
- Yêu cầu: đồng bộ repo, skill và cấu hình Claude sang máy khác; commit và push cả hai repo.
- Sửa lỗi của chính mình: lệnh Set-Content positional ở 0.3.1–0.3.3 đã tạo 3 file rác 0.3.1/0.3.2/0.3.3 ở gốc repo và để lid-gpu-saver\VERSION = 0.3.0. Đã xoá 3 file, VERSION = 0.3.3, versions\lid-gpu-saver\v0.3.1\VERSION và v0.3.2\VERSION sửa thành đúng số.
- D:\Personal-Skills: thư mục claude-config\ mới (settings.template.json bỏ autoMode.environment, statusline.ps1, mcp-servers.json, install.ps1 chỉ thêm thứ còn thiếu); setup.ps1 gọi install.ps1 cho Claude; README. Test: setup.ps1 -WhatIf trên máy này báo tất cả ok; install.ps1 trên thư mục giả rỗng tạo settings + statusline; trên settings có sẵn chỉ thêm key thiếu, giữ model, sửa remoteControlAtStartup=true, có backup; MCP: xoá ppt rồi install.ps1 thêm lại, JSON giống hệt. add-json không dùng được (PowerShell 5.1 làm hỏng ngoặc kép) nên dùng claude mcp add. Commit ab7888b, đã push.
- desktop-tweaks: repo public nên work-log bỏ tên mạng Wi-Fi và nơi ngồi (user chọn); .gitignore thêm glass-media-bar.crash.txt; commit và push mọi thay đổi từ commit đầu.
- Chưa kiểm chứng: chạy setup.ps1 trên máy mới thật.

## 2026-11-29 09:05 - Phone Wi-Fi button on the media bar (media-controller 0.29.0)
- Request: put the phone Wi-Fi script on the glass bar.
- Actions: backed up v0.28.0; added the button, PhoneWifi class and settings; D:\Tools\phone-wifi 0.1.0 -> 0.2.0 (--wait, result codes, backup in its versions folder); restarted the bar.
- Result: simulated click in the real App returned 0 (already on the phone's network), with the adb daemon cold. WlanSetProfile tested with a dummy profile, then deleted.
- Not verified: waiting for a QR on a new network, connecting to a new network, fallback. Not committed.

## 2026-11-29 09:35 - Media bar 0.29.1: Wi-Fi glyph
- Request: Wi-Fi icon looked lopsided.
- Actions: backed up v0.29.0, redrew the glyph, shortened one message, restarted the bar.
- Result: rendered images checked; see CHANGELOG. Not committed.

## 2026-11-29 09:37 - Review of phone-wifi: 0.3.0, media bar 0.29.2
- Request: review everything for problems.
- Actions: backups made; phone-wifi now uses the WLAN API instead of netsh, goes back to the previous network on every failure, removes a new profile that did not work, checks the phone is really connected, open networks are not auto-joined, needs exactly one device. Bar restarted.
- Result: test output reviewed (faked main() cases, dummy profiles on the real API, simulated click).
- Not verified: real switch to another network, real QR wait. Not committed.

## 2026-11-29 13:30 - lid-gpu-saver 0.3.4: NVIDIA stays enabled on battery
- Request: laptop hot with the lid closed; user approved the fix.
- Actions: backed up v0.3.3, battery dGpu off -> on, version bump, update.ps1 run elevated.
- Result: running status version 0.3.4.
- Not verified: drain in a lid-closed battery run. Not committed.

## 2026-11-30 11:22 - Lenovo Vantage service off, charge threshold read test
- Request: stop Vantage ads, keep the charge threshold (options A and C).
- Actions: LenovoVantageService Automatic -> Manual and stopped (elevated); other Lenovo services untouched. Read-only call of ClientGetChargeThreshold in Lenovo's signed PowerRpcClient.dll.
- Result: service Stopped, its processes gone. Undo: Set-Service LenovoVantageService -StartupType Automatic; Start-Service LenovoVantageService.
- Not verified: threshold holds after reboot without the service; ads gone. Nothing written to the battery.

## 2026-11-30 11:40 - Charge threshold button dropped
- Request: do not touch the battery threshold, only silence notifications.
- Actions: none on the battery; option C stopped after the read test. Vantage service stays Manual/stopped.

## 2026-11-30 21:30 - Commit/push, lid close check (read only)
- Request: commit and push; check the lid close problem seen earlier.
- Actions: scanned pending changes for saved Wi-Fi names and secrets, committed and pushed 2b9c840. Read LidGpuSaver log, System events, battery report.
- Result on 0.3.4: lid closed on battery about 7.2 W average (12:48-16:04, includes 10 min lid open), standby 0.63 W, but 17.1 W (17:59-20:25, saving, GPU snapshots almost all 0%) until critical battery at 20:25. At 17:51:46 the lid opened but LID_OPENED was handled 69 s later; the following close took until 17:59:48 to apply fully.
- Not verified: cause of the slowdown and of the 17 W run; no code or setting changed.

## 2026-11-30 21:33 - lid-gpu-saver 0.3.5
- Request: user approved the lid open fix and power logging.
- Actions: backed up v0.3.4; changed Saver, GpuDetector, CpuCap, Program, added PowerProbe; update.ps1 run elevated.
- Result: simulated open in the middle of a 20 s scan: dummy process thawed after 16.2 s on 0.3.4, under 0.02 s on 0.3.5. Running version 0.3.5.
- Not verified: real lid close/open, bounce open-close, slow resume, cause of the 17 W run. Not committed.

## 2026-12-02 17:58 - media-controller 0.30.0: pixel crab card for Claude/Codex
- Request: user sent a video of a Touch Bar pixel crab showing Claude Code state (Ready / Thinking / Needs you / Done) and wanted the same on the glass bar; chose all states (extra hooks) and then a single crab above the bar.
- Actions: reference video moved from C:\Users\letha\Downloads to D:\Downloads\glassbar-reference\reference.mp4. Backed up glass-media-bar.py, agent-status.py, VERSION and ~/.claude/settings.json to versions\media-controller\v0.29.2\. Rewrote agent-status.py (states ready/tool/post/needs), replaced the agent list renderer with one crab card, added SessionStart, PreToolUse, PostToolUse and Notification (permission_prompt|elicitation_dialog) hooks to ~/.claude/settings.json. VERSION 0.30.0, CHANGELOG. Restarted the bar.
- Result: offline render of all five states looks right; simulated hook sequence gives the expected states (idle notification after Done is ignored), 51-76 ms per hook call; bar restarted (pid 10196), no errors in the log, 6.7% of one core while animating; this session's file already shows "Running command" from the new PreToolUse hook.
- Not verified: the live bar on screen (it is excluded from screenshots), a real permission prompt, real Codex session. Not committed.

## 2026-12-02 18:00 - media-controller 0.31.0: tap the crab for model / context
- Request: user asked to add the tap-to-show model and context view from the reference video.
- Actions: backed up glass-media-bar.py, VERSION and ~/.claude/statusline.ps1 to versions\media-controller\v0.30.0\. statusline.ps1 writes agent-status\claude-<sid>.info (model, effort, context used/size/%, cost, lines +/-). glass-media-bar.py reads it, tap toggles an info view for 8 s. agent-status.py end also removes the .info. VERSION 0.31.0, CHANGELOG. Restarted the bar.
- Result: offline render of the info view (real data, a 82% example, no-data and Codex cases) looks right; this session's .info is written by the status line; bar restarted (pid 9104), no errors in the log.
- Not verified: an actual tap on the live bar (not visible to screenshots). Not committed.

## 2026-12-02 18:12 - media-controller 0.32.0: Clawd with 15 moods (ported from ClaudeBar)
- Request: user found the crab too plain and asked for the source with the emotes from the video.
- Actions: searched the web; closest match is ClaudeBar (github.com/DanielIbraev/claude-touch-bar, MIT). Downloaded Clawd.swift, ClaudeWidgets.swift, Theme.swift and LICENSE to media-controller\third_party\claudebar\ (read in full, reference only, not run). New media-controller\clawd.py (port, MIT notice). glass-media-bar.py: Clawd replaces the old sprite, mood mapping from session state, tap = info view + poke, calmer frame rate when idle. VERSION 0.32.0, CHANGELOG, README licence line. Restarted the bar.
- Result: all 15 moods rendered offline and look like the ClaudeBar sprite; state cards render; bar restarted (pid 10888), no errors; 4.9% of one core while Clawd animates (steady state).
- Not verified: taps on the live bar, music/charging/limit-based pokes. Missed step: glass-media-bar.py 0.31.0 was not copied to versions\ before this change (0.30.0 copy exists). Not committed.

## 2026-12-02 18:43 - media-controller 0.33.0: Clawd merged with the Claude usage card
- Request: user asked to merge the Clawd card with the bar below; chose the Claude usage card.
- Actions: backed up glass-media-bar.py, clawd.py, VERSION to versions\media-controller\v0.32.0\. glass-media-bar.py: usage rows split into _draw_usage_body, new _crab_card / crab_card_height / usage_incident, render_agents takes the usage view, App.draw / layout_height / on_press updated. VERSION 0.33.0, CHANGELOG. Restarted the bar.
- Result: offline render of merged card (working, info view, done with an incident, usage off) looks right; bar restarted (pid 19852), no new errors; about 8% of one core while Clawd animates (was 4.9% with the smaller card).
- Not verified: the live bar on screen (excluded from screenshots), taps on the live bar. Not committed.

## 2026-12-03 08:08 - media-controller 0.34.0: livelier Clawd animations
- Request: user found Clawd still short on animation and less lively than the reference video.
- Actions: re-read the reference video at 8 fps (crops of the crab, D:\Downloads\glassbar-reference\reference.mp4) to list its moves. Backed up clawd.py and glass-media-bar.py to versions\media-controller\v0.33.0\. clawd.py: idle shuffle, working startle "!" + steam puffs + typing cursor (spinner removed), needs "?" + foot tap, done squash-and-jump hops + confetti + checkered flag. glass-media-bar.py: happy (Done) mood lasts 8 s. VERSION 0.34.0, CHANGELOG. Restarted the bar.
- Result: offline frame sheets of idle / working / needs / done look as intended; merged card render fine; bar restarted, no new errors; about 8% of one core while Clawd animates (same as 0.33.0).
- Not verified: the live bar on screen (excluded from screenshots). Not committed.

## 2026-12-03 08:30 - media-controller 0.35.0: hammer, long legs, shrug
- Request: user pointed out (screenshots from the reference video) that Clawd hammers while working and has longer legs, then that the "Needs you" pose only lacks a shrug.
- Actions: clawd.py: body rows 0-6 with 3-pixel legs, hammer raise/strike (ClaudeBar's hammer pixels) with impact sparks while working, shrug pose for attention, "?" moved right. glass-media-bar.py: CRAB_TEXT_X moved right (21.5 sprite pixels + 8). VERSION 0.35.0, CHANGELOG. Restarted the bar.
- Result: offline frames of working (hammer up/down), needs (shrug) and the merged card look right; bar restarted (pids 3640/8288), no errors; 8.3% of one core while animating.
- Missed step: clawd.py 0.34.0 was not copied to versions\ before this change (v0.33.0 copy exists; the 0.34.0 changes are described in CHANGELOG). Not verified on the live screen. Not committed.

## 2026-12-03 08:37 - media-controller 0.36.0: video proportions, bigger Clawd, smooth hammer swing
- Request: user said the animation still did not match the video and the crab's proportions were wrong; the hammer had only two poses and should show the whole swing; bigger crab allowed (or give him his own side of the row); body should tilt and the hammer should pause on impact to feel heavy.
- Actions: extracted all 736 frames of the reference video and measured the crab (ASCII pink masks, crops of ready and working frames). Backed up clawd.py, glass-media-bar.py, VERSION to versions\media-controller\v0.35.0\. clawd.py: new 16 x 11 grid, hammer_angle() / _hammer_cells() (rasterised hammer at any angle, cached per degree), lean (1-pixel shear), hit-stop, impact flash. glass-media-bar.py: CRAB_H 56, CLAWD_P 3.2, CRAB_TEXT_X, layer width, title/subtitle/info rows centred on the row. VERSION 0.36.0, CHANGELOG. Restarted the bar.
- Result: frame-by-frame render of one swing shows lift, hold, 5 strike frames, impact; merged card renders fine; bar restarted (pids 24052/29804), no errors; 10.9% of one core while animating at 20 fps (was ~8% with the smaller crab).
- Not verified: the live bar on screen. On battery the animation runs at 4 fps (anim_fps_battery), so the swing will look choppy there. Not committed.

## 2026-12-03 09:24 - media-controller 0.38.0: Clawd v2 (official proportions, scenes per activity)
- Request: user wanted whole-body tilt, lower hammer/hand, better body/leg proportions; then the official Clawd proportions (reference image); approved the v2 hammer and asked for more scenes like the references (laptop typing, detective with magnifier, headphones with notes, thought bubble, chef with pan = "Noodling").
- Actions: hand-placed v1 working frames (draw-working.py) went through two review rounds, then replaced by clawd-art\draw-v2.py: crab() with unit-aligned whole-body tilt, props as pixel stamps, 21 tags (147 frames) written to clawd.ase (40 x 28). clawd_art.py: new canvas constants (ANCHOR_X, FEET, ART_SCALE), art placed by its left arm and feet. glass-media-bar.py: CRAB_H 66, CRAB_TEXT_X, mood per activity (TYPING_ACTS / SEARCH_ACTS / COOKING_VERBS / thinking), jam while music plays (MEDIA_PLAYING set in tick), fallback to "working" for the code Clawd. 0.37.1 copies rebuilt in versions\media-controller\v0.37.1\ by reverting these edits (files were edited before the copy again), plus the 0.37.1 clawd.ase and make-template.py; make-template.py, draw-working.py and two preview GIFs removed from clawd-art\. README in clawd-art rewritten. VERSION 0.38.0, CHANGELOG. Restarted the bar.
- Result: zoomed renders of every new scene and of the cards (thinking, typing, searching, hammer, needs, done, idle with music) look right; bar restarted (pids 33456/3604), no errors, 9.2% of one core.
- Not verified: the live bar on screen; LibreSprite still has the old 28 x 17 file open (saving there would overwrite the new file). The libresprite MCP zoom call from earlier never returned. Not committed.

## 2026-12-03 09:31 - media-controller 0.38.1: fixes from the live-bar video
- Request: user recorded the live bar (D:\Tools\desktop-tweaks\672f2f6d-ec16-4785-a851-75c62083604a.mp4, 21 s) and asked if it looks right.
- Actions: extracted frames (1 fps sheet + zoomed crops). Seen: scenes switch with the activity as intended (searching, typing, hammer); hammer + impact flash overlapped the state text; impact flash a big white block; magnifier looked like a white ball. draw-v2.py: new LENS stamp, brown handle, hammer handle 6, smaller impact star; glass-media-bar.py: CRAB_TEXT_X +8, crab layer clipped at the text. clawd.ase rewritten. VERSION 0.38.1, CHANGELOG. Restarted the bar.
- Result: zoomed renders of the fixed frames look right; bar restarted (pids 2652/7368), no errors.
- Missed step: no copy of the 0.38.0 files was taken before these edits; versions\media-controller\v0.38.0\NOTE.txt lists exactly what changed. Not verified on the live screen. Not committed.

## 2026-12-17 21:05 — lid-gpu-saver 0.3.6: timeout lệnh ngoài thật sự hoạt động
- Yêu cầu: user hỏi lỗi hôm qua, mở máy lên thì cực kỳ lag như bị khóa xung; đồng ý sửa.
- Chẩn đoán: log + Event Log 2026-12-16 07:58-08:08 (resume Modern Standby khi đang dùng pin, Windows rất chậm; 08:06:31 cắm sạc, `powercfg /overlaysetactive OVERLAY_SCHEME_MAX` treo, worker LidGpuSaver treo theo nên máy kẹt ở Best power efficiency; user khởi động lại 08:07:48). Không có sự kiện Kernel-Processor-Power 37. Chi tiết trong known-issues.md.
- Thực hiện: backup versions\lid-gpu-saver\v0.3.5\ (src, exe, config, README, VERSION); src\Controllers.cs Run(): đọc stdout/stderr bất đồng bộ, quá 15 s thì kill và ghi log `command timeout`; Program.Version/VERSION 0.3.6; CHANGELOG; known-issues. Test harness ở scratchpad; update.ps1 chạy với quyền admin.
- Kết quả: lệnh treo 40 s bị kill đúng sau 15,0 s, tiến trình con không còn sót; powercfg bình thường vẫn chạy (exit 0). LidGpuSaver v0.3.6 chạy (PID 29956, admin), profile AC áp dụng (OVERLAY_SCHEME_MAX exit 0), status.json version 0.3.6.
- Chưa kiểm chứng: trường hợp powercfg treo thật trên máy (chưa tái hiện được); vì sao powercfg treo sau resume. Dòng "RECOVERY: lifted 30 per-process CPU cap(s)" lúc khởi động chỉ đếm các job riêng còn tồn tại (đã gỡ cap trước đó), không phải cap bị kẹt.

## 2026-12-17 21:15 — Push lên GitHub
- Yêu cầu: user bảo push lên git.
- Thực hiện: nhánh mới lid-gpu-saver-0.3.6 từ main; commit 2cf3eb6 gồm lid-gpu-saver 0.3.6 và các thay đổi media-controller 0.30.0-0.38.1 chưa commit từ các phiên trước; không đưa file 672f2f6d-...mp4 (video quay màn hình). Đã quét secret, không thấy. git push -u origin lid-gpu-saver-0.3.6.
- Chưa làm: chưa merge vào main, chưa mở PR.
