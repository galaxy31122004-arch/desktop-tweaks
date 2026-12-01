// Lid GPU Saver - shared CPU cap while saving: every busy process (except Claude's tree) goes into ONE
// job object whose hard cap is a share of the whole machine. Lifting the cap = clearing the job's limit
// (a process cannot leave a job). A job handle is parked in each member so the job's name survives a
// crash of this program; the next start reopens it by name and lifts the limit.
using System;
using System.Collections.Generic;

namespace LidGpuSaver
{
    public class CpuCap
    {
        public const string JobName = "Local\\LidGpuSaver_cpucap";
        readonly Config _cfg;
        readonly int _session, _myPid;
        Dictionary<string, long> _lastCpu = new Dictionary<string, long>();
        DateTime _lastAt = DateTime.MinValue;
        readonly HashSet<string> _capped = new HashSet<string>();
        IntPtr _job = IntPtr.Zero;
        // Processes that already sit in a job (Chromium renderers, sandboxed apps) cannot join the shared
        // job once it has other members, and joining it while empty would nest the shared job under theirs.
        // Each gets its own empty job named JobName + "-" + pid, which Windows nests under the existing one.
        readonly Dictionary<string, IntPtr> _ownJobs = new Dictionary<string, IntPtr>();
        readonly HashSet<string> _failLogged = new HashSet<string>();

        public CpuCap(Config cfg, int session, int myPid) { _cfg = cfg; _session = session; _myPid = myPid; }

        public int Count { get { return _capped.Count; } }

        /// Measures CPU since the previous call; puts processes over the threshold into the capped job.
        public void Scan(ProcessTree tree, HashSet<int> serialHolders, Func<bool> cancel)
        {
            var c = _cfg.cpuLimit;
            var exempt = ExemptPids(tree, serialHolders);
            DateTime now = DateTime.UtcNow;
            double secs = _lastAt == DateTime.MinValue ? 0 : (now - _lastAt).TotalSeconds;
            var cur = new Dictionary<string, long>();
            var added = new List<string>();
            foreach (var p in tree.ByPid.Values)
            {
                if (cancel()) break;                // lid opening: the caller lifts every cap next
                if (p.Session != _session || p.Pid <= 4 || p.Pid == _myPid || p.StartTime == 0) continue;
                long t = CpuTime(p.Pid);
                if (t < 0) continue;
                string key = p.Pid + ":" + p.StartTime;
                cur[key] = t;
                long prev;
                if (secs <= 0 || _capped.Contains(key) || !_lastCpu.TryGetValue(key, out prev)) continue;
                double pct = (t - prev) / 1e7 / secs * 100.0;   // % of one core
                if (pct < c.thresholdPercentOfCore) continue;
                if (exempt.Contains(p.Pid) || Protection.IsBlacklisted(p.Name) || IsExemptName(p.Name)) continue;
                string how = Assign(p, key);
                if (how != null) { _capped.Add(key); added.Add(p.Name + "/" + p.Pid + "=" + pct.ToString("0") + "%" + how); }
            }
            _lastCpu = cur;
            _lastAt = now;
            if (added.Count > 0)
                Log.Write("cpu cap " + c.capPercentOfMachine + "% of machine: added " + string.Join("  ", added) + " (total " + _capped.Count + ")");
        }

        /// Lift the cap (lid opened / work mode / exit). Members stay in the now unlimited job.
        public void Release()
        {
            _lastCpu.Clear(); _lastAt = DateTime.MinValue;
            _failLogged.Clear();
            foreach (var j in _ownJobs.Values) { SetCap(j, 0); Native.CloseHandle(j); }
            int own = _ownJobs.Count;
            _ownJobs.Clear();
            if (_job != IntPtr.Zero)
            {
                SetCap(_job, 0);
                Native.CloseHandle(_job); _job = IntPtr.Zero;
            }
            if (_capped.Count > 0) Log.Write("cpu cap lifted (" + _capped.Count + " process(es), " + own + " in own jobs)");
            _capped.Clear();
        }

        /// Start-up: a cap left by a crashed or killed run is lifted.
        public static void Recover()
        {
            IntPtr job = Native.OpenJobObjectW(Native.JOB_OBJECT_ALL_ACCESS, false, JobName);
            if (job != IntPtr.Zero)
            {
                if (SetCap(job, 0)) Log.Write("RECOVERY: lifted the CPU cap left by a previous run");
                Native.CloseHandle(job);
            }
            int own = 0;
            foreach (var pr in System.Diagnostics.Process.GetProcesses())
            {
                int pid = pr.Id; pr.Dispose();
                IntPtr j = Native.OpenJobObjectW(Native.JOB_OBJECT_ALL_ACCESS, false, JobName + "-" + pid);
                if (j == IntPtr.Zero) continue;
                if (SetCap(j, 0)) own++;
                Native.CloseHandle(j);
            }
            if (own > 0) Log.Write("RECOVERY: lifted " + own + " per-process CPU cap(s) left by a previous run");
        }

