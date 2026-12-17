// Lid GPU Saver - display, GPU clocks, power plan, power source, external monitors, CPU load.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Runtime.InteropServices;

namespace LidGpuSaver
{
    public static class DisplayController
    {
        public static void Off()
        {
            // PostMessage (not SendMessage) so a hung window cannot block us.
            Native.PostMessage(Native.HWND_BROADCAST, Native.WM_SYSCOMMAND, new IntPtr(Native.SC_MONITORPOWER), new IntPtr(2));
        }

        public static void On()
        {
            var a = new Native.INPUT[2];
            a[0].type = 0; a[0].mi.dx = 1; a[0].mi.dwFlags = 1; // MOUSEEVENTF_MOVE
            a[1].type = 0; a[1].mi.dx = -1; a[1].mi.dwFlags = 1;
            Native.SendInput(2, a, Marshal.SizeOf(typeof(Native.INPUT)));
        }

        /// True if an active display path uses a non-internal connector (HDMI, DP, USB-C, wireless...).
        public static bool ExternalMonitorActive()
        {
            const uint QDC_ONLY_ACTIVE_PATHS = 2;
            uint np, nm;
            if (Native.GetDisplayConfigBufferSizes(QDC_ONLY_ACTIVE_PATHS, out np, out nm) != 0) return false;
            const int PATH = 72, MODE = 64;
            IntPtr paths = Marshal.AllocHGlobal((int)Math.Max(1, np) * PATH), modes = Marshal.AllocHGlobal((int)Math.Max(1, nm) * MODE);
            try
            {
                if (Native.QueryDisplayConfig(QDC_ONLY_ACTIVE_PATHS, ref np, paths, ref nm, modes, IntPtr.Zero) != 0) return false;
                for (int i = 0; i < np; i++)
                {
                    uint tech = (uint)Marshal.ReadInt32(paths, i * PATH + 36); // targetInfo.outputTechnology
                    bool internalPanel = tech == 0x80000000 || tech == 6 /*LVDS*/ || tech == 11 /*DP embedded*/ || tech == 13 /*UDI embedded*/;
                    if (!internalPanel) return true;
                }
                return false;
            }
            finally { Marshal.FreeHGlobal(paths); Marshal.FreeHGlobal(modes); }
        }
    }

    public static class GpuController
    {
        public static bool Lock(GpuCfg c)
        {
            string output;
            int code = Run(c.nvidiaSmiPath, "-lgc " + c.minMHz + "," + c.maxMHz, out output);
            bool ok = code == 0 && output.IndexOf("not supported", StringComparison.OrdinalIgnoreCase) < 0
                                 && output.IndexOf("Insufficient", StringComparison.OrdinalIgnoreCase) < 0;
            Log.Write("GPU: nvidia-smi -lgc " + c.minMHz + "," + c.maxMHz + " -> exit " + code + (ok ? " (ok)" : " (FAILED)") + " " + Short(output));
            return ok;
        }

        public static bool Reset(GpuCfg c)
        {
            string output;
            int code = Run(c.nvidiaSmiPath, "-rgc", out output);
            Log.Write("GPU: nvidia-smi -rgc -> exit " + code + " " + Short(output));
            return code == 0;
        }

        /// Enable / disable a PnP device (pnputil, needs admin). 3010 = done after a reboot.
        public static bool SetDevice(string instanceId, bool on)
        {
            if (string.IsNullOrEmpty(instanceId)) return false;
            string output;
            int code = Run("pnputil.exe", (on ? "/enable-device \"" : "/disable-device \"") + instanceId + "\"", out output);
            Log.Write("GPU: " + (on ? "enable" : "disable") + " dGPU -> exit " + code + " " + Short(output));
            return code == 0 || output.IndexOf(on ? "already enabled" : "already disabled", StringComparison.OrdinalIgnoreCase) >= 0;
        }

        public static bool RunCommand(string cmdline, string what)
        {
            if (string.IsNullOrEmpty(cmdline)) return false;
            string output;
            int code = Run("cmd.exe", "/c " + cmdline, out output);
            Log.Write("GPU: " + what + " command -> exit " + code + " " + Short(output));
            return code == 0;
        }

        static string Short(string s)
        {
            s = (s ?? "").Replace("\r", " ").Replace("\n", " ").Trim();
            return s.Length > 200 ? s.Substring(0, 200) + "..." : s;
        }

        const int RunTimeoutMs = 15000;

