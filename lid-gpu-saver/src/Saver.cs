// Lid GPU Saver - orchestrator. All state lives on one worker thread; events are posted to its queue.
using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Linq;
using System.Threading;

namespace LidGpuSaver
{
    public partial class Saver
    {
        readonly Config _cfg;
        readonly StateStore _store;
        readonly WorkModeGuard _guard;
        readonly CpuLoad _cpu = new CpuLoad();
        readonly BlockingCollection<Action> _queue = new BlockingCollection<Action>();
        readonly Thread _worker;
        readonly int _session, _myPid;
        readonly CpuCap _cpuCap;

        // worker-thread state
        SaverState _state = new SaverState();
        readonly Dictionary<string, FrozenItem> _frozen = new Dictionary<string, FrozenItem>();
        readonly Dictionary<string, int> _overCount = new Dictionary<string, int>();
        readonly HashSet<string> _loggedExempt = new HashSet<string>();
        bool _lidClosed, _saving, _skippedExternal;
        int _gen, _scansDone;
        string _lastWorkReason;

        // event plumbing
        Timer _lidTimer, _acTimer, _scanTimer, _cpuTimer;
        int _pendingLid = -1;
        volatile bool _stopped;
        volatile bool _lidOpening;          // newest lid event = open: long work stops, OnOpened goes first
        readonly PowerProbe _probe;
        DateTime _probeAt = DateTime.MinValue;
        const int ProbeSeconds = 60;

        public string Status = "idle";

        public Saver(Config cfg)
        {
            _cfg = cfg;
            _store = new StateStore(cfg.Resolve(cfg.freeze.statePath));
            _guard = new WorkModeGuard(cfg, _cpu);
            _myPid = System.Diagnostics.Process.GetCurrentProcess().Id;
            Native.ProcessIdToSessionId(_myPid, out _session);
            _cpuCap = new CpuCap(cfg, _session, _myPid);
            _probe = new PowerProbe(cfg.gpu.dGpuInstanceId);
            _worker = new Thread(Loop) { IsBackground = true, Name = "saver" };
        }

        public void Start()
        {
            _worker.Start();
            Post(Recover);
            _cpuTimer = new Timer(_ => { if (_cfg.workMode.useCpuBusy) Post(_cpu.Sample); }, null, 0, 2000);
        }

        public void Post(Action a) { if (!_stopped) { try { _queue.Add(a); } catch (InvalidOperationException) { } } }

        void Loop()
        {
            foreach (var a in _queue.GetConsumingEnumerable())
            {
                try { if (_lidOpening && _lidClosed) ApplyLid(1); a(); }
                catch (Exception ex) { Log.Write("ERROR in worker: " + ex); }
            }
        }

        /// Restore everything synchronously (exit / session end). Safe to call more than once.
        public void Shutdown(string why)
        {
            if (_stopped) return;
            var done = new ManualResetEventSlim();
            Post(() => { Log.Write("shutdown (" + why + "): restoring"); Deactivate("shutdown"); RestoreDevicesOnExit(); done.Set(); });
            if (!done.Wait(20000)) Log.Write("shutdown: restore did not finish in 20 s");
            _stopped = true;
            _queue.CompleteAdding();
        }

        // ------------------------------------------------------------ events

        bool _lidBaselineSet;

        public void OnLidEvent(int value)
        {
            // Windows sends the current state right after registration: take it as the baseline only.
            if (!_lidBaselineSet)
            {
                _lidBaselineSet = true;
                Post(() =>
                {
                    bool closed = value == 0;
                    // Started (or restarted) with the lid already closed: in forced "save" mode act now,
                    // otherwise wait for the next lid change as before.
                    if (closed && CurrentMode() == "save")
                    {
                        Log.Write("lid baseline: closed, mode save -> saving now");
                        _lidClosed = true;
                        _gen++;
                        OnClosed();
                        PublishStatus();
                        return;
                    }
                    _lidClosed = closed;
                    Log.Write("lid baseline: " + (closed ? "closed (not acting until it changes)" : "open"));
                });
                return;
            }
            _pendingLid = value;
            // Opening is not debounced: frozen programs must come back at once, also when a scan or a
            // profile change is running or queued. A bounce back to closed goes through the timer below.
            _lidOpening = value != 0;
            if (_lidOpening) Post(() => { });       // wakes the worker, which handles the open first
            if (_lidTimer == null) _lidTimer = new Timer(_ => { int v = _pendingLid; Post(() => ApplyLid(v)); }, null, Timeout.Infinite, Timeout.Infinite);
            _lidTimer.Change(_cfg.debounceMs, Timeout.Infinite);
        }

