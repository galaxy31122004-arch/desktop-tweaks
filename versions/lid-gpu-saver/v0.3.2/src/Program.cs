// Lid GPU Saver - entry point: hidden window for power notifications, tray icon, CLI test modes.
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;

namespace LidGpuSaver
{
    static class Program
    {
        public const string Version = "0.3.2";

        [STAThread]
        static int Main(string[] args)
        {
            string baseDir = Path.GetDirectoryName(System.Reflection.Assembly.GetExecutingAssembly().Location);
            Config cfg;
            try { cfg = Config.Load(baseDir); }
            catch (Exception ex)
            {
                Native.AttachConsole(-1);
                Console.Error.WriteLine("config.json error: " + ex.Message);
                return 2;
            }
            Log.Init(cfg.Resolve(cfg.logPath));

            if (args.Length > 0) return Cli(cfg, args);

            bool created;
            using (var mutex = new Mutex(true, "Local\\LidGpuSaver_single_instance", out created))
            {
                if (!created) { Log.Write("another instance is running, exiting"); return 1; }
                Log.Write("start v" + Version + " pid " + Process.GetCurrentProcess().Id + " admin=" + Native.IsAdmin()
                          + " power=" + (PowerSource.OnAC() ? "AC" : "battery"));
                if (!Native.IsAdmin() && cfg.gpu.lockClocks)
                    Log.Write("WARNING: not elevated, nvidia-smi -lgc will fail (run via the scheduled task with highest privileges)");

                var saver = new Saver(cfg);
                saver.Start();
                saver.StartProfiles();
                AppDomain.CurrentDomain.UnhandledException += (s, e) => { Log.Write("FATAL: " + e.ExceptionObject); saver.Shutdown("unhandled exception"); };
                Application.ThreadException += (s, e) => Log.Write("UI exception: " + e.Exception);
                Microsoft.Win32.SystemEvents.SessionEnding += (s, e) => saver.Shutdown("session ending");
                AppDomain.CurrentDomain.ProcessExit += (s, e) => saver.Shutdown("process exit");

                Application.EnableVisualStyles();
                using (var win = new PowerWindow(saver))
                using (var tray = cfg.showTrayIcon ? new Tray(cfg, saver) : null)
                {
                    Application.Run();
                }
                saver.Shutdown("exit");
                Log.Write("exit");
            }
            return 0;
        }

