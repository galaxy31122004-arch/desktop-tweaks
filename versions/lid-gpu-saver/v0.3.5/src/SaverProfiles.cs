// Lid GPU Saver - main power flow: per-power-source profile (display mode, Windows power mode, lid mode),
// mode requests from other tools (mode.request) and the published state (status.json).
// Everything here runs on the Saver worker thread.
using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;

namespace LidGpuSaver
{
    public static class DisplayMode
    {
        [DllImport("user32.dll", CharSet = CharSet.Ansi)]
        static extern bool EnumDisplaySettings(string dev, int mode, byte[] dm);
        [DllImport("user32.dll", CharSet = CharSet.Ansi)]
        static extern int ChangeDisplaySettingsEx(string dev, byte[] dm, IntPtr hwnd, int flags, IntPtr lParam);

        // DEVMODEA is 156 bytes: dmSize @36, dmFields @40, dmPelsWidth @108, dmPelsHeight @112, dmDisplayFrequency @120
        const int ENUM_CURRENT = -1, CDS_UPDATEREGISTRY = 1, CDS_TEST = 2;
        const int DM_FIELDS = 0x80000 | 0x100000 | 0x400000;

        static byte[] Read(string dev)
        {
            var dm = new byte[156];
            BitConverter.GetBytes((short)156).CopyTo(dm, 36);
            return EnumDisplaySettings(dev, ENUM_CURRENT, dm) ? dm : null;
        }

        static string Device() { var s = System.Windows.Forms.Screen.PrimaryScreen; return s == null ? null : s.DeviceName; }

        public static bool Current(out int w, out int h, out int hz)
        {
            w = h = hz = 0;
            string dev = Device();
            if (dev == null) return false;
            var dm = Read(dev);
            if (dm == null) return false;
            w = BitConverter.ToInt32(dm, 108); h = BitConverter.ToInt32(dm, 112); hz = BitConverter.ToInt32(dm, 120);
            return true;
        }

        public static string Text()
        {
            int w, h, hz;
            return Current(out w, out h, out hz) ? w + "x" + h + "@" + hz : "";
        }

        public static bool Is(ProfileCfg p)
        {
            int w, h, hz;
            return Current(out w, out h, out hz) && w == p.width && h == p.height && hz == p.hz;
        }

        /// testOnly = ask the driver (CDS_TEST), the screen does not change.
        public static string Set(ProfileCfg p, bool testOnly)
        {
            string dev = Device();
            if (dev == null) return "no primary display";
            var dm = Read(dev);
            if (dm == null) return "EnumDisplaySettings failed";
            int cw = BitConverter.ToInt32(dm, 108), ch = BitConverter.ToInt32(dm, 112), chz = BitConverter.ToInt32(dm, 120);
            string target = p.width + "x" + p.height + "@" + p.hz;
            if (!testOnly && cw == p.width && ch == p.height && chz == p.hz) return "already " + target;
            BitConverter.GetBytes(p.width).CopyTo(dm, 108);
            BitConverter.GetBytes(p.height).CopyTo(dm, 112);
            BitConverter.GetBytes(p.hz).CopyTo(dm, 120);
            BitConverter.GetBytes(DM_FIELDS).CopyTo(dm, 40);
            int t = ChangeDisplaySettingsEx(dev, dm, IntPtr.Zero, CDS_TEST, IntPtr.Zero);
            if (t != 0) return target + " not supported (code " + t + ")";
            if (testOnly) return target + " supported";
            int r = ChangeDisplaySettingsEx(dev, dm, IntPtr.Zero, CDS_UPDATEREGISTRY, IntPtr.Zero);
            return r == 0 ? "changed " + cw + "x" + ch + "@" + chz + " -> " + target : "failed (code " + r + ")";
        }
    }

    public partial class Saver
    {
        const int DisplayRetries = 60;              // one try per tick (5 s), about 5 minutes
        const int ManualWindowSeconds = 120;        // flipped back this soon after a re-apply = the user's choice

