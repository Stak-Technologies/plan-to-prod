#!/usr/bin/env python3
"""Run a heavy test command in one of N lanes, first come, first served.

  test_lane.py run <name> -- <command...>   exit code = the command's; 75 = no lane in time
  test_lane.py status                       lanes, queue, load; exit 1 = BOTTLENECK

Env: TEST_LANES (default cores/3, 2 to 4), TEST_LANE_DIR (default ~/.claude/run-state/test-lanes),
TEST_LANE_MAX_WAIT (s, 3600), TEST_LANE_WARN (s, 600), TEST_LANE_POLL (s, 5).
Each finished run appends a line to history.tsv in TEST_LANE_DIR: name, wait, run time, exit code.
Unix only (fcntl, os.getloadavg).
"""
import fcntl
import json
import os
import signal
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

CORES = os.cpu_count() or 2
LANES = int(os.environ.get("TEST_LANES", max(2, min(4, CORES // 3))))
WARN = float(os.environ.get("TEST_LANE_WARN", 600))
MAX_WAIT = float(os.environ.get("TEST_LANE_MAX_WAIT", 3600))
POLL = float(os.environ.get("TEST_LANE_POLL", 5))
DIR = Path(os.environ.get("TEST_LANE_DIR", Path.home() / ".claude/run-state/test-lanes"))


def alive(pid):
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def machine_has_room():
    return os.getloadavg()[0] < CORES * 0.7


@contextmanager
def state():
    """The lane table under an exclusive file lock; entries of dead processes are dropped."""
    DIR.mkdir(parents=True, exist_ok=True)
    with open(DIR / "state.json", "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        s = json.loads(f.read() or '{"running": [], "waiting": []}')
        # A killed runner can leave its test alive, so the child keeps the lane too.
        s["running"] = [e for e in s["running"] if alive(e["pid"]) or alive(e.get("child"))]
        s["waiting"] = [e for e in s["waiting"] if alive(e["pid"])]
        yield s
        f.seek(0)
        f.truncate()
        json.dump(s, f, indent=1)


def status():
    now = time.time()
    with state() as s:
        running, waiting = list(s["running"]), list(s["waiting"])
    for e in running:
        print(f"running {e['name']} pid={e['pid']} for {(now - e['since']) / 60:.0f} min")
    for e in waiting:
        print(f"waiting {e['name']} pid={e['pid']} for {(now - e['since']) / 60:.0f} min")
    print(f"lanes {len(running)}/{LANES} busy, load {os.getloadavg()[0]:.1f} of {CORES} cores")
    if machine_has_room() and any(now - e["since"] >= WARN for e in waiting):
        print(f"BOTTLENECK: a test waited over {WARN / 60:.0f} min while the machine has room. "
              "Raise TEST_LANES or cut repeated runs.")
        return 1
    return 0


def run(name, command):
    me, start = os.getpid(), time.time()
    with state() as s:
        s["waiting"].append({"name": name, "pid": me, "since": start})
    child, warned = None, False

    def stop(signum, _frame):
        if child and child.poll() is None:
            os.killpg(child.pid, signal.SIGTERM)
        sys.exit(128 + signum)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    while True:
        with state() as s:
            if s["waiting"] and s["waiting"][0]["pid"] == me and len(s["running"]) < LANES:
                s["waiting"].pop(0)
                s["running"].append({"name": name, "pid": me, "since": time.time()})
                break
        waited = time.time() - start
        if waited >= MAX_WAIT:
            print(f"test_lane: {name} got no lane in {MAX_WAIT / 60:.0f} min", file=sys.stderr)
            return 75
        if waited >= WARN and not warned and machine_has_room():
            print(f"test_lane: BOTTLENECK: {name} waited {waited / 60:.0f} min, load "
                  f"{os.getloadavg()[0]:.1f} of {CORES} cores", file=sys.stderr, flush=True)
            warned = True
        time.sleep(POLL)
    began = time.time()
    child = subprocess.Popen(command, start_new_session=True)
    with state() as s:
        for e in s["running"]:
            if e["pid"] == me:
                e["child"] = child.pid
    code = child.wait()
    line = (f"{time.strftime('%FT%T')}\t{name}\twait={began - start:.0f}s"
            f"\trun={time.time() - began:.0f}s\texit={code}")
    with open(DIR / "history.tsv", "a") as h:
        h.write(line + "\n")
    print(line, file=sys.stderr)
    return code if code >= 0 else 128 - code


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["status"]:
        sys.exit(status())
    if len(args) >= 4 and args[0] == "run" and args[2] == "--":
        sys.exit(run(args[1], args[3:]))
    print(__doc__)
    sys.exit(64)