        public static int Run(string exe, string args, out string output)
        {
            output = "";
            try
            {
                var psi = new ProcessStartInfo(exe, args)
                {
                    UseShellExecute = false, CreateNoWindow = true,
                    RedirectStandardOutput = true, RedirectStandardError = true
                };
                using (var p = Process.Start(psi))
                {
                    // Both streams are read in the background: a blocking ReadToEnd waited for the child to
                    // exit, so the timeout never fired and a hung powercfg froze the worker for good.
                    var outT = p.StandardOutput.ReadToEndAsync();
                    var errT = p.StandardError.ReadToEndAsync();
                    if (!p.WaitForExit(RunTimeoutMs))
                    {
                        try { p.Kill(); } catch { }
                        output = "timeout after " + (RunTimeoutMs / 1000) + " s, killed";
                        Log.Write("command timeout: " + System.IO.Path.GetFileName(exe) + " " + args + " (killed after " + (RunTimeoutMs / 1000) + " s)");
                        return -1;
                    }
                    p.WaitForExit();   // lets the async readers drain
                    output = (outT.Wait(2000) ? outT.Result : "") + " " + (errT.Wait(2000) ? errT.Result : "");
                    return p.ExitCode;
                }
            }
            catch (Exception ex) { output = ex.Message; return -1; }
        }
    }

    public static class PowerPlanController
    {
        public const string PowerSaverGuid = "a1841308-3541-4fab-bc81-f71556f20b4a";

        public static string Active()
        {
            IntPtr p;
            if (Native.PowerGetActiveScheme(IntPtr.Zero, out p) != 0) return null;
            try { return ((Guid)Marshal.PtrToStructure(p, typeof(Guid))).ToString(); }
            finally { Native.LocalFree(p); }
        }

        public static bool Set(string guid)
        {
            Guid g;
            try { g = new Guid(guid); } catch { Log.Write("plan: invalid GUID '" + guid + "'"); return false; }
            uint r = Native.PowerSetActiveScheme(IntPtr.Zero, ref g);
            Log.Write("plan: set active " + guid + " -> " + (r == 0 ? "ok" : "error " + r));
            return r == 0;
        }
    }

    public static class PowerSource
    {
        /// AC = true. Unknown (255) counts as AC, so the power plan is left alone.
        public static bool OnAC()
        {
            Native.SYSTEM_POWER_STATUS s;
            if (!Native.GetSystemPowerStatus(out s)) return true;
            return s.ACLineStatus != 0;
        }

        /// 1 = AC, 0 = battery, -1 = unknown (profiles are not switched on an unknown state).
        public static int State()
        {
            Native.SYSTEM_POWER_STATUS s;
            if (!Native.GetSystemPowerStatus(out s)) return -1;
            return s.ACLineStatus == 1 ? 1 : s.ACLineStatus == 0 ? 0 : -1;
        }
    }

    /// Rolling whole-system CPU load, sampled by the caller every couple of seconds.
    public class CpuLoad
    {
        readonly Queue<KeyValuePair<DateTime, double>> _samples = new Queue<KeyValuePair<DateTime, double>>();
        long _lastIdle, _lastTotal;
        bool _have;

        public void Sample()
        {
            long idle, kernel, user;
            if (!Native.GetSystemTimes(out idle, out kernel, out user)) return;
            long total = kernel + user; // kernel time includes idle
            if (_have)
            {
                long dt = total - _lastTotal, di = idle - _lastIdle;
                if (dt > 0) _samples.Enqueue(new KeyValuePair<DateTime, double>(DateTime.UtcNow, 100.0 * (dt - di) / dt));
            }
            _lastIdle = idle; _lastTotal = total; _have = true;
            while (_samples.Count > 0 && (DateTime.UtcNow - _samples.Peek().Key).TotalSeconds > 600) _samples.Dequeue();
        }

        /// Average load over the last `seconds`; -1 if not enough history yet.
        public double Average(int seconds)
        {
            DateTime from = DateTime.UtcNow.AddSeconds(-seconds);
            double sum = 0; int n = 0; DateTime oldest = DateTime.MaxValue;
            foreach (var kv in _samples)
                if (kv.Key >= from) { sum += kv.Value; n++; if (kv.Key < oldest) oldest = kv.Key; }
            if (n == 0 || (DateTime.UtcNow - oldest).TotalSeconds < seconds * 0.7) return -1;
            return sum / n;
        }
    }
}