        Timer _profileTimer, _requestTimer;
        bool _profilesOn;
        int _profAc = -1;                           // 1 = AC, 0 = battery, -1 = nothing applied yet
        bool _dispPending, _userOverride;
        int _dispTries, _tickQueued;
        DateTime _reassertAt = DateTime.MinValue;
        string _lastStatus;
        bool _dGpuOff;                              // this program disabled the dGPU (re-enabled on exit)

        /// Exit: never leave the dGPU disabled behind us.
        void RestoreDevicesOnExit()
        {
            if (_dGpuOff) { GpuController.SetDevice(_cfg.gpu.dGpuInstanceId, true); _dGpuOff = false; }
        }

        string RequestPath() { return _cfg.Resolve(_cfg.statusFiles.requestFile); }
        string StatusPath() { return _cfg.Resolve(_cfg.statusFiles.statusFile); }

        /// Background mode only (never in the CLI test commands).
        public void StartProfiles()
        {
            _profilesOn = _cfg.profiles.enabled;
            Post(ProfileTick);
            _profileTimer = new Timer(_ =>
            {
                if (Interlocked.CompareExchange(ref _tickQueued, 1, 0) == 0)
                    Post(() => { Interlocked.Exchange(ref _tickQueued, 0); ProfileTick(); });
            }, null, 5000, 5000);
            _requestTimer = new Timer(_ => { if (File.Exists(RequestPath())) Post(HandleRequest); }, null, 1000, 1000);
        }

        /// Test hook: apply one profile and consume a pending request. Use a test copy with its own config.
        public void TestProfile(bool ac)
        {
            Post(() => { _profilesOn = true; ApplyProfile(ac); DisplayTick(); HandleRequest(); PublishStatus(); });
        }

        /// Mode change from the tray (same path as a request from another tool).
        public void RequestMode(string mode) { Post(() => SetManualMode(mode, "tray")); }

        void ProfileTick()
        {
            if (_profilesOn)
            {
                int src = PowerSource.State();
                if (src >= 0 && src != _profAc) ApplyProfile(src == 1);
                DisplayTick();
            }
            PublishStatus();
        }

        void ApplyProfile(bool ac)
        {
            _profAc = ac ? 1 : 0;
            var p = ac ? _cfg.profiles.ac : _cfg.profiles.battery;
            Log.Write("profile: " + (ac ? "AC" : "battery"));
            _dispPending = HasDisplay(p); _dispTries = 0; _userOverride = false;
            if (!string.IsNullOrEmpty(p.overlay))
            {
                string o;
                int code = GpuController.Run("powercfg.exe", "/overlaysetactive " + p.overlay, out o);
                Log.Write("profile: power mode " + p.overlay + " -> exit " + code);
            }
            if (IsMode(p.lidMode)) { WriteMode(p.lidMode); Log.Write("profile: lid mode " + p.lidMode); }
            if ((p.dGpu == "on" || p.dGpu == "off") && !string.IsNullOrEmpty(_cfg.gpu.dGpuInstanceId))
            {
                bool on = p.dGpu == "on";
                if (GpuController.SetDevice(_cfg.gpu.dGpuInstanceId, on) || on) _dGpuOff = !on;
            }
            RescanIfClosed();
        }

        static bool HasDisplay(ProfileCfg p) { return p.width > 0 && p.height > 0 && p.hz > 0; }

        // A power change is only handled once the display really is in the target mode: after a lid close
        // or sleep it is often not ready, so failed attempts are retried. If Windows puts the panel back
        // into the other profile's mode it is set again; flipped back within 2 minutes = manual, left alone.
        void DisplayTick()
        {
            if (_profAc < 0) return;
            var cur = _profAc == 1 ? _cfg.profiles.ac : _cfg.profiles.battery;
            var other = _profAc == 1 ? _cfg.profiles.battery : _cfg.profiles.ac;
            if (!HasDisplay(cur)) return;
            if (!_dispPending && !_userOverride && HasDisplay(other) && DisplayMode.Is(other))
            {
                if ((DateTime.Now - _reassertAt).TotalSeconds < ManualWindowSeconds)
                {
                    _userOverride = true;
                    Log.Write("display: switched back right after re-apply -> treating as manual, leaving it");
                }
                else
                {
                    Log.Write("display: reverted to the other profile's mode -> re-applying");
                    _dispPending = true; _dispTries = 0; _reassertAt = DateTime.Now;
                }
            }
            if (!_dispPending) return;
            string res = DisplayMode.Set(cur, false);
            _dispTries++;
            if (DisplayMode.Is(cur)) { Log.Write("display ok (" + _dispTries + "): " + res); _dispPending = false; }
            else if (_dispTries >= DisplayRetries) { Log.Write("display: gave up after " + _dispTries + " tries: " + res); _dispPending = false; }
            else if (_dispTries == 1) Log.Write("display: retrying: " + res);
        }

