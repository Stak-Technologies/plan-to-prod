#!/usr/bin/env python3
"""Context ceiling for release-gate agents: hand off at the warn line, stop at the hard line.

  context_cap.py arm [--session ID] [--warn N] [--stop N] [--run-id R]   coordinator, at preflight
  context_cap.py disarm [--session ID]                                     coordinator, at close-out
  context_cap.py status
  context_cap.py hook      PreToolUse / PostToolUse hook; reads the hook JSON on stdin

Scope (opt-in; sessions that are not armed are never touched):
  - a SUBAGENT (hook input carries `agent_id`) whose parent session has a marker file
    <CONTEXT_CAP_DIR>/<session_id>.json, written by `arm`; or
  - any thread of a process started with GATE_CONTEXT_CAP set (for example a separate CLI lane).
CONTEXT_CAP_DIR defaults to ~/.claude/run-state/context-cap. The main thread of an armed session
(the coordinator) is not capped; it keeps its own line.

Context = input + cache-read + cache-creation tokens of the agent's latest API call, read from
its own transcript. PostToolUse at >= warn: tells the agent to write its handoff and stop.
PreToolUse at >= stop: denies every tool except the ones needed to write the handoff and exit.
Any error inside the hook exits 0 with no output, so a broken hook never blocks a session.
"""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

MARKER_DIR = Path(os.environ.get("CONTEXT_CAP_DIR", Path.home() / ".claude/run-state/context-cap"))
DEFAULT_WARN = 120_000
DEFAULT_STOP = 150_000
TAIL_BYTES = 1_000_000
MARKER_MAX_AGE_S = 7 * 86400
# Tools a capped agent may still use to finish; add your client's hand-back tool with CONTEXT_CAP_HANDOFF_TOOLS.
HANDOFF_TOOLS = {"Write", "Edit", "SendMessage"} | set(filter(None, os.environ.get("CONTEXT_CAP_HANDOFF_TOOLS", "").split(",")))
# One plain git command (optionally after a cd); any chaining, pipe or substitution is denied.
GIT_ONLY = re.compile(r"^\s*(cd\s+[^\s;&|`$()]+\s*&&\s*)?git\s[^;&|`$()\n]*$")


def last_context(transcript):
    """Context size of the latest real API call in a transcript, or None."""
    try:
        size = transcript.stat().st_size
        with transcript.open("rb") as f:
            f.seek(max(0, size - TAIL_BYTES))
            lines = f.read().splitlines()
    except OSError:
        return None
    for raw in reversed(lines):
        if b'"usage"' not in raw:
            continue
        try:
            msg = json.loads(raw).get("message") or {}
        except ValueError:
            continue
        usage = msg.get("usage") if isinstance(msg, dict) else None
        if not usage or msg.get("model") == "<synthetic>":
            continue
        return sum(usage.get(k) or 0 for k in
                   ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
    return None


def scope(event):
    """(transcript path, thresholds) when the cap applies to this hook call, else None."""
    transcript_path = event.get("transcript_path") or ""
    session_id = event.get("session_id") or ""
    agent_id = event.get("agent_id")
    marker = MARKER_DIR / f"{session_id}.json"
    limits = {"warn": DEFAULT_WARN, "stop": DEFAULT_STOP}
    if agent_id and session_id and marker.is_file():
        try:
            limits.update({k: int(v) for k, v in json.loads(marker.read_text()).items() if k in limits})
        except (ValueError, OSError):
            pass
    elif not os.environ.get("GATE_CONTEXT_CAP"):
        return None
    if agent_id:
        base = Path(transcript_path[:-6] if transcript_path.endswith(".jsonl") else transcript_path)
        transcript = base / "subagents" / f"agent-{agent_id}.jsonl"
    else:
        transcript = Path(transcript_path)
    return (transcript, limits) if transcript.is_file() else None


def decide(event):
    """Hook output dict, or None for no output."""
    found = scope(event)
    if not found:
        return None
    transcript, limits = found
    ctx = last_context(transcript)
    if ctx is None:
        return None
    name = event.get("hook_event_name")
    k = ctx // 1000
    if name == "PreToolUse" and ctx >= limits["stop"]:
        tool = event.get("tool_name") or ""
        command = (event.get("tool_input") or {}).get("command", "") if tool == "Bash" else ""
        if tool in HANDOFF_TOOLS or (tool == "Bash" and GIT_ONLY.match(command or "")):
            return None
        return {"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": (
                f"CONTEXT CEILING: this agent is at {k}k tokens, past the gate's hard line of "
                f"{limits['stop'] // 1000}k. Only Write/Edit (your handoff file), git commit of your "
                "work in progress and SendMessage are allowed now. Write the handoff "
                "(State, What changed, Evidence, For the next stage), then hand back and stop. A fresh "
                "agent continues from the handoff.")}}
    if name == "PostToolUse" and ctx >= limits["warn"]:
        return {"hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": (
                f"CONTEXT LINE: this agent is at {k}k tokens (gate line {limits['warn'] // 1000}k, hard stop "
                f"{limits['stop'] // 1000}k). Finish the step you are on, commit, write your handoff "
                "file, hand back and stop. Do not start new work.")}}
    return None


def cmd_hook():
    try:
        out = decide(json.load(sys.stdin))
        if out:
            print(json.dumps(out))
    except Exception:  # noqa: BLE001 - a hook must never break the session it runs in
        pass
    return 0


def cmd_arm(a):
    session = a.session or os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not session:
        print("no session id: pass --session or run inside a Claude Code session", file=sys.stderr)
        return 2
    MARKER_DIR.mkdir(parents=True, exist_ok=True)
    now = time.time()
    for old in MARKER_DIR.glob("*.json"):
        if now - old.stat().st_mtime > MARKER_MAX_AGE_S:
            old.unlink(missing_ok=True)
    marker = MARKER_DIR / f"{session}.json"
    marker.write_text(json.dumps({"warn": a.warn, "stop": a.stop, "run_id": a.run_id, "armed_at": int(now)}))
    print(f"ARMED {marker} warn={a.warn} stop={a.stop}")
    return 0


def cmd_disarm(a):
    session = a.session or os.environ.get("CLAUDE_CODE_SESSION_ID")
    marker = MARKER_DIR / f"{session}.json"
    marker.unlink(missing_ok=True)
    print(f"DISARMED {marker}")
    return 0


def cmd_status(_):
    markers = sorted(MARKER_DIR.glob("*.json")) if MARKER_DIR.is_dir() else []
    for m in markers:
        print(m.stem, m.read_text())
    if not markers:
        print("no armed sessions")
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("hook")
    arm = sub.add_parser("arm")
    arm.add_argument("--session")
    arm.add_argument("--warn", type=int, default=DEFAULT_WARN)
    arm.add_argument("--stop", type=int, default=DEFAULT_STOP)
    arm.add_argument("--run-id", default="")
    dis = sub.add_parser("disarm")
    dis.add_argument("--session")
    sub.add_parser("status")
    a = p.parse_args()
    if a.cmd == "hook":
        return cmd_hook()
    handler = {"arm": cmd_arm, "disarm": cmd_disarm, "status": cmd_status}[a.cmd]
    return handler(a)


if __name__ == "__main__":
    sys.exit(main())
