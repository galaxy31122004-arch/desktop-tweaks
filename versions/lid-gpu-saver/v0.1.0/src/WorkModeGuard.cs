// Lid GPU Saver - work mode decision, protected process set, serial-port holders.
using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using Microsoft.Win32;

namespace LidGpuSaver
{
    public static class SerialDetector
    {
        /// USB serial ports present (from HKLM\HARDWARE\DEVICEMAP\SERIALCOMM). Bluetooth virtual ports are ignored.
        public static List<string> UsbSerialPorts()
        {
            var list = new List<string>();
            try
            {
                using (var k = Registry.LocalMachine.OpenSubKey(@"HARDWARE\DEVICEMAP\SERIALCOMM"))
                {
                    if (k == null) return list;
                    foreach (var dev in k.GetValueNames())
                    {
                        if (dev.IndexOf("BthModem", StringComparison.OrdinalIgnoreCase) >= 0) continue;
                        list.Add(Convert.ToString(k.GetValue(dev)) + "=" + dev);
                    }
                }
            }
            catch { }
            return list;
        }

        /// PIDs holding a handle to a serial-port device. Never opens a COM port itself (opening one
        /// toggles DTR/RTS and can reset an ESP32). Uses the system handle table and asks each File
        /// handle for its device type only (FileFsDeviceInformation is answered by the I/O manager
        /// without going to the driver, so it cannot hang on pipes). Runs with a timeout anyway.
        /// Returns null if the scan failed or timed out.
        public static HashSet<int> Holders(ProcessTree tree, int session, int timeoutMs)
        {
            HashSet<int> result = null;
            var t = new Thread(() => { try { result = Scan(tree, session); } catch (Exception ex) { Log.Write("serial: scan error " + ex.Message); } });
            t.IsBackground = true;
            t.Start();
            if (!t.Join(timeoutMs)) { Log.Write("serial: handle scan timed out"); return null; }
            return result;
        }

        const int SystemExtendedHandleInformation = 64;
        const uint FILE_DEVICE_SERIAL_PORT = 0x1b;
        const int ENTRY = 40; // SYSTEM_HANDLE_TABLE_ENTRY_INFO_EX on x64

        static HashSet<int> Scan(ProcessTree tree, int session)
        {
            int myPid = System.Diagnostics.Process.GetCurrentProcess().Id;
            using (var probe = new FileStream(System.Reflection.Assembly.GetExecutingAssembly().Location, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))
            {
                IntPtr probeHandle = probe.SafeFileHandle.DangerousGetHandle();
                int len = 1 << 22, ret;
                IntPtr buf = IntPtr.Zero;
                try
                {
                    while (true)
                    {
                        buf = Marshal.AllocHGlobal(len);
                        int st = Native.NtQuerySystemInformation(SystemExtendedHandleInformation, buf, len, out ret);
                        if (st == 0) break;
                        Marshal.FreeHGlobal(buf); buf = IntPtr.Zero;
                        if (st != unchecked((int)0xC0000004) || len > (1 << 28)) return null;
                        len = Math.Max(len * 2, ret + (1 << 20));
                    }
                    long count = Marshal.ReadInt64(buf, 0);
                    long baseAddr = buf.ToInt64() + 16;

                    // Find the object type index for File objects from our own probe handle.
                    int fileType = -1;
                    for (long i = 0; i < count; i++)
                    {
                        IntPtr e = new IntPtr(baseAddr + i * ENTRY);
                        if ((int)Marshal.ReadInt64(e, 8) == myPid && Marshal.ReadInt64(e, 16) == probeHandle.ToInt64())
                        { fileType = Marshal.ReadInt16(e, 30) & 0xFFFF; break; }
                    }
                    if (fileType < 0) return null;

                    var holders = new HashSet<int>();
                    var procHandles = new Dictionary<int, IntPtr>();
                    IntPtr self = Native.GetCurrentProcess();
                    try
                    {
                        for (long i = 0; i < count; i++)
                        {
                            IntPtr e = new IntPtr(baseAddr + i * ENTRY);
                            if ((Marshal.ReadInt16(e, 30) & 0xFFFF) != fileType) continue;
                            int pid = (int)Marshal.ReadInt64(e, 8);
                            if (pid == myPid || pid <= 4 || holders.Contains(pid)) continue;
                            ProcInfo pi;
                            if (!tree.ByPid.TryGetValue(pid, out pi) || pi.Session != session) continue;
                            IntPtr ph;
                            if (!procHandles.TryGetValue(pid, out ph))
                            {
                                ph = Native.OpenProcess(Native.PROCESS_DUP_HANDLE, false, pid);
                                procHandles[pid] = ph;
                            }
                            if (ph == IntPtr.Zero) continue;
                            IntPtr dup;
                            if (!Native.DuplicateHandle(ph, new IntPtr(Marshal.ReadInt64(e, 16)), self, out dup, 0, false, Native.DUPLICATE_SAME_ACCESS)) continue;
                            try
                            {
                                Native.IO_STATUS_BLOCK iosb;
                                Native.FILE_FS_DEVICE_INFORMATION info;
                                if (Native.NtQueryVolumeInformationFile(dup, out iosb, out info, 8, 4 /*FileFsDeviceInformation*/) == 0
                                    && info.DeviceType == FILE_DEVICE_SERIAL_PORT)
                                    holders.Add(pid);
                            }
                            finally { Native.CloseHandle(dup); }
                        }
                    }
                    finally
                    {
                        foreach (var h in procHandles.Values) if (h != IntPtr.Zero) Native.CloseHandle(h);
                    }
                    return holders;
                }
                finally { if (buf != IntPtr.Zero) Marshal.FreeHGlobal(buf); }
            }
        }
    }