        static int Cli(Config cfg, string[] args)
        {
            Native.AttachConsole(-1);
            Log.Echo = true;
            Console.WriteLine();
            string cmd = args[0].ToLowerInvariant();
            if (cmd == "--dry-run") { Saver.DryRun(cfg); return 0; }
            if (cmd == "--scan-serial")
            {
                int session;
                Native.ProcessIdToSessionId(Process.GetCurrentProcess().Id, out session);
                var tree = ProcessTree.Snapshot();
                var sw = Stopwatch.StartNew();
                var h = SerialDetector.Holders(tree, session, 10000);
                Log.Write("scan-serial: ports=[" + string.Join(", ", SerialDetector.UsbSerialPorts()) + "] holders="
                          + (h == null ? "scan failed" : "[" + string.Join(",", h) + "]") + " in " + sw.ElapsedMilliseconds + " ms");
                return 0;
            }
            if (cmd == "--simulate" && args.Length >= 2)
            {
                // Full close/open cycle without touching the lid. Use a test copy with its own config.
                int secs = int.Parse(args[1]);
                var saver = new Saver(cfg);
                saver.Start();
                Thread.Sleep(500);
                Log.Write("simulate: lid closed for " + secs + " s");
                saver.Simulate(0);
                Thread.Sleep(secs * 1000);
                Log.Write("simulate: lid opened");
                saver.Simulate(1);
                saver.Shutdown("simulate done");
                return 0;
            }
            if (cmd == "--test-display")
            {
                // Asks the driver only (CDS_TEST): the screen does not change.
                Log.Write("test-display: current " + DisplayMode.Text());
                Log.Write("test-display: ac " + DisplayMode.Set(cfg.profiles.ac, true));
                Log.Write("test-display: battery " + DisplayMode.Set(cfg.profiles.battery, true));
                return 0;
            }
            if (cmd == "--test-cpucap" && args.Length >= 2)
            {
                // Measure one process for N s, cap it (real CpuCap path, threshold 0), measure again, lift.
                int pid = int.Parse(args[1]);
                int secs = args.Length >= 3 ? int.Parse(args[2]) : 5;
                int session;
                Native.ProcessIdToSessionId(Process.GetCurrentProcess().Id, out session);
                cfg.cpuLimit.thresholdPercentOfCore = 0;
                var cap = new CpuCap(cfg, session, Process.GetCurrentProcess().Id);
                Func<double> measure = () =>
                {
                    var p0 = Process.GetProcessById(pid).TotalProcessorTime;
                    Thread.Sleep(secs * 1000);
                    return (Process.GetProcessById(pid).TotalProcessorTime - p0).TotalSeconds / secs * 100;
                };
                Log.Write("test-cpucap: before " + measure().ToString("0") + "% of one core");
                var tree = ProcessTree.Snapshot();
                var only = new ProcessTree();
                ProcInfo pi;
                if (!tree.ByPid.TryGetValue(pid, out pi)) { Log.Write("no such pid"); return 1; }
                only.ByPid[pid] = pi;
                cap.Scan(only, new System.Collections.Generic.HashSet<int>());   // baseline
                Thread.Sleep(1000);
                cap.Scan(only, new System.Collections.Generic.HashSet<int>());   // caps it
                Log.Write("test-cpucap: capped=" + cap.Count + ", with cap " + measure().ToString("0") + "% of one core (cap = "
                          + cfg.cpuLimit.capPercentOfMachine + "% of " + Environment.ProcessorCount + " CPUs)");
                cap.Release();
                Log.Write("test-cpucap: after release " + measure().ToString("0") + "% of one core");
                return 0;
            }
            if (cmd == "--test-profile" && args.Length >= 2)
            {
                // Applies one profile once. Use a test copy whose config has no display/overlay values.
                var saver = new Saver(cfg);
                saver.Start();
                saver.TestProfile(args[1].ToLowerInvariant() == "ac");
                saver.Shutdown("test-profile done");
                return 0;
            }
            if (cmd == "--test-gpu")
            {
                Log.Write("test-gpu: admin=" + Native.IsAdmin());
                bool ok = GpuController.Lock(cfg.gpu);
                string o;
                GpuController.Run(cfg.gpu.nvidiaSmiPath, "--query-gpu=clocks.gr,clocks.max.gr,power.draw --format=csv,noheader", out o);
                Log.Write("test-gpu: while locked: " + o.Trim());
                GpuController.Reset(cfg.gpu);
                Log.Write("test-gpu: " + (ok ? "clock locking WORKS" : "clock locking NOT available -> set gpu.lockClocks=false or use fallback commands"));
                return ok ? 0 : 1;
            }
            if (cmd == "--test-freeze" && args.Length >= 3)
            {
                int pid = int.Parse(args[1]);
                string level = args[2];
                int secs = args.Length >= 4 ? int.Parse(args[3]) : 5;
                var tree = ProcessTree.Snapshot();
                ProcInfo p;
                if (!tree.ByPid.TryGetValue(pid, out p)) { Log.Write("no such pid"); return 1; }
                if (Protection.IsBlacklisted(p.Name)) { Log.Write("refused: " + p.Name + " is on the system blacklist"); return 1; }
                var it = FreezeController.Apply(p, level, cfg.freeze.throttleCpuPercent, "cli test");
                if (it == null) return 1;
                Log.Write("test-freeze: " + p.Name + " pid " + pid + " level=" + it.level + ", holding " + secs + " s");
                Thread.Sleep(secs * 1000);
                bool ok = FreezeController.Undo(it);
                Log.Write("test-freeze: undo " + (ok ? "ok" : "FAILED"));
                return ok ? 0 : 1;
            }
            Console.WriteLine("LidGpuSaver " + Version);
            Console.WriteLine("  (no args)                      run in background");
            Console.WriteLine("  --dry-run                      show what a lid close would do now (changes nothing)");
            Console.WriteLine("  --test-gpu                     nvidia-smi -lgc then -rgc (needs admin)");
            Console.WriteLine("  --test-freeze <pid> <eco|throttle|suspend> [sec]   freeze then restore one process");
            return 0;
        }
    }

    /// Invisible top-level window (not message-only) that receives WM_POWERBROADCAST.
    class PowerWindow : NativeWindow, IDisposable
    {
        readonly Saver _saver;
        IntPtr _lidReg, _acReg;

        public PowerWindow(Saver saver)
        {
            _saver = saver;
            CreateHandle(new CreateParams { Caption = "LidGpuSaver", Style = 0, ExStyle = 0x80 /*WS_EX_TOOLWINDOW*/ });
            Guid g1 = Native.GUID_LIDSWITCH_STATE_CHANGE, g2 = Native.GUID_ACDC_POWER_SOURCE;
            _lidReg = Native.RegisterPowerSettingNotification(Handle, ref g1, 0);
            _acReg = Native.RegisterPowerSettingNotification(Handle, ref g2, 0);
            Log.Write("registered lid=" + (_lidReg != IntPtr.Zero) + " acdc=" + (_acReg != IntPtr.Zero));
        }

