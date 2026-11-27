// Lid GPU Saver - process snapshot with parent links, start times, session and lazy command lines.
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;

namespace LidGpuSaver
{
    public class ProcInfo
    {
        public int Pid;
        public int ParentPid;
        public string Name;
        public long StartTime;   // FILETIME, 0 = unknown (no access)
        public int Session = -1;
        string _cmd;
        bool _cmdRead;

        public string CommandLine
        {
            get
            {
                if (!_cmdRead) { _cmd = ProcessTree.ReadCommandLine(Pid); _cmdRead = true; }
                return _cmd ?? "";
            }
        }
    }

    public class ProcessTree
    {
        public readonly Dictionary<int, ProcInfo> ByPid = new Dictionary<int, ProcInfo>();
        public readonly Dictionary<int, List<ProcInfo>> Children = new Dictionary<int, List<ProcInfo>>();

        public static ProcessTree Snapshot()
        {
            var t = new ProcessTree();
            IntPtr snap = Native.CreateToolhelp32Snapshot(2 /*TH32CS_SNAPPROCESS*/, 0);
            if (snap == IntPtr.Zero || snap == new IntPtr(-1)) return t;
            try
            {
                var e = new Native.PROCESSENTRY32W();
                e.dwSize = (uint)Marshal.SizeOf(typeof(Native.PROCESSENTRY32W));
                if (Native.Process32FirstW(snap, ref e))
                {
                    do
                    {
                        var p = new ProcInfo { Pid = e.th32ProcessID, ParentPid = e.th32ParentProcessID, Name = e.szExeFile };
                        p.StartTime = Native.StartTimeOf(p.Pid);
                        int s;
                        if (Native.ProcessIdToSessionId(p.Pid, out s)) p.Session = s;
                        t.ByPid[p.Pid] = p;
                    } while (Native.Process32NextW(snap, ref e));
                }
            }
            finally { Native.CloseHandle(snap); }

            foreach (var p in t.ByPid.Values)
            {
                ProcInfo parent;
                if (t.TryParent(p, out parent))
                {
                    List<ProcInfo> list;
                    if (!t.Children.TryGetValue(parent.Pid, out list)) { list = new List<ProcInfo>(); t.Children[parent.Pid] = list; }
                    list.Add(p);
                }
            }
            return t;
        }

        /// Parent only counts if it started before the child (else the parent PID was reused).
        public bool TryParent(ProcInfo p, out ProcInfo parent)
        {
            parent = null;
            if (p.ParentPid == 0 || p.ParentPid == p.Pid) return false;
            ProcInfo cand;
            if (!ByPid.TryGetValue(p.ParentPid, out cand)) return false;
            if (cand.StartTime != 0 && p.StartTime != 0 && cand.StartTime > p.StartTime) return false;
            parent = cand;
            return true;
        }

        public IEnumerable<ProcInfo> Ancestors(ProcInfo p)
        {
            var seen = new HashSet<int>();
            ProcInfo cur = p, par;
            while (TryParent(cur, out par) && seen.Add(par.Pid))
            {
                yield return par;
                cur = par;
            }
        }

        public List<ProcInfo> Descendants(ProcInfo root)
        {
            var result = new List<ProcInfo>();
            var stack = new Stack<ProcInfo>();
            var seen = new HashSet<int> { root.Pid };
            stack.Push(root);
            while (stack.Count > 0)
            {
                var cur = stack.Pop();
                List<ProcInfo> kids;
                if (!Children.TryGetValue(cur.Pid, out kids)) continue;
                foreach (var k in kids)
                    if (seen.Add(k.Pid)) { result.Add(k); stack.Push(k); }
            }
            return result;
        }

        public static bool Matches(ProcInfo p, ProcMatch m)
        {
            if (m == null || string.IsNullOrEmpty(m.name)) return false;
            if (!NameEq(p.Name, m.name)) return false;
            if (string.IsNullOrEmpty(m.cmdlineContains)) return true;
            return p.CommandLine.IndexOf(m.cmdlineContains, StringComparison.OrdinalIgnoreCase) >= 0;
        }

        public static bool NameEq(string a, string b)
        {
            return string.Equals(a, b, StringComparison.OrdinalIgnoreCase);
        }

        /// PROCESS_QUERY_LIMITED_INFORMATION + ProcessCommandLineInformation (Win 8.1+).
        public static string ReadCommandLine(int pid)
        {
            IntPtr h = Native.OpenProcess(Native.PROCESS_QUERY_LIMITED_INFORMATION, false, pid);
            if (h == IntPtr.Zero) return null;
            IntPtr buf = IntPtr.Zero;
            try
            {
                int len = 4096, ret;
                for (int attempt = 0; attempt < 3; attempt++)
                {
                    buf = Marshal.AllocHGlobal(len);
                    int st = Native.NtQueryInformationProcess(h, 60, buf, len, out ret);
                    if (st == 0)
                    {
                        int byteLen = Marshal.ReadInt16(buf, 0) & 0xFFFF;
                        IntPtr str = Marshal.ReadIntPtr(buf, IntPtr.Size);
                        if (byteLen == 0 || str == IntPtr.Zero) return "";
                        return Marshal.PtrToStringUni(str, byteLen / 2);
                    }
                    Marshal.FreeHGlobal(buf); buf = IntPtr.Zero;
                    if (st != unchecked((int)0xC0000004) || ret <= len) return null;
                    len = ret + 64;
                }
                return null;
            }
            catch { return null; }
            finally
            {
                if (buf != IntPtr.Zero) Marshal.FreeHGlobal(buf);
                Native.CloseHandle(h);
            }
        }
    }
}
