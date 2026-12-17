"""Hook for Claude Code / Codex: records each session's state for the glass media bar.

Usage (hook command):  python agent-status.py <state> [claude|codex]
  ready    SessionStart         - session open, waiting for a prompt
  running  UserPromptSubmit     - working (clears the activity line, starts the clock)
  tool     PreToolUse           - working, activity = what the tool does ("Editing files")
  post     PostToolUse          - a tool finished: leaves "needs" back to "running"
  needs    Notification         - waiting for the user (permission prompt / question)
  done     Stop                 - finished
  end      SessionEnd           - remove the entry
Reads the hook JSON from stdin (session_id, cwd, tool_name). Writes agent-status/<tool>-<session>.json.
Never blocks or fails the agent: any error is swallowed and exit code is 0.
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(HERE, "agent-status")

ACTIVITY = {
    "Edit": "Editing files", "MultiEdit": "Editing files", "Write": "Writing files",
    "NotebookEdit": "Editing notebook", "Read": "Reading files", "Grep": "Searching code",
    "Glob": "Searching files", "Bash": "Running command", "PowerShell": "Running command",
    "WebFetch": "Reading the web", "WebSearch": "Searching the web", "Agent": "Running agents",
    "Task": "Running agents", "Skill": "Using a skill", "TodoWrite": "Planning",
    "AskUserQuestion": "Asking you", "apply_patch": "Editing files", "shell": "Running command",
}


def activity(tool_name):
    if not tool_name:
        return ""
    if tool_name in ACTIVITY:
        return ACTIVITY[tool_name]
    if tool_name.startswith("mcp__"):
        return "Using " + tool_name.split("__")[1].replace("_", " ").replace("claude ai ", "")
    return "Working"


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
        for p in (path, path[:-5] + ".info"):   # .info = model/context written by the status line
            try:
                os.remove(p)
            except OSError:
                pass
        return
    try:
        with open(path, encoding="utf-8") as f:
            rec = json.load(f)
    except Exception:
        rec = {}
    now = time.time()
    old = rec.get("state")
    if state == "post":
        if old != "needs":
            return                      # nothing to change: skip the write
        state = "running"
    elif state == "tool":
        rec["activity"] = activity(str(data.get("tool_name") or ""))
        rec["activity_ts"] = now
        state = "running"
        if old not in ("running", "needs"):
            rec["started"] = now
    elif state == "running":
        rec["activity"] = ""
        rec["activity_ts"] = now
        rec["started"] = now
    elif state == "needs":
        if old in ("done", "ready", None):
            return                      # idle reminders after Stop are not "needs you"
    elif state == "ready":
        if old in ("running", "needs"):
            return                      # resume/compact inside a running turn
    cwd = data.get("cwd") or rec.get("cwd") or os.getcwd()
    rec.update({"tool": tool, "name": os.path.basename(os.path.normpath(cwd)) or cwd,
                "cwd": cwd, "state": state, "ts": now})
    if state == "needs":
        rec["message"] = str(data.get("message") or "")[:120]
    os.makedirs(DIR, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(rec, f)
    os.replace(tmp, path)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
