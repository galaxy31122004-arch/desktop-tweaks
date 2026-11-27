// Lid GPU Saver - config.json model (JavaScriptSerializer; missing keys keep these defaults).
using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using System.Web.Script.Serialization;

namespace LidGpuSaver
{
    public class ProcMatch
    {
        public string name { get; set; }
        public string cmdlineContains { get; set; }
        public override string ToString()
        {
            return string.IsNullOrEmpty(cmdlineContains) ? name : name + "[" + cmdlineContains + "]";
        }
    }

    public class GpuCfg
    {
        public bool lockClocks { get; set; }
        public int minMHz { get; set; }
        public int maxMHz { get; set; }
        public string nvidiaSmiPath { get; set; }
        public string fallbackLockCommand { get; set; }
        public string fallbackRestoreCommand { get; set; }
        /// PnP instance ID of the discrete GPU that profiles may disable/enable ("" = never touched).
        public string dGpuInstanceId { get; set; }
        public GpuCfg() { dGpuInstanceId = ""; lockClocks = true; minMHz = 300; maxMHz = 600; nvidiaSmiPath = "nvidia-smi.exe"; fallbackLockCommand = ""; fallbackRestoreCommand = ""; }
    }

    public class PowerPlanCfg
    {
        public bool enabled { get; set; }
        public bool batteryOnly { get; set; }
        public int powerSourceDebounceMs { get; set; }
        public string onLidClosed { get; set; }
        public PowerPlanCfg() { enabled = false; batteryOnly = true; powerSourceDebounceMs = 2000; onLidClosed = ""; }
    }

    public class WorkModeCfg
    {
        public string flagFile { get; set; }
        public string forceOffFile { get; set; }
        public bool autoDetect { get; set; }
        public List<ProcMatch> triggerProcesses { get; set; }
        public bool detectSerialPorts { get; set; }
        public int cpuBusyPercent { get; set; }
        public int cpuBusySeconds { get; set; }
        public bool useCpuBusy { get; set; }
        public WorkModeCfg()
        {
            flagFile = "work-mode.flag"; forceOffFile = "work-mode.off"; autoDetect = true;
            triggerProcesses = new List<ProcMatch>(); detectSerialPorts = true;
            cpuBusyPercent = 40; cpuBusySeconds = 30; useCpuBusy = false;
        }
    }

    public class SuspendCfg
    {
        public bool enabled { get; set; }
        public List<string> names { get; set; }
        public SuspendCfg() { enabled = true; names = new List<string>(); }
    }

    public class DetectorCfg
    {
        public bool enabled { get; set; }
        public int settleDelayMs { get; set; }
        public int samplesPerScan { get; set; }
        public int sampleIntervalMs { get; set; }
        public int rescanIntervalMs { get; set; }
        public int minConsecutiveScans { get; set; }
        public double thresholdPercent { get; set; }
        public List<string> engines { get; set; }
        public bool usePresentMon { get; set; }
        public DetectorCfg()
        {
            enabled = true; settleDelayMs = 8000; samplesPerScan = 3; sampleIntervalMs = 1000;
            rescanIntervalMs = 30000; minConsecutiveScans = 2; thresholdPercent = 5;
            engines = new List<string> { "3D", "Compute", "VideoDecode", "VideoEncode" }; usePresentMon = false;
        }
    }

    public class FreezeCfg
    {
        public string defaultLevel { get; set; }
        public string chromiumLevel { get; set; }
        public int throttleCpuPercent { get; set; }
        public bool freezeProcessTree { get; set; }
        public List<string> whitelist { get; set; }
        public Dictionary<string, string> perProcessLevel { get; set; }
        public string statePath { get; set; }
        public FreezeCfg()
        {
            defaultLevel = "suspend"; chromiumLevel = "eco"; throttleCpuPercent = 5; freezeProcessTree = true;
            whitelist = new List<string>(); perProcessLevel = new Dictionary<string, string>();
            statePath = "state/frozen.json";
        }
    }

    /// What one power source means. width/height/hz = 0 leaves the display alone, overlay "" the power mode.
    public class ProfileCfg
    {
        public int width { get; set; }
        public int height { get; set; }
        public int hz { get; set; }
        public string overlay { get; set; }
        public string lidMode { get; set; }
        /// "on" / "off" = enable / disable gpu.dGpuInstanceId with this profile, "" = leave it.
        public string dGpu { get; set; }
        public ProfileCfg() { overlay = ""; lidMode = ""; dGpu = ""; }
    }