        // ------------------------------------------------------------ lid mode (only this class writes the flags)

        static bool IsMode(string m) { return m == "auto" || m == "work" || m == "save"; }

        public string CurrentMode()
        {
            if (File.Exists(_cfg.Resolve(_cfg.workMode.forceOffFile))) return "save";
            return File.Exists(_cfg.Resolve(_cfg.workMode.flagFile)) ? "work" : "auto";
        }

        void WriteMode(string mode)
        {
            string flag = _cfg.Resolve(_cfg.workMode.flagFile), off = _cfg.Resolve(_cfg.workMode.forceOffFile);
            try
            {
                if (mode == "save" && !File.Exists(off)) File.WriteAllText(off, DateTime.Now.ToString("s"));
                if (mode == "work" && !File.Exists(flag)) File.WriteAllText(flag, DateTime.Now.ToString("s"));
                if (mode != "work" && File.Exists(flag)) File.Delete(flag);
                if (mode != "save" && File.Exists(off)) File.Delete(off);
            }
            catch (Exception ex) { Log.Write("lid mode " + mode + " failed: " + ex.Message); }
        }

        void SetManualMode(string mode, string from)
        {
            if (!IsMode(mode)) { Log.Write("mode request ignored from " + from); return; }
            WriteMode(mode);
            Log.Write("lid mode -> " + mode + " (" + from + ")");
            RescanIfClosed();
            PublishStatus();
        }

        void RescanIfClosed() { if (_lidClosed && _scanTimer != null) ScheduleScan(0); }

        /// mode.request is written by non-elevated tools: only the three mode words are accepted.
        void HandleRequest()
        {
            string path = RequestPath(), text = null;
            try
            {
                var fi = new FileInfo(path);
                if (!fi.Exists) return;
                if (fi.Length <= 16) text = File.ReadAllText(path).Trim().ToLowerInvariant();
                File.Delete(path);
            }
            catch (IOException) { return; }                 // writer busy: next timer tick
            catch (UnauthorizedAccessException ex) { Log.Write("mode request: " + ex.Message); return; }
            SetManualMode(text, "mode.request");
        }

        // ------------------------------------------------------------ published state

        /// status.json: what the other tools read. Written atomically, and only when something changed.
        void PublishStatus()
        {
            var d = new Dictionary<string, object>();
            d["version"] = Program.Version;
            d["pid"] = _myPid;
            int src = PowerSource.State();
            d["power"] = src == 1 ? "ac" : src == 0 ? "battery" : "unknown";
            d["lid"] = _lidClosed ? "closed" : "open";
            d["mode"] = CurrentMode();
            d["saving"] = _saving;
            d["cpuCapped"] = _cpuCap.Count;
            d["dGpu"] = _dGpuOff ? "off" : "on";
            d["display"] = DisplayMode.Text();
            d["status"] = Status;
            var ser = new JavaScriptSerializer();
            string key = ser.Serialize(d);
            if (key == _lastStatus) return;
            d["updated"] = DateTime.Now.ToString("s");
            string path = StatusPath(), tmp = path + ".tmp";
            try
            {
                File.WriteAllText(tmp, ser.Serialize(d), new UTF8Encoding(false));
                if (File.Exists(path)) File.Replace(tmp, path, null);
                else File.Move(tmp, path);
                _lastStatus = key;
            }
            catch (IOException) { }                         // a reader has it open: retried on the next tick
            catch (UnauthorizedAccessException) { }
        }
    }
}