        public void OnPowerSourceEvent(int value)
        {
            if (_acTimer == null) _acTimer = new Timer(_ => Post(ApplyPowerSource), null, Timeout.Infinite, Timeout.Infinite);
            _acTimer.Change(Math.Max(0, _cfg.powerPlan.powerSourceDebounceMs), Timeout.Infinite);
        }

        /// Test hook: act as if the lid changed (no baseline, no debounce).
        public void Simulate(int value) { _lidOpening = value != 0; Post(() => ApplyLid(value)); }

        // ------------------------------------------------------------ lid

        void ApplyLid(int value)
        {
            bool closed = value == 0;
            if (closed == _lidClosed) return;
            if (closed && _lidOpening) return;   // opened again while this was queued
            _lidClosed = closed;
            _gen++;
            if (closed) OnClosed(); else OnOpened();
            if (!closed) DisplayTick();      // Windows may have restored the old display mode on lid open
            PublishStatus();
        }

        void OnClosed()
        {
            Log.Write("LID_CLOSED (" + (PowerSource.OnAC() ? "AC" : "battery") + ", admin=" + Native.IsAdmin() + ")");
            _skippedExternal = false;
            if (_cfg.onlyWhenNoExternalMonitor && DisplayController.ExternalMonitorActive())
            {
                _skippedExternal = true;
                Log.Write("external monitor active, onlyWhenNoExternalMonitor=true: doing nothing");
                Status = "lid closed, external monitor: inactive";
                return;
            }
            if (_cfg.turnOffDisplay)
            {
                if (Native.IsModernStandby() && !_cfg.displayOffOnModernStandby)
                    Log.Write("skip display off: Modern Standby system (display off = enter standby, network dropped); panel backlight is already off with the lid closed");
                else { DisplayController.Off(); Log.Write("display off"); }
            }

            var tree = ProcessTree.Snapshot();
            var wm = _guard.Evaluate(tree, _session);
            _scansDone = 0;
            _overCount.Clear();
            _loggedExempt.Clear();
            if (wm.On)
            {
                _lastWorkReason = wm.Reason;
                Log.Write("WORK_MODE on, reason: " + wm.Reason + " -> no clock lock, no freezing");
                Status = "lid closed, work mode (" + wm.Reason + ")";
            }
            else
            {
                _lastWorkReason = null;
                Activate(tree, wm);
            }
            _probe.Reset();
            _probeAt = DateTime.MinValue;
            ScheduleScan(_cfg.gpuDetector.settleDelayMs);
        }

        /// One log line a minute while the lid is closed, in every lid mode.
        void ProbeTick()
        {
            if ((DateTime.UtcNow - _probeAt).TotalSeconds < ProbeSeconds) return;
            _probeAt = DateTime.UtcNow;
            Log.Write("power: " + _probe.Read());
        }

        void OnOpened()
        {
            Log.Write("LID_OPENED");
            if (_scanTimer != null) _scanTimer.Change(Timeout.Infinite, Timeout.Infinite);
            Deactivate("lid opened");
            if (!_skippedExternal && _cfg.turnOffDisplay && (!Native.IsModernStandby() || _cfg.displayOffOnModernStandby))
            { DisplayController.On(); Log.Write("display on"); }
            Status = "idle";
        }

        // ------------------------------------------------------------ saving on / off

        void Activate(ProcessTree tree, WorkModeResult wm)
        {
            _saving = true;
            Status = "lid closed, saving";
            if (_cfg.gpu.lockClocks && !_state.clocksLocked && !_state.fallbackLocked)
            {
                if (GpuController.Lock(_cfg.gpu)) _state.clocksLocked = true;
                else if (!string.IsNullOrEmpty(_cfg.gpu.fallbackLockCommand) && GpuController.RunCommand(_cfg.gpu.fallbackLockCommand, "fallback lock"))
                    _state.fallbackLocked = true;
                Persist();
            }
            ApplyPowerPlan();
            SuspendStatic(tree, wm);
        }