    public class CpuLimitCfg
    {
        public bool enabled { get; set; }
        public bool onlyInSaveMode { get; set; }
        public int capPercentOfMachine { get; set; }
        public double thresholdPercentOfCore { get; set; }
        public List<ProcMatch> exemptRoots { get; set; }
        public List<string> exemptNames { get; set; }
        public CpuLimitCfg()
        {
            enabled = false; onlyInSaveMode = true; capPercentOfMachine = 5; thresholdPercentOfCore = 2;
            exemptRoots = new List<ProcMatch>(); exemptNames = new List<string>();
        }
    }

    public class ProfilesCfg
    {
        public bool enabled { get; set; }
        public ProfileCfg ac { get; set; }
        public ProfileCfg battery { get; set; }
        public ProfilesCfg() { enabled = false; ac = new ProfileCfg(); battery = new ProfileCfg(); }
    }

    public class StatusFilesCfg
    {
        public string statusFile { get; set; }
        public string requestFile { get; set; }
        public StatusFilesCfg() { statusFile = "status.json"; requestFile = "mode.request"; }
    }

    public class Config
    {
        public ProfilesCfg profiles { get; set; }
        public StatusFilesCfg statusFiles { get; set; }
        public CpuLimitCfg cpuLimit { get; set; }
        public bool turnOffDisplay { get; set; }
        /// On Modern Standby laptops SC_MONITORPOWER off puts the system into standby (network off).
        public bool displayOffOnModernStandby { get; set; }
        public bool showTrayIcon { get; set; }
        public GpuCfg gpu { get; set; }
        public PowerPlanCfg powerPlan { get; set; }
        public WorkModeCfg workMode { get; set; }
        public List<ProcMatch> protectedRoots { get; set; }
        public SuspendCfg suspendProcesses { get; set; }
        public DetectorCfg gpuDetector { get; set; }
        public FreezeCfg freeze { get; set; }
        public bool onlyWhenNoExternalMonitor { get; set; }
        public int debounceMs { get; set; }
        public string logPath { get; set; }

        public Config()
        {
            profiles = new ProfilesCfg(); statusFiles = new StatusFilesCfg(); cpuLimit = new CpuLimitCfg();
            turnOffDisplay = true; showTrayIcon = true;
            gpu = new GpuCfg(); powerPlan = new PowerPlanCfg(); workMode = new WorkModeCfg();
            protectedRoots = new List<ProcMatch>(); suspendProcesses = new SuspendCfg();
            gpuDetector = new DetectorCfg(); freeze = new FreezeCfg();
            onlyWhenNoExternalMonitor = false; debounceMs = 1500; logPath = "logs/lid-gpu-saver.log";
        }

        [ScriptIgnore] public string BaseDir;

        public string Resolve(string p)
        {
            if (string.IsNullOrEmpty(p)) return p;
            return Path.IsPathRooted(p) ? p : Path.GetFullPath(Path.Combine(BaseDir, p));
        }

        public static Config Load(string baseDir)
        {
            string path = Path.Combine(baseDir, "config.json");
            Config c;
            if (File.Exists(path))
            {
                var ser = new JavaScriptSerializer();
                c = ser.Deserialize<Config>(File.ReadAllText(path, Encoding.UTF8));
            }
            else c = new Config();
            c.BaseDir = baseDir;
            // sanitize
            if (c.gpuDetector.samplesPerScan < 1) c.gpuDetector.samplesPerScan = 1;
            if (c.gpuDetector.sampleIntervalMs < 250) c.gpuDetector.sampleIntervalMs = 250;
            if (c.gpuDetector.minConsecutiveScans < 1) c.gpuDetector.minConsecutiveScans = 1;
            if (c.freeze.throttleCpuPercent < 1) c.freeze.throttleCpuPercent = 1;
            if (c.freeze.throttleCpuPercent > 100) c.freeze.throttleCpuPercent = 100;
            if (c.debounceMs < 0) c.debounceMs = 0;
            return c;
        }
    }

    public static class Log
    {
        static readonly object Gate = new object();
        static string _path;
        public static bool Echo;

        public static void Init(string path)
        {
            _path = path;
            try { Directory.CreateDirectory(Path.GetDirectoryName(path)); } catch { }
        }

        public static void Write(string msg)
        {
            string line = DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss.fff") + "  " + msg;
            lock (Gate)
            {
                if (Echo) { try { Console.WriteLine(line); } catch { } }
                if (_path == null) return;
                try
                {
                    var fi = new FileInfo(_path);
                    if (fi.Exists && fi.Length > 2 * 1024 * 1024)
                    {
                        string old = _path + ".1";
                        if (File.Exists(old)) File.Delete(old);
                        File.Move(_path, old);
                    }
                    File.AppendAllText(_path, line + Environment.NewLine, Encoding.UTF8);
                }
                catch { }
            }
        }
    }
}
