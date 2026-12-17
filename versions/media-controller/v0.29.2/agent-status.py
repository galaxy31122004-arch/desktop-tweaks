"""Hook for Claude Code / Codex: records each session's state for the glass media bar.

Usage (hook command):  python agent-status.py <running|done|end> [claude|codex]
Reads the hook JSON from stdin (session_id, cwd). Writes agent-status/<session>.json.
Never blocks or fails the agent: any error is swallowed and exit code is 0.
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(HERE, "agent-status")


def main():
    state = sys.argv[1] if len(sys.argv) > 1 else "running"
    tool = sys.argv[2] if len(sys.argv) > 2 else "claude"
    try:
        raw = sys.stdin.buffer.read().decode("utf-8-sig", "replace").strip()
        data = json.loads(raw or "{}")
    except Exception:
        data = {}
    sid = str(data.get("session_id") or data.get("thread_id") or "unknown")
    sid = "".join(c for c in sid if c.isalnum() or c in "-_")[:80] or "unknown"
    path = os.path.join(DIR, f"{tool}-{sid}.json")
    if state == "end":
        try:
            os.remove(path)
        except OSError:
            pass
        return
    cwd = data.get("cwd") or os.getcwd()
    name = os.path.basename(os.path.normpath(cwd)) or cwd
    os.makedirs(DIR, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"tool": tool, "name": name, "cwd": cwd, "state": state, "ts": time.time()}, f)
    os.replace(tmp, path)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