        void Deactivate(string why)
        {
            if (_frozen.Count > 0) Log.Write("unfreezing " + _frozen.Count + " process(es) (" + why + ")");
            foreach (var it in _frozen.Values.ToList())
            {
                if (FreezeController.Undo(it)) Log.Write("unfrozen " + it.name + " pid " + it.pid + " (" + it.level + ")");
                _frozen.Remove(it.Key());
            }
            _state.frozen.Clear();
            Persist();
            _cpuCap.Release();
            if (_state.clocksLocked) { GpuController.Reset(_cfg.gpu); _state.clocksLocked = false; Persist(); }
            if (_state.fallbackLocked) { GpuController.RunCommand(_cfg.gpu.fallbackRestoreCommand, "fallback restore"); _state.fallbackLocked = false; Persist(); }
            RestorePowerPlan();
            _saving = false;
            _overCount.Clear();
        }

        // ------------------------------------------------------------ power plan

        void ApplyPowerPlan()
        {
            var p = _cfg.powerPlan;
            if (!p.enabled || _state.planSwitched) return;
            if (PowerSource.OnAC()) { Log.Write("skip_power_plan: AC"); return; }
            if (string.IsNullOrEmpty(p.onLidClosed) || p.onLidClosed.StartsWith("<")) { Log.Write("skip_power_plan: powerPlan.onLidClosed not set"); return; }
            if (string.Equals(p.onLidClosed.Trim(), PowerPlanController.PowerSaverGuid, StringComparison.OrdinalIgnoreCase))
            { Log.Write("skip_power_plan: refusing the stock Power saver plan (USB selective suspend can drop COM ports); create LidSaver"); return; }
            string cur = PowerPlanController.Active();
            if (cur == null) return;
            if (string.Equals(cur, p.onLidClosed.Trim(), StringComparison.OrdinalIgnoreCase)) return;
            if (PowerPlanController.Set(p.onLidClosed.Trim()))
            {
                _state.originalPlan = cur; _state.planSwitched = true; Persist();
            }
        }

        void RestorePowerPlan()
        {
            if (!_state.planSwitched) return;
            PowerPlanController.Set(_state.originalPlan);
            _state.planSwitched = false; _state.originalPlan = ""; Persist();
        }

        void ApplyPowerSource()
        {
            bool ac = PowerSource.OnAC();
            Log.Write("power source: " + (ac ? "AC" : "battery"));
            ProfileTick();
            if (!_lidClosed || !_saving) return;
            if (ac) RestorePowerPlan(); else ApplyPowerPlan();
        }

        // ------------------------------------------------------------ freezing

        string LevelFor(ProcInfo p, ProcessTree tree)
        {
            string lvl;
            foreach (var kv in _cfg.freeze.perProcessLevel)
                if (ProcessTree.NameEq(kv.Key, p.Name) && FreezeController.IsLevel(kv.Value)) return kv.Value;
            if (IsChromium(p, tree) && FreezeController.IsLevel(_cfg.freeze.chromiumLevel)) return _cfg.freeze.chromiumLevel;
            lvl = _cfg.freeze.defaultLevel;
            return FreezeController.IsLevel(lvl) ? lvl : "eco";
        }

        static bool IsChromium(ProcInfo p, ProcessTree tree)
        {
            if (p.CommandLine.IndexOf("--type=", StringComparison.OrdinalIgnoreCase) >= 0) return true;
            List<ProcInfo> kids;
            if (tree.Children.TryGetValue(p.Pid, out kids))
                foreach (var k in kids)
                    if (ProcessTree.NameEq(k.Name, p.Name) && k.CommandLine.IndexOf("--type=", StringComparison.OrdinalIgnoreCase) >= 0) return true;
            return false;
        }

        /// Freeze `p` (and its tree if configured). Every member is checked for exemptions on its own.
        void FreezeTarget(ProcInfo p, ProcessTree tree, HashSet<int> prot, string reason, string forcedLevel)
        {
            var targets = new List<ProcInfo>();
            ProcInfo root = p;
            if (_cfg.freeze.freezeProcessTree)
            {
                foreach (var a in tree.Ancestors(p))
                {
                    if (!ProcessTree.NameEq(a.Name, p.Name)) break;
                    root = a;
                }
                targets.Add(root);
                targets.AddRange(tree.Descendants(root));
            }
            else targets.Add(p);

            string level = forcedLevel ?? LevelFor(root, tree);
            foreach (var t in targets)
            {
                if (_lidOpening) return;
                string key = t.Pid + ":" + t.StartTime;
                if (_frozen.ContainsKey(key)) continue;
                string ex = Protection.Exemption(t, _cfg, prot, _session, _myPid);
                if (ex != null)
                {
                    if (t == p && _loggedExempt.Add(key)) Log.Write("not freezing " + t.Name + " pid " + t.Pid + ": " + ex);
                    continue;
                }
                var it = FreezeController.Apply(t, level, _cfg.freeze.throttleCpuPercent, reason);
                if (it == null) continue;
                _frozen[key] = it;
                _state.frozen.Add(it);
                Persist();
                Log.Write("frozen " + t.Name + " pid " + t.Pid + " level=" + it.level + " (" + reason + ")");
            }
        }

