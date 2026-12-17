// Lid GPU Saver - read-only power readings for the log: battery drain, dGPU D-state, total CPU.
// Uses cached OS data only. Never nvidia-smi: asking the driver would wake a sleeping dGPU.
using System;
using System.Globalization;
using System.Runtime.InteropServices;

namespace LidGpuSaver
{
    public class PowerProbe
    {
        [StructLayout(LayoutKind.Sequential)]
        struct DEVPROPKEY { public Guid fmtid; public uint pid; }
        [DllImport("powrprof.dll")]
        static extern uint CallNtPowerInformation(int level, IntPtr inBuf, int inLen, byte[] outBuf, int outLen);
        [DllImport("cfgmgr32.dll", CharSet = CharSet.Unicode)]
        static extern int CM_Locate_DevNodeW(out uint node, string id, uint flags);
        [DllImport("cfgmgr32.dll", CharSet = CharSet.Unicode)]
        static extern int CM_Get_DevNode_PropertyW(uint node, ref DEVPROPKEY key, out uint type, byte[] buf, ref uint len, uint flags);
        [DllImport("kernel32.dll")]
        static extern bool GetSystemTimes(out long idle, out long kernel, out long user);

        static readonly Guid PowerDataKey = new Guid("a45c254e-df1c-4efd-8020-67d146a850e0");   // DEVPKEY_Device_PowerData = pid 32
        readonly string _gpuId;
        long _idle, _total;

        public PowerProbe(string gpuInstanceId) { _gpuId = gpuInstanceId; }

        /// Forget the CPU baseline: the next reading starts a new interval.
        public void Reset() { _total = 0; }

        public string Read()
        {
            return "battery " + Battery() + ", dGPU " + DeviceState(_gpuId) + ", CPU " + Cpu();
        }

        static string Battery()
        {
            var b = new byte[32];                               // SYSTEM_BATTERY_STATE
            if (CallNtPowerInformation(5, IntPtr.Zero, 0, b, b.Length) != 0 || b[1] == 0) return "?";
            int rate = BitConverter.ToInt32(b, 16);             // mW, negative = discharging
            string w = rate == int.MinValue ? "? W" : (rate / 1000.0).ToString("+0.0;-0.0;0.0", CultureInfo.InvariantCulture) + " W";
            return w + " " + BitConverter.ToUInt32(b, 12) + "/" + BitConverter.ToUInt32(b, 8) + " mWh";
        }

        static string DeviceState(string id)
        {
            uint node, type;
            if (string.IsNullOrEmpty(id) || CM_Locate_DevNodeW(out node, id, 0) != 0) return "absent";
            var key = new DEVPROPKEY { fmtid = PowerDataKey, pid = 32 };
            var buf = new byte[256];                            // CM_POWER_DATA: size, most recent power state (1 = D0)
            uint len = (uint)buf.Length;
            if (CM_Get_DevNode_PropertyW(node, ref key, out type, buf, ref len, 0) != 0 || len < 8) return "?";
            int s = BitConverter.ToInt32(buf, 4);
            return s >= 1 && s <= 4 ? "D" + (s - 1) : "?";
        }

        string Cpu()
        {
            long i, k, u;
            if (!GetSystemTimes(out i, out k, out u)) return "?";
            long total = k + u;                                 // kernel time includes idle
            string r = _total == 0 || total <= _total ? "-"
                : (100.0 * (1 - (double)(i - _idle) / (total - _total))).ToString("0.0", CultureInfo.InvariantCulture) + "%";
            _idle = i; _total = total;
            return r;
        }
    }
}
