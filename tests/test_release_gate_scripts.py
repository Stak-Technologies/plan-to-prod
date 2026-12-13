"""The release gate's helper scripts: context_cap (the hook), run_cost and test_lane.

Each test builds throwaway transcripts and state folders in a temp dir.
Run from the repo root: python3 -m unittest discover -s tests
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "skills" / "release-gate" / "scripts"
HOOK = SCRIPTS / "context_cap_hook.sh"
CAP = SCRIPTS / "context_cap.py"
COST = SCRIPTS / "run_cost.py"
LANE = SCRIPTS / "test_lane.py"
SESSION = "11111111-2222-3333-4444-555555555555"


def usage_line(ctx, model="claude-opus-x", mid="m"):
    return json.dumps({"timestamp": "2030-01-01T00:00:00Z", "message": {
        "id": mid, "model": model,
        "usage": {"input_tokens": 10, "cache_read_input_tokens": ctx - 1010,
                  "cache_creation_input_tokens": 1000, "output_tokens": 50}}})


@unittest.skipIf(shutil.which("sh") is None, "needs a POSIX shell")
class GateScriptsBase(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        proj = tmp / "projects" / "-x"
        self.sub = proj / SESSION / "subagents"
        self.sub.mkdir(parents=True)
        self.main = proj / f"{SESSION}.jsonl"
        self.main.write_text(usage_line(150_000, mid="c1") + "\n")
        self.env = {**os.environ, "CONTEXT_CAP_DIR": str(tmp / "markers"), "TEST_LANE_DIR": str(tmp / "lanes")}
        self.env.pop("GATE_CONTEXT_CAP", None)

    def agent(self, agent_id, ctxs, name, model="claude-opus-x", finished=False):
        lines = [usage_line(c, model=model, mid=f"{agent_id}-{i}") for i, c in enumerate(ctxs)]
        (self.sub / f"agent-{agent_id}.jsonl").write_text("\n".join(lines) + "\n")
        (self.sub / f"agent-{agent_id}.meta.json").write_text(json.dumps(
            {"name": name, "description": name, "finished": finished}))

    def hook(self, event, extra_env=None, raw=None):
        p = subprocess.run(["sh", str(HOOK)], input=raw if raw is not None else json.dumps(event),
                           capture_output=True, text=True, env={**self.env, **(extra_env or {})})
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout) if p.stdout.strip() else None

    def event(self, name, agent_id=None, tool="Read", command=None):
        e = {"session_id": SESSION, "transcript_path": str(self.main), "cwd": "/", "hook_event_name": name,
             "tool_name": tool, "tool_input": {"command": command} if command else {}}
        if agent_id:
            e["agent_id"] = agent_id
        return e

    def cap(self, *args):
        subprocess.run([sys.executable, str(CAP), *args, "--session", SESSION],
                       check=True, capture_output=True, env=self.env)


class ContextCap(GateScriptsBase):
    def test_unarmed_session_gets_nothing(self):
        self.agent("big", [150_000], "x-fix-opus")
        self.assertIsNone(self.hook(self.event("PostToolUse", "big")))
        self.assertIsNone(self.hook(self.event("PreToolUse", "big")))

    def test_armed_main_thread_is_never_capped(self):
        self.cap("arm")
        self.assertIsNone(self.hook(self.event("PostToolUse")))
        self.assertIsNone(self.hook(self.event("PreToolUse")))

    def test_armed_subagent_under_line_gets_nothing(self):
        self.cap("arm")
        self.agent("small", [40_000, 80_000], "x-test-sonnet")
        self.assertIsNone(self.hook(self.event("PostToolUse", "small")))

    def test_armed_subagent_over_warn_is_told_to_hand_off(self):
        self.cap("arm")
        self.agent("warm", [110_000, 125_000], "x-fix-opus")
        text = self.hook(self.event("PostToolUse", "warm"))["hookSpecificOutput"]["additionalContext"]
        self.assertIn("CONTEXT LINE", text)
        self.assertIn("125k", text)
        self.assertIsNone(self.hook(self.event("PreToolUse", "warm")))

    def test_armed_subagent_over_stop_is_denied_except_handoff_tools(self):
        self.cap("arm")
        self.agent("hot", [155_000], "x-fix-opus")
        deny = self.hook(self.event("PreToolUse", "hot", tool="Read"))
        self.assertEqual(deny["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIsNone(self.hook(self.event("PreToolUse", "hot", tool="Write")))
        self.assertIsNone(self.hook(self.event("PreToolUse", "hot", tool="Bash", command='git commit -m "wip"')))
        self.assertIsNone(self.hook(self.event("PreToolUse", "hot", tool="Bash", command="cd repo && git add -A")))
        for command in ("pytest -q", "git status; rm -rf x", "git log | head", "git commit -m $(cat f)"):
            with self.subTest(command=command):
                out = self.hook(self.event("PreToolUse", "hot", tool="Bash", command=command))
                self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_marker_thresholds_are_used(self):
        self.cap("arm", "--warn", "50000", "--stop", "60000")
        self.agent("mid", [70_000], "x-fix-opus")
        out = self.hook(self.event("PreToolUse", "mid", tool="Grep"))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_env_opt_in_caps_main_thread_of_a_lane(self):
        out = self.hook(self.event("PostToolUse"), {"GATE_CONTEXT_CAP": "1"})
        self.assertIn("CONTEXT LINE", out["hookSpecificOutput"]["additionalContext"])

    def test_garbage_input_never_fails(self):
        self.cap("arm")
        for raw in ("not json", "", "[]", "null"):
            with self.subTest(raw=raw):
                self.assertIsNone(self.hook(None, raw=raw))

    def test_disarm_removes_marker(self):
        self.cap("arm")
        self.cap("disarm")
        self.agent("hot", [155_000], "x-fix-opus")
        self.assertIsNone(self.hook(self.event("PreToolUse", "hot")))


class RunCost(GateScriptsBase):
    def test_report_and_running_check(self):
        self.agent("t1", [60_000], "p1-test-sonnet", model="claude-sonnet-x")
        self.agent("t2", [130_000], "p2-test-opus", finished=True)
        self.agent("b1", [125_000], "p1-fix-opus")
        self.agent("r1", [90_000], "merged-review-opus", finished=True)
        rep = json.loads(subprocess.run([sys.executable, str(COST), "--transcript", str(self.main), "--json"],
                                        check=True, capture_output=True, text=True).stdout)
        self.assertEqual(rep["agents"], 5)
        self.assertEqual(rep["over_line"]["agents"], 3)  # coordinator 150k, t2 130k, b1 125k
        self.assertEqual(rep["reviews"], 1)
        self.assertEqual([m["name"] for m in rep["mismatch"]], ["p2-test-opus"])
        self.assertEqual(set(rep["by_role"]), {"coordinator", "tester", "builder", "review"})
        run = subprocess.run([sys.executable, str(COST), "--transcript", str(self.main), "--running"],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 1)
        self.assertIn("OVER-LINE p1-fix-opus ctx=125k", run.stdout)
        self.assertNotIn("p2-test-opus", run.stdout)  # a finished agent needs no action

    def test_text_report_runs(self):
        self.agent("t1", [60_000], "p1-test-sonnet", model="claude-sonnet-x")
        out = subprocess.run([sys.executable, str(COST), "--transcript", str(self.main)],
                             check=True, capture_output=True, text=True).stdout
        self.assertIn("ROLE/MODEL MISMATCH 0", out)


@unittest.skipIf(os.name != "posix", "test_lane.py is Unix only")
class TestLane(GateScriptsBase):
    def lane(self, *args):
        return subprocess.run([sys.executable, str(LANE), *args], capture_output=True, text=True,
                              env={**self.env, "TEST_LANE_POLL": "0.05"})

    def test_run_returns_the_command_exit_code_and_logs_history(self):
        ok = self.lane("run", "ok", "--", sys.executable, "-c", "pass")
        bad = self.lane("run", "bad", "--", sys.executable, "-c", "raise SystemExit(3)")
        self.assertEqual((ok.returncode, bad.returncode), (0, 3))
        history = (Path(self.env["TEST_LANE_DIR"]) / "history.tsv").read_text().splitlines()
        self.assertEqual([line.split("\t")[1] for line in history], ["ok", "bad"])
        self.assertTrue(history[1].endswith("exit=3"))

    def test_status_with_nothing_queued_is_clean(self):
        status = self.lane("status")
        self.assertEqual(status.returncode, 0, status.stdout)
        self.assertIn("lanes 0/", status.stdout)

    def test_bad_usage_prints_help(self):
        self.assertEqual(self.lane("run", "x").returncode, 64)


if __name__ == "__main__":
    unittest.main()