        void SuspendStatic(ProcessTree tree, WorkModeResult wm)
        {
            var sp = _cfg.suspendProcesses;
            if (!sp.enabled || sp.names.Count == 0) return;
            var prot = Protection.ProtectedPids(tree, _cfg, wm, _session);
            foreach (var p in tree.ByPid.Values.ToList())
            {
                foreach (var n in sp.names)
                {
                    if (!ProcessTree.NameEq(n, p.Name)) continue;
                    if (Protection.IsBlacklisted(p.Name)) { Log.Write("WARNING: config lists system process " + p.Name + ", ignored"); break; }
                    string lvl = null;
                    foreach (var kv in _cfg.freeze.perProcessLevel)
                        if (ProcessTree.NameEq(kv.Key, p.Name) && FreezeController.IsLevel(kv.Value)) lvl = kv.Value;
                    FreezeTarget(p, tree, prot, "static list", lvl ?? "suspend");
                    break;
                }
            }
        }

        // ------------------------------------------------------------ periodic scan while closed

        void ScheduleScan(int delayMs)
        {
            int gen = _gen;
            if (_scanTimer != null) _scanTimer.Dispose();
            _scanTimer = new Timer(_ => Post(() => { if (gen == _gen && _lidClosed) Scan(); }), null, Math.Max(0, delayMs), Timeout.Infinite);
        }

        void Scan()
        {
            ProbeTick();
            var tree = ProcessTree.Snapshot();
            var wm = _guard.Evaluate(tree, _session);
            if (_lidOpening) { ScheduleScan(_cfg.gpuDetector.rescanIntervalMs); return; }
            if (wm.On)
            {
                if (_saving)
                {
                    Log.Write("WORK_MODE switched on during lid close, reason: " + wm.Reason + " -> undoing everything, display stays off");
                    Deactivate("work mode");
                }
                else if (wm.Reason != _lastWorkReason) Log.Write("WORK_MODE still on, reason: " + wm.Reason);
                _lastWorkReason = wm.Reason;
                Status = "lid closed, work mode (" + wm.Reason + ")";
            }
            else
            {
                if (!_saving)
                {
                    Log.Write("WORK_MODE off" + (_lastWorkReason != null ? " (was: " + _lastWorkReason + ")" : "") + " -> saving");
                    _lastWorkReason = null;
                    Activate(tree, wm);
                }
                else SuspendStatic(tree, wm);

                if (_cfg.gpuDetector.enabled) DetectAndFreeze(tree, wm);
                var cl = _cfg.cpuLimit;
                if (cl.enabled && !_lidOpening && _lidClosed && _saving && (!cl.onlyInSaveMode || CurrentMode() == "save"))
                    _cpuCap.Scan(tree, wm.SerialHolders, () => _lidOpening);
            }

            _scansDone++;
            if (!_lidClosed) return;
            var d = _cfg.gpuDetector;
            if (_scansDone < d.minConsecutiveScans && _saving) ScheduleScan(0);
            else if (d.rescanIntervalMs > 0) ScheduleScan(d.rescanIntervalMs);
        }

