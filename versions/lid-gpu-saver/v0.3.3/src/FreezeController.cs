// Lid GPU Saver - three freeze levels (eco / throttle / suspend), undo, and the state file for crash recovery.
using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using System.Web.Script.Serialization;

namespace LidGpuSaver
{
    public class FrozenItem
    {
        public int pid { get; set; }
        public long startTime { get; set; }
        public string name { get; set; }
        public string level { get; set; }       // eco | throttle | suspend (as actually applied)
        public string reason { get; set; }
        public int origPriority { get; set; }
        public bool hadThrottleState { get; set; }
        public int origThrottleControl { get; set; }
        public int origThrottleState { get; set; }
        public string jobName { get; set; }
        public string Key() { return pid + ":" + startTime; }
    }

    public class SaverState
    {
        public bool clocksLocked { get; set; }
        public bool fallbackLocked { get; set; }
        public bool planSwitched { get; set; }
        public string originalPlan { get; set; }
        public List<FrozenItem> frozen { get; set; }
        public SaverState() { frozen = new List<FrozenItem>(); originalPlan = ""; }
        public bool IsEmpty() { return !clocksLocked && !fallbackLocked && !planSwitched && frozen.Count == 0; }
    }

    public class StateStore
    {
        readonly string _path;
        public StateStore(string path) { _path = path; }

        public SaverState Load()
        {
            try
            {
                if (!File.Exists(_path)) return null;
                return new JavaScriptSerializer().Deserialize<SaverState>(File.ReadAllText(_path, Encoding.UTF8));
            }
            catch (Exception ex) { Log.Write("state: cannot read " + _path + ": " + ex.Message); return null; }
        }

        public void Save(SaverState s)
        {
            try
            {
                if (s.IsEmpty()) { if (File.Exists(_path)) File.Delete(_path); return; }
                Directory.CreateDirectory(Path.GetDirectoryName(_path));
                string tmp = _path + ".tmp";
                File.WriteAllText(tmp, new JavaScriptSerializer().Serialize(s), Encoding.UTF8);
                if (File.Exists(_path)) File.Delete(_path);
                File.Move(tmp, _path);
            }
            catch (Exception ex) { Log.Write("state: cannot write " + _path + ": " + ex.Message); }
        }
    }

    public static class FreezeController
    {
        public static readonly string[] Levels = { "eco", "throttle", "suspend" };

        public static bool IsLevel(string s)
        {
            return s == "eco" || s == "throttle" || s == "suspend";
        }

        /// Applies `level` to the process. Returns the item (with the level actually applied) or null.
        public static FrozenItem Apply(ProcInfo p, string level, int throttlePercent, string reason)
        {
            var it = new FrozenItem { pid = p.Pid, startTime = p.StartTime, name = p.Name, level = level, reason = reason, jobName = "" };
            if (p.StartTime == 0) { Log.Write("freeze: skip " + Desc(p) + " (no access to process)"); return null; }
            string err = null;
            if (level == "suspend")
            {
                if (Suspend(p.Pid, out err)) return it;
            }
            else if (level == "throttle")
            {
                if (Throttle(it, throttlePercent, out err)) return it;
                Log.Write("freeze: throttle failed for " + Desc(p) + " (" + err + "), falling back to eco");
                it.level = "eco";
                if (Eco(it, out err)) return it;
            }
            else
            {
                if (Eco(it, out err)) return it;
            }
            Log.Write("freeze: " + level + " failed for " + Desc(p) + ": " + err);
            return null;
        }

        /// Undo. Refuses if the PID now belongs to a different process (start time differs).
        public static bool Undo(FrozenItem it)
        {
            long now = Native.StartTimeOf(it.pid);
            if (now == 0 || now != it.startTime)
            {
                Log.Write("unfreeze: " + it.name + " pid " + it.pid + " is gone or the PID was reused, skipped");
                return true;
            }
            string err = null;
            bool ok;
            if (it.level == "suspend") ok = Resume(it.pid, out err);
            else if (it.level == "throttle") ok = Unthrottle(it, out err);
            else ok = Uneco(it, out err);
            if (!ok) Log.Write("unfreeze: " + it.level + " undo failed for " + it.name + " pid " + it.pid + ": " + err);
            return ok;
        }

        static string Desc(ProcInfo p) { return p.Name + " pid " + p.Pid; }
        static string LastErr() { return "error " + System.Runtime.InteropServices.Marshal.GetLastWin32Error(); }

        static bool Suspend(int pid, out string err)
        {
            err = null;
            IntPtr h = Native.OpenProcess(Native.PROCESS_SUSPEND_RESUME, false, pid);
            if (h == IntPtr.Zero) { err = "OpenProcess " + LastErr(); return false; }
            try
            {
                int st = Native.NtSuspendProcess(h);
                if (st != 0) { err = "NtSuspendProcess 0x" + st.ToString("X8"); return false; }
                return true;
            }
            finally { Native.CloseHandle(h); }
        }

        static bool Resume(int pid, out string err)
        {
            err = null;
            IntPtr h = Native.OpenProcess(Native.PROCESS_SUSPEND_RESUME, false, pid);
            if (h == IntPtr.Zero) { err = "OpenProcess " + LastErr(); return false; }
            try
            {
                int st = Native.NtResumeProcess(h);
                if (st != 0) { err = "NtResumeProcess 0x" + st.ToString("X8"); return false; }
                return true;
            }
            finally { Native.CloseHandle(h); }
        }