        protected override void WndProc(ref Message m)
        {
            if (m.Msg == Native.WM_POWERBROADCAST && m.WParam.ToInt64() == Native.PBT_POWERSETTINGCHANGE && m.LParam != IntPtr.Zero)
            {
                Guid g = (Guid)Marshal.PtrToStructure(m.LParam, typeof(Guid));
                int len = Marshal.ReadInt32(m.LParam, 16);
                int val = len >= 4 ? Marshal.ReadInt32(m.LParam, 20) : (len >= 1 ? Marshal.ReadByte(m.LParam, 20) : -1);
                if (g == Native.GUID_LIDSWITCH_STATE_CHANGE) { Log.Write("event: lid=" + val); _saver.OnLidEvent(val); }
                else if (g == Native.GUID_ACDC_POWER_SOURCE) { Log.Write("event: power source=" + val + " (0=AC,1=DC,2=UPS)"); _saver.OnPowerSourceEvent(val); }
                m.Result = new IntPtr(1);
                return;
            }
            if (m.Msg == 0x0016 /*WM_ENDSESSION*/ && m.WParam != IntPtr.Zero) _saver.Shutdown("WM_ENDSESSION");
            base.WndProc(ref m);
        }

        public void Dispose()
        {
            if (_lidReg != IntPtr.Zero) Native.UnregisterPowerSettingNotification(_lidReg);
            if (_acReg != IntPtr.Zero) Native.UnregisterPowerSettingNotification(_acReg);
            DestroyHandle();
        }
    }

    class Tray : IDisposable
    {
        readonly NotifyIcon _icon;
        readonly Config _cfg;
        readonly Saver _saver;
        readonly ToolStripMenuItem _status, _work, _off;

        public Tray(Config cfg, Saver saver)
        {
            _cfg = cfg; _saver = saver;
            var menu = new ContextMenuStrip();
            _status = new ToolStripMenuItem("...") { Enabled = false };
            _work = new ToolStripMenuItem("Cháº¿ Ä‘á»™ lÃ m viá»‡c (gáº­p mÃ¡y chá»‰ táº¯t mÃ n hÃ¬nh)", null, (s, e) => Toggle("work"));
            _off = new ToolStripMenuItem("Ã‰p táº¯t cháº¿ Ä‘á»™ lÃ m viá»‡c (tiáº¿t kiá»‡m tá»‘i Ä‘a)", null, (s, e) => Toggle("save"));
            menu.Items.Add(_status);
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add(_work);
            menu.Items.Add(_off);
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("Má»Ÿ log", null, (s, e) => { try { Process.Start(cfg.Resolve(cfg.logPath)); } catch { } });
            menu.Items.Add("ThoÃ¡t (khÃ´i phá»¥c má»i thá»©)", null, (s, e) => Application.Exit());
            menu.Opening += (s, e) => Refresh();
            _icon = new NotifyIcon { Icon = MakeIcon(), Text = "Lid GPU Saver " + Program.Version, ContextMenuStrip = menu, Visible = true };
        }

        void Refresh()
        {
            _status.Text = "Lid GPU Saver " + Program.Version + ": " + _saver.Status;
            _work.Checked = File.Exists(_cfg.Resolve(_cfg.workMode.flagFile));
            _off.Checked = File.Exists(_cfg.Resolve(_cfg.workMode.forceOffFile));
        }

        void Toggle(string mode)
        {
            _saver.RequestMode(_saver.CurrentMode() == mode ? "auto" : mode);
        }

        static Icon MakeIcon()
        {
            using (var bmp = new Bitmap(16, 16))
            {
                using (var g = Graphics.FromImage(bmp))
                {
                    g.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
                    g.Clear(Color.Transparent);
                    using (var pen = new Pen(Color.White, 1.6f)) g.DrawRectangle(pen, 1.5f, 3.5f, 13f, 8f);
                    using (var br = new SolidBrush(Color.FromArgb(118, 185, 0))) g.FillRectangle(br, 4, 6, 8, 3);
                    using (var pen = new Pen(Color.White, 1.6f)) g.DrawLine(pen, 0, 13.5f, 16, 13.5f);
                }
                return Icon.FromHandle(bmp.GetHicon());
            }
        }

        public void Dispose() { _icon.Visible = false; _icon.Dispose(); }
    }
}