        void DetectAndFreeze(ProcessTree tree, WorkModeResult wm)
        {
            var d = _cfg.gpuDetector;
            if (d.usePresentMon && _scansDone == 0) Log.Write("note: usePresentMon is not implemented, using GPU counters only");
            var usage = GpuDetector.Measure(d, () => _lidOpening);
            if (_lidOpening || !_lidClosed || !_saving) return; // lid opened while sampling
            var prot = Protection.ProtectedPids(tree, _cfg, wm, _session);

            var top = usage.OrderByDescending(kv => kv.Value).Take(6)
                .Select(kv => { ProcInfo pi; return (tree.ByPid.TryGetValue(kv.Key, out pi) ? pi.Name : "?") + "/" + kv.Key + "=" + kv.Value.ToString("0.0") + "%"; });
            Log.Write("GPU snapshot: " + (usage.Count == 0 ? "(no process above 0%)" : string.Join("  ", top)));

            var seen = new HashSet<string>();
            foreach (var kv in usage)
            {
                if (kv.Value < d.thresholdPercent) continue;
                ProcInfo p;
                if (!tree.ByPid.TryGetValue(kv.Key, out p)) continue;
                string key = p.Pid + ":" + p.StartTime;
                seen.Add(key);
                if (_frozen.ContainsKey(key)) continue;
                int n;
                _overCount.TryGetValue(key, out n);
                _overCount[key] = ++n;
                if (n < d.minConsecutiveScans) continue;
                string ex = Protection.Exemption(p, _cfg, prot, _session, _myPid);
                if (ex != null)
                {
                    if (n == d.minConsecutiveScans) Log.Write("GPU user " + p.Name + " pid " + p.Pid + " " + kv.Value.ToString("0.0") + "% exempt: " + ex);
                    continue;
                }
                FreezeTarget(p, tree, prot, "gpu " + kv.Value.ToString("0.0") + "% x" + n, null);
            }
            foreach (var k in _overCount.Keys.ToList()) if (!seen.Contains(k)) _overCount.Remove(k);
        }

        // ------------------------------------------------------------ state / recovery

        void Persist() { _store.Save(_state); }

        void Recover()
        {
            CpuCap.Recover();
            var old = _store.Load();
            if (old == null || old.IsEmpty()) return;
            Log.Write("RECOVERY: found state from a previous run (crash/kill) - restoring");
            foreach (var it in old.frozen)
                if (FreezeController.Undo(it)) Log.Write("recovered " + it.name + " pid " + it.pid + " (" + it.level + ")");
            if (old.clocksLocked) GpuController.Reset(_cfg.gpu);
            if (old.fallbackLocked) GpuController.RunCommand(_cfg.gpu.fallbackRestoreCommand, "fallback restore");
            if (old.planSwitched && !string.IsNullOrEmpty(old.originalPlan)) PowerPlanController.Set(old.originalPlan);
            _state = new SaverState();
            Persist();
        }

        // ------------------------------------------------------------ diagnostics

        /// Dry run: what would happen right now if the lid closed. Nothing is changed.
        public static void DryRun(Config cfg)
        {
            int session, me = System.Diagnostics.Process.GetCurrentProcess().Id;
            Native.ProcessIdToSessionId(me, out session);
            Log.Write("dry run: admin=" + Native.IsAdmin() + " power=" + (PowerSource.OnAC() ? "AC" : "battery")
                + " externalMonitor=" + DisplayController.ExternalMonitorActive() + " modernStandby=" + Native.IsModernStandby() + " activePlan=" + PowerPlanController.Active());
            var tree = ProcessTree.Snapshot();
            Log.Write("dry run: " + tree.ByPid.Count + " processes, USB serial ports: " + string.Join(", ", SerialDetector.UsbSerialPorts()));
            var wm = new WorkModeGuard(cfg, new CpuLoad()).Evaluate(tree, session);
            Log.Write("dry run: work mode " + (wm.On ? "ON (" + wm.Reason + ") -> would only turn the display off" : "off" + (wm.Reason != "" ? " (" + wm.Reason + ")" : "")));
            if (wm.SerialHolders.Count > 0) Log.Write("dry run: serial holders: " + string.Join(",", wm.SerialHolders));
            var prot = Protection.ProtectedPids(tree, cfg, wm, session);
            Log.Write("dry run: protected tree = " + prot.Count + " processes");
            var usage = GpuDetector.Measure(cfg.gpuDetector, () => false);
            foreach (var kv in usage.OrderByDescending(x => x.Value))
            {
                if (kv.Value < 0.1) continue;
                ProcInfo p;
                string name = tree.ByPid.TryGetValue(kv.Key, out p) ? p.Name : "?";
                string verdict;
                if (p == null) verdict = "gone";
                else if (kv.Value < cfg.gpuDetector.thresholdPercent) verdict = "below threshold";
                else
                {
                    string ex = Protection.Exemption(p, cfg, prot, session, me);
                    verdict = ex != null ? "exempt: " + ex : "WOULD FREEZE (after " + cfg.gpuDetector.minConsecutiveScans + " scans)";
                }
                Log.Write("dry run: " + name + " pid " + kv.Key + " gpu " + kv.Value.ToString("0.0") + "% -> " + verdict);
            }
        }
    }
}