    public class WorkModeResult
    {
        public bool On;
        public string Reason = "";
        public HashSet<int> SerialHolders = new HashSet<int>();
    }

    public class WorkModeGuard
    {
        readonly Config _cfg;
        readonly CpuLoad _cpu;
        public WorkModeGuard(Config cfg, CpuLoad cpu) { _cfg = cfg; _cpu = cpu; }

        public WorkModeResult Evaluate(ProcessTree tree, int session)
        {
            var r = new WorkModeResult();
            var w = _cfg.workMode;

            // Serial holders are always exempt from freezing, even when work mode is forced off.
            if (w.detectSerialPorts)
            {
                var ports = SerialDetector.UsbSerialPorts();
                if (ports.Count > 0)
                {
                    var h = SerialDetector.Holders(tree, session, 5000);
                    if (h != null) r.SerialHolders = h;
                    else if (w.autoDetect) { r.On = true; r.Reason = "com_port=scan-failed (" + string.Join(",", ports) + ")"; }
                }
            }

            if (File.Exists(_cfg.Resolve(w.forceOffFile))) { r.On = false; r.Reason = "forced off (" + w.forceOffFile + ")"; return r; }
            if (r.On) return r;
            if (File.Exists(_cfg.Resolve(w.flagFile))) { r.On = true; r.Reason = "flag=" + w.flagFile; return r; }
            if (!w.autoDetect) return r;

            foreach (var p in tree.ByPid.Values)
            {
                if (p.Session != session) continue;
                foreach (var m in w.triggerProcesses)
                    if (ProcessTree.Matches(p, m)) { r.On = true; r.Reason = "process=" + m + " pid " + p.Pid; return r; }
            }
            if (r.SerialHolders.Count > 0)
            {
                var names = new List<string>();
                foreach (var pid in r.SerialHolders) { ProcInfo pi; names.Add(tree.ByPid.TryGetValue(pid, out pi) ? pi.Name + "/" + pid : pid.ToString()); }
                r.On = true; r.Reason = "com_port held by " + string.Join(",", names); return r;
            }
            if (w.useCpuBusy)
            {
                double avg = _cpu.Average(w.cpuBusySeconds);
                if (avg >= w.cpuBusyPercent) { r.On = true; r.Reason = "cpu_busy=" + avg.ToString("0") + "%"; return r; }
            }
            return r;
        }
    }

    public static class Protection
    {
        // Hard-coded, not configurable.
        static readonly string[] Blacklist = {
            "System", "Idle", "[System Process]", "Registry", "Memory Compression", "Secure System",
            "dwm.exe", "csrss.exe", "wininit.exe", "winlogon.exe", "services.exe", "lsass.exe", "LsaIso.exe", "smss.exe",
            "explorer.exe", "audiodg.exe", "fontdrvhost.exe", "svchost.exe", "sihost.exe", "ctfmon.exe", "taskhostw.exe",
            "ShellExperienceHost.exe", "StartMenuExperienceHost.exe", "SearchHost.exe", "TextInputHost.exe", "LockApp.exe",
            "RuntimeBroker.exe", "dllhost.exe", "conhost.exe", "WUDFHost.exe", "spoolsv.exe", "MsMpEng.exe", "smartscreen.exe",
            "SecurityHealthService.exe", "SecurityHealthSystray.exe", "WmiPrvSE.exe", "SgrmBroker.exe", "dasHost.exe",
            "nvcontainer.exe", "NVDisplay.Container.exe", "nvsphelper64.exe", "NVIDIA Share.exe", "nvidia-smi.exe",
            "RadeonSoftware.exe", "amdow.exe", "atiesrxx.exe", "atieclxx.exe", "AMDRSServ.exe",
            "LidGpuSaver.exe"
        };
        static readonly string[] BlacklistPrefixes = { "igfx", "IntelGraphics", "Radeon", "nvcontainer" };

        public static bool IsBlacklisted(string name)
        {
            foreach (var b in Blacklist) if (ProcessTree.NameEq(b, name)) return true;
            foreach (var b in BlacklistPrefixes) if (name.StartsWith(b, StringComparison.OrdinalIgnoreCase)) return true;
            return false;
        }

        /// PIDs that must never be frozen: protectedRoots and their whole subtree, serial holders.
        public static HashSet<int> ProtectedPids(ProcessTree tree, Config cfg, WorkModeResult wm, int session)
        {
            var set = new HashSet<int>(wm.SerialHolders);
            foreach (var p in tree.ByPid.Values)
            {
                if (p.Session != session || set.Contains(p.Pid)) continue;
                foreach (var m in cfg.protectedRoots)
                {
                    if (!ProcessTree.Matches(p, m)) continue;
                    set.Add(p.Pid);
                    foreach (var d in tree.Descendants(p)) set.Add(d.Pid);
                    break;
                }
            }
            return set;
        }

        /// Why a process may not be frozen, or null if it may.
        public static string Exemption(ProcInfo p, Config cfg, HashSet<int> protectedPids, int session, int myPid)
        {
            if (p.Pid == myPid) return "self";
            if (p.Pid <= 4) return "system";
            if (p.Session != session) return "other session";
            if (IsBlacklisted(p.Name)) return "system blacklist";
            foreach (var w in cfg.freeze.whitelist) if (ProcessTree.NameEq(w, p.Name)) return "whitelist";
            if (protectedPids.Contains(p.Pid)) return "protected tree";
            return null;
        }
    }
}