        bool IsExemptName(string name)
        {
            foreach (var n in _cfg.cpuLimit.exemptNames) if (ProcessTree.NameEq(n, name)) return true;
            return false;
        }

        /// Claude's tree (and the chain that started it, e.g. VS Code's terminal host) and serial holders.
        HashSet<int> ExemptPids(ProcessTree tree, HashSet<int> serialHolders)
        {
            var set = new HashSet<int>(serialHolders);
            foreach (var p in tree.ByPid.Values)
            {
                if (p.Session != _session) continue;
                foreach (var m in _cfg.cpuLimit.exemptRoots)
                {
                    if (!ProcessTree.Matches(p, m)) continue;
                    set.Add(p.Pid);
                    foreach (var d in tree.Descendants(p)) set.Add(d.Pid);
                    foreach (var a in tree.Ancestors(p)) set.Add(a.Pid);
                    break;
                }
            }
            return set;
        }

        static long CpuTime(int pid)
        {
            IntPtr h = Native.OpenProcess(Native.PROCESS_QUERY_LIMITED_INFORMATION, false, pid);
            if (h == IntPtr.Zero) return -1;
            try
            {
                long c, e, k, u;
                return Native.GetProcessTimes(h, out c, out e, out k, out u) ? k + u : -1;
            }
            finally { Native.CloseHandle(h); }
        }

        static bool SetCap(IntPtr job, int percentOfMachine)
        {
            var info = new Native.JOBOBJECT_CPU_RATE_CONTROL_INFORMATION();
            if (percentOfMachine > 0)
            {
                info.ControlFlags = Native.JOB_OBJECT_CPU_RATE_CONTROL_ENABLE | Native.JOB_OBJECT_CPU_RATE_CONTROL_HARD_CAP;
                info.CpuRate = (uint)(percentOfMachine * 100);   // 1/100 % of all logical CPUs
            }
            bool ok = Native.SetInformationJobObject(job, Native.JobObjectCpuRateControlInformation, ref info, 8);
            if (!ok) Log.Write("cpu cap: SetInformationJobObject error " + System.Runtime.InteropServices.Marshal.GetLastWin32Error());
            return ok;
        }

        int CapPct() { return Math.Max(1, Math.Min(100, _cfg.cpuLimit.capPercentOfMachine)); }

        /// Returns null when the process could not be capped, "" for the shared job, " (own job)" otherwise.
        string Assign(ProcInfo p, string key)
        {
            IntPtr h = Native.OpenProcess(Native.PROCESS_SET_QUOTA | Native.PROCESS_TERMINATE | Native.PROCESS_DUP_HANDLE | Native.PROCESS_QUERY_LIMITED_INFORMATION, false, p.Pid);
            if (h == IntPtr.Zero) { LogFail(p, key, "OpenProcess error " + System.Runtime.InteropServices.Marshal.GetLastWin32Error()); return null; }
            try
            {
                bool inJob;
                if (Native.IsProcessInJob(h, IntPtr.Zero, out inJob) && inJob)
                {
                    IntPtr own = Native.CreateJobObjectW(IntPtr.Zero, JobName + "-" + p.Pid);
                    if (own == IntPtr.Zero) { LogFail(p, key, "CreateJobObject (own) failed"); return null; }
                    if (!SetCap(own, CapPct()) || !Native.AssignProcessToJobObject(own, h))
                    {
                        int err = System.Runtime.InteropServices.Marshal.GetLastWin32Error();
                        SetCap(own, 0); Native.CloseHandle(own);
                        LogFail(p, key, "already in a job, own job error " + err);
                        return null;
                    }
                    Park(own, h);
                    _ownJobs[key] = own;
                    return " (own job)";
                }
                if (_job == IntPtr.Zero)
                {
                    _job = Native.CreateJobObjectW(IntPtr.Zero, JobName);   // opens it if the name still exists
                    if (_job == IntPtr.Zero) { Log.Write("cpu cap: CreateJobObject failed"); return null; }
                    if (!SetCap(_job, CapPct())) { Native.CloseHandle(_job); _job = IntPtr.Zero; return null; }
                }
                if (!Native.AssignProcessToJobObject(_job, h))
                {
                    LogFail(p, key, "AssignProcessToJobObject error " + System.Runtime.InteropServices.Marshal.GetLastWin32Error());
                    return null;
                }
                Park(_job, h);
                return "";
            }
            finally { Native.CloseHandle(h); }
        }

        /// A copy of the job handle inside the member keeps the job's name alive if this program dies.
        static void Park(IntPtr job, IntPtr proc)
        {
            IntPtr parked;
            Native.DuplicateHandle(Native.GetCurrentProcess(), job, proc, out parked, 0, false, Native.DUPLICATE_SAME_ACCESS);
        }

        void LogFail(ProcInfo p, string key, string why)
        {
            if (_failLogged.Add(key)) Log.Write("cpu cap: could not cap " + p.Name + "/" + p.Pid + ": " + why);
        }
    }
}