        static bool Eco(FrozenItem it, out string err)
        {
            err = null;
            IntPtr h = Native.OpenProcess(Native.PROCESS_SET_INFORMATION | Native.PROCESS_QUERY_LIMITED_INFORMATION, false, it.pid);
            if (h == IntPtr.Zero) { err = "OpenProcess " + LastErr(); return false; }
            try
            {
                it.origPriority = (int)Native.GetPriorityClass(h);
                var cur = new Native.PROCESS_POWER_THROTTLING_STATE { Version = 1 };
                if (Native.GetProcessInformation(h, Native.ProcessPowerThrottling, ref cur, 12))
                {
                    it.hadThrottleState = true;
                    it.origThrottleControl = (int)cur.ControlMask;
                    it.origThrottleState = (int)cur.StateMask;
                }
                var s = new Native.PROCESS_POWER_THROTTLING_STATE
                {
                    Version = 1,
                    ControlMask = Native.PROCESS_POWER_THROTTLING_EXECUTION_SPEED,
                    StateMask = Native.PROCESS_POWER_THROTTLING_EXECUTION_SPEED
                };
                bool a = Native.SetProcessInformation(h, Native.ProcessPowerThrottling, ref s, 12);
                if (!a) err = "SetProcessInformation " + LastErr();
                bool b = Native.SetPriorityClass(h, 0x40 /*IDLE_PRIORITY_CLASS*/);
                if (!b) err = (err == null ? "" : err + "; ") + "SetPriorityClass " + LastErr();
                return a || b;
            }
            finally { Native.CloseHandle(h); }
        }

        static bool Uneco(FrozenItem it, out string err)
        {
            err = null;
            IntPtr h = Native.OpenProcess(Native.PROCESS_SET_INFORMATION | Native.PROCESS_QUERY_LIMITED_INFORMATION, false, it.pid);
            if (h == IntPtr.Zero) { err = "OpenProcess " + LastErr(); return false; }
            try
            {
                var s = new Native.PROCESS_POWER_THROTTLING_STATE { Version = 1 };
                if (it.hadThrottleState) { s.ControlMask = (uint)it.origThrottleControl; s.StateMask = (uint)it.origThrottleState; }
                bool a = Native.SetProcessInformation(h, Native.ProcessPowerThrottling, ref s, 12);
                bool b = it.origPriority == 0 || Native.SetPriorityClass(h, (uint)it.origPriority);
                if (!a || !b) err = "restore throttling=" + a + " priority=" + b + " " + LastErr();
                return a && b;
            }
            finally { Native.CloseHandle(h); }
        }

        static bool Throttle(FrozenItem it, int percent, out string err)
        {
            err = null;
            string name = "Local\\LidGpuSaver_job_" + it.pid + "_" + it.startTime;
            IntPtr job = Native.CreateJobObjectW(IntPtr.Zero, name);
            if (job == IntPtr.Zero) { err = "CreateJobObject " + LastErr(); return false; }
            IntPtr h = Native.OpenProcess(Native.PROCESS_SET_QUOTA | Native.PROCESS_TERMINATE | Native.PROCESS_DUP_HANDLE | Native.PROCESS_QUERY_LIMITED_INFORMATION, false, it.pid);
            if (h == IntPtr.Zero) { err = "OpenProcess " + LastErr(); Native.CloseHandle(job); return false; }
            try
            {
                var info = new Native.JOBOBJECT_CPU_RATE_CONTROL_INFORMATION
                {
                    ControlFlags = Native.JOB_OBJECT_CPU_RATE_CONTROL_ENABLE | Native.JOB_OBJECT_CPU_RATE_CONTROL_HARD_CAP,
                    // Job CpuRate is a share of ALL logical CPUs (1/100 %); config means % of ONE core.
                    CpuRate = (uint)Math.Max(1, percent * 100 / Environment.ProcessorCount)
                };
                if (!Native.SetInformationJobObject(job, Native.JobObjectCpuRateControlInformation, ref info, 8))
                { err = "SetInformationJobObject " + LastErr(); return false; }
                if (!Native.AssignProcessToJobObject(job, h))
                { err = "AssignProcessToJobObject " + LastErr(); return false; }
                // Keep the job's name alive even if this program dies: park one job handle inside the
                // target process itself (named objects vanish when their last handle closes, and the
                // process's own membership is only a reference). Recovery can then reopen it by name.
                IntPtr parked;
                Native.DuplicateHandle(Native.GetCurrentProcess(), job, h, out parked, 0, false, Native.DUPLICATE_SAME_ACCESS);
                it.jobName = name;
                return true;
            }
            finally { Native.CloseHandle(h); Native.CloseHandle(job); }
        }

        static bool Unthrottle(FrozenItem it, out string err)
        {
            err = null;
            IntPtr job = Native.OpenJobObjectW(Native.JOB_OBJECT_ALL_ACCESS, false, it.jobName);
            if (job == IntPtr.Zero) { err = "OpenJobObject " + it.jobName + " " + LastErr(); return false; }
            try
            {
                var info = new Native.JOBOBJECT_CPU_RATE_CONTROL_INFORMATION { ControlFlags = 0, CpuRate = 0 };
                if (!Native.SetInformationJobObject(job, Native.JobObjectCpuRateControlInformation, ref info, 8))
                { err = "SetInformationJobObject " + LastErr(); return false; }
                return true;
            }
            finally { Native.CloseHandle(job); }
        }
    }
}
