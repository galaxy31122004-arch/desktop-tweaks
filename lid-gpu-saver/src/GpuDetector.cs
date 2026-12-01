// Lid GPU Saver - per-process GPU usage from the "GPU Engine" performance counters (same source as Task Manager).
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;
using System.Threading;

namespace LidGpuSaver
{
    public static class GpuDetector
    {
        static readonly Regex Inst = new Regex(@"pid_(\d+)_.*_eng_(\d+)_engtype_([A-Za-z0-9]+)", RegexOptions.IgnoreCase);
        const uint PDH_FMT_DOUBLE = 0x200, PDH_FMT_NOCAP100 = 0x8000;
        const int PDH_MORE_DATA = unchecked((int)0x800007D2);

        /// Average utilisation per PID over `samples` intervals, summed over the configured engine types.
        /// A new PDH query is opened every scan so instances of new processes are always picked up.
        public static Dictionary<int, double> Measure(DetectorCfg cfg, Func<bool> cancel)
        {
            var sum = new Dictionary<int, double>();
            IntPtr q;
            if (Native.PdhOpenQueryW(null, IntPtr.Zero, out q) != 0) { Log.Write("GPU: PdhOpenQuery failed"); return sum; }
            try
            {
                IntPtr c;
                int st = Native.PdhAddEnglishCounterW(q, @"\GPU Engine(*)\Utilization Percentage", IntPtr.Zero, out c);
                if (st != 0) { Log.Write("GPU: counter 'GPU Engine' unavailable (0x" + st.ToString("X") + ")"); return sum; }
                Native.PdhCollectQueryData(q); // first sample of a rate counter is always 0
                int samples = cfg.samplesPerScan;
                for (int i = 0; i < samples; i++)
                {
                    for (int left = cfg.sampleIntervalMs; left > 0 && !cancel(); left -= 50) Thread.Sleep(Math.Min(50, left));
                    if (cancel()) return sum;       // caller drops the partial result
                    Native.PdhCollectQueryData(q);
                    foreach (var kv in ReadOnce(c, cfg.engines))
                    {
                        double v;
                        sum.TryGetValue(kv.Key, out v);
                        sum[kv.Key] = v + kv.Value / samples;
                    }
                }
            }
            finally { Native.PdhCloseQuery(q); }
            return sum;
        }

        static Dictionary<int, double> ReadOnce(IntPtr counter, List<string> engines)
        {
            var res = new Dictionary<int, double>();
            int size = 0, count;
            int st = Native.PdhGetFormattedCounterArrayW(counter, PDH_FMT_DOUBLE | PDH_FMT_NOCAP100, ref size, out count, IntPtr.Zero);
            if (st != PDH_MORE_DATA || size <= 0) return res;
            IntPtr buf = Marshal.AllocHGlobal(size);
            try
            {
                st = Native.PdhGetFormattedCounterArrayW(counter, PDH_FMT_DOUBLE | PDH_FMT_NOCAP100, ref size, out count, buf);
                if (st != 0) return res;
                int itemSize = IntPtr.Size + 16; // szName + PDH_FMT_COUNTERVALUE {CStatus, pad, double}
                for (int i = 0; i < count; i++)
                {
                    IntPtr item = new IntPtr(buf.ToInt64() + (long)i * itemSize);
                    string name = Marshal.PtrToStringUni(Marshal.ReadIntPtr(item));
                    int cstatus = Marshal.ReadInt32(item, IntPtr.Size);
                    if (cstatus != 0 && cstatus != 1) continue; // PDH_CSTATUS_VALID_DATA / NEW_DATA
                    double val = BitConverter.Int64BitsToDouble(Marshal.ReadInt64(item, IntPtr.Size + 8));
                    if (val <= 0 || name == null) continue;
                    var m = Inst.Match(name);
                    if (!m.Success) continue;
                    if (!EngineWanted(m.Groups[3].Value, engines)) continue;
                    int pid = int.Parse(m.Groups[1].Value);
                    double v;
                    res.TryGetValue(pid, out v);
                    res[pid] = v + val;
                }
            }
            finally { Marshal.FreeHGlobal(buf); }
            return res;
        }

        static bool EngineWanted(string engType, List<string> engines)
        {
            if (engines == null || engines.Count == 0) return true;
            foreach (var e in engines)
                if (string.Equals(engType, e, StringComparison.OrdinalIgnoreCase)) return true;
            return false;
        }
    }
}
