"""plan_lint.py behaviour, the shipped skill/agent files, manifests and example plans.

Run from the repo root: python3 -m unittest discover -s tests
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
SKILLS = REPO / "skills"
AGENTS = REPO / "agents"
LINT_PATH = SKILLS / "dev-plan" / "scripts" / "plan_lint.py"
TEMPLATES = SKILLS / "dev-plan" / "templates"

spec = importlib.util.spec_from_file_location("plan_lint", LINT_PATH)
plan_lint = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plan_lint)


def run_lint(*args, env=None):
    return subprocess.run(
        [sys.executable, str(LINT_PATH), *args], capture_output=True, text=True, env=env
    )


def edit(path, old, new):
    text = path.read_text(encoding="utf-8")
    assert old in text, f"fixture drifted: {old!r} not in {path.name}"
    path.write_text(text.replace(old, new), encoding="utf-8")


def mark_reviewed(plan_dir, main_file="00-context.md"):
    shutil.copy(TEMPLATES / "red_team.yaml", plan_dir / "red_team.yaml")
    edit(plan_dir / "red_team.yaml", "status: pending ", "status: reconciled ")
    edit(plan_dir / main_file, "status: draft ", "status: reconciled ")


class LintBehaviour(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def codes(self, plan_dir, gate="draft"):
        return plan_lint.lint(plan_dir, gate)[0].codes()

    def standard(self, name="plan"):
        plan_dir = self.tmp / name
        plan_lint.build_standard_plan(plan_dir)
        return plan_dir

    def lite(self, name="lite"):
        plan_dir = self.tmp / name
        plan_lint.build_lite_plan(plan_dir)
        return plan_dir

    def test_filled_standard_templates_pass(self):
        plan_dir = self.standard()
        result = run_lint(str(plan_dir))
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("plan-lint: PASS gate=draft tier=standard status=draft", result.stdout.splitlines()[-1])

    def test_filled_lite_template_passes(self):
        self.assertEqual(self.codes(self.lite()), set())

    def test_unfilled_template_fails(self):
        plan_dir = self.tmp / "raw"
        plan_dir.mkdir()
        shutil.copy(TEMPLATES / "00-context.md", plan_dir / "00-context.md")
        result = run_lint(str(plan_dir))
        self.assertEqual(result.returncode, 1)
        self.assertIn("E-PLACEHOLDER", result.stdout)
        self.assertIn("E-FRONT", result.stdout)

    def test_unfilled_lite_template_fails(self):
        plan_dir = self.tmp / "raw-lite"
        plan_dir.mkdir()
        shutil.copy(TEMPLATES / "PLAN-lite.md", plan_dir / "PLAN.md")
        self.assertIn("E-PLACEHOLDER", self.codes(plan_dir))

    def test_execute_gate_without_red_team_fails(self):
        plan_dir = self.standard()
        result = run_lint(str(plan_dir), "--gate", "execute")
        self.assertEqual(result.returncode, 1)
        self.assertIn("E-REDTEAM red_team.yaml is missing", result.stdout)

    def test_execute_gate_passes_once_reconciled(self):
        plan_dir = self.standard()
        mark_reviewed(plan_dir)
        self.assertEqual(self.codes(plan_dir, "execute"), set())

    def test_open_critical_fails_execute_gate(self):
        plan_dir = self.standard()
        mark_reviewed(plan_dir)
        edit(plan_dir / "red_team.yaml", "open_criticals: 0", "open_criticals: 1")
        self.assertEqual(self.codes(plan_dir, "execute"), {"E-REDTEAM"})

    def test_unaccounted_critical_fails_even_at_zero_count(self):
        plan_dir = self.standard()
        mark_reviewed(plan_dir)
        edit(plan_dir / "red_team.yaml", "  critical: []", "  critical:\n    - {id: C-1, finding: f}")
        self.assertEqual(self.codes(plan_dir, "execute"), {"E-REDTEAM"})
        edit(plan_dir / "red_team.yaml", "  accepted: []", "  accepted:\n    - {id: C-1, change: fixed in 03-p1.md}")
        self.assertEqual(self.codes(plan_dir, "execute"), set())

    def test_plan_without_budget_passes(self):
        plan_dir = self.standard()
        context = (plan_dir / "00-context.md").read_text(encoding="utf-8")
        for key in ("budget:", "est_pct"):
            self.assertNotIn(key, context)
        self.assertEqual(self.codes(plan_dir), set())

    def test_budget_when_present_is_checked(self):
        plan_dir = self.standard()
        edit(plan_dir / "00-context.md", 'reason: "medium', 'est_pct: 6, reason: "medium')
        edit(plan_dir / "00-context.md", "  prior_art:", "  budget: {plan_pct: 5, stop_pct: 80}\n  prior_art:")
        self.assertEqual(self.codes(plan_dir), {"E-BUDGET"})
        edit(plan_dir / "00-context.md", "plan_pct: 5", "plan_pct: 8")
        self.assertEqual(self.codes(plan_dir), set())

    def test_close_gate_needs_only_a_verify_checklist(self):
        plan_dir = self.standard()
        mark_reviewed(plan_dir)
        edit(plan_dir / "00-context.md", "status: reconciled ", "status: closed ")
        self.assertEqual(self.codes(plan_dir, "close"), {"E-CLOSE"})
        (plan_dir / "verify.md").write_text("- [x] add a recipe; it shows in the list\n", encoding="utf-8")
        result = run_lint(str(plan_dir), "--gate", "close")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(sorted(p.name for p in plan_dir.iterdir() if not p.name[0].isdigit()),
                         ["prior-art.md", "red_team.yaml", "verify.md"])

    def test_lite_close_gate_uses_verify_section(self):
        plan_dir = self.lite()
        mark_reviewed(plan_dir, "PLAN.md")
        edit(plan_dir / "PLAN.md", "status: reconciled ", "status: closed ")
        self.assertEqual(self.codes(plan_dir, "close"), set())
        text = (plan_dir / "PLAN.md").read_text(encoding="utf-8")
        (plan_dir / "PLAN.md").write_text(text.split("## Verify")[0] + "## Verify\n\n", encoding="utf-8")
        self.assertEqual(self.codes(plan_dir, "close"), {"E-CLOSE"})

    def test_skipped_review_needs_owner_approval(self):
        plan_dir = self.standard()
        mark_reviewed(plan_dir)
        edit(plan_dir / "red_team.yaml", "status: reconciled ", "status: skipped ")
        edit(plan_dir / "red_team.yaml", 'skip_reason: ""', 'skip_reason: "typo fix"')
        result = run_lint(str(plan_dir), "--gate", "execute")
        self.assertEqual(result.returncode, 1)
        self.assertIn("approved_by", result.stdout)
        edit(plan_dir / "red_team.yaml", 'approved_by: ""', 'approved_by: "owner, in chat 2026-01-10"')
        self.assertEqual(self.codes(plan_dir, "execute"), set())

    def test_skipped_review_with_open_critical_fails(self):
        plan_dir = self.standard()
        mark_reviewed(plan_dir)
        edit(plan_dir / "red_team.yaml", "status: reconciled ", "status: skipped ")
        edit(plan_dir / "red_team.yaml", 'skip_reason: ""', 'skip_reason: "typo fix"')
        edit(plan_dir / "red_team.yaml", 'approved_by: ""', 'approved_by: "owner"')
        edit(plan_dir / "red_team.yaml", "open_criticals: 0", "open_criticals: 2")
        self.assertEqual(self.codes(plan_dir, "execute"), {"E-REDTEAM"})

    def test_plan_without_front_matter_fails(self):
        plan_dir = self.tmp / "old"
        plan_dir.mkdir()
        (plan_dir / "PLAN.md").write_text("# An old plan\n\nNo front matter.\n", encoding="utf-8")
        result = run_lint(str(plan_dir))
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("E-FRONT", result.stdout)

    def test_schema_must_be_1(self):
        plan_dir = self.standard()
        edit(plan_dir / "00-context.md", "schema: 1", "schema: 2")
        self.assertEqual(self.codes(plan_dir), {"E-FRONT"})

    def test_merge_policy_values(self):
        plan_dir = self.standard()
        for depth in ("to-plan-branch", "to-integration", "to-production"):
            edit(plan_dir / "00-context.md", "depth: feature-only", f"depth: {depth}")
            self.assertEqual(self.codes(plan_dir), set(), depth)
            edit(plan_dir / "00-context.md", f"depth: {depth}", "depth: feature-only")
        edit(plan_dir / "00-context.md", "depth: feature-only", "depth: anywhere")
        self.assertEqual(self.codes(plan_dir), {"E-MERGE"})

    def test_only_documented_test_id_prefixes_count(self):
        plan_dir = self.standard()
        edit(plan_dir / "03-p1.md", "UT-01, RT-01", "UT-01, RT-01, XT-05")
        self.assertEqual(self.codes(plan_dir), set(), "an undocumented prefix is not a test id")

    def test_verify_placeholder_waits_for_close_gate(self):
        plan_dir = self.lite()
        edit(plan_dir / "PLAN.md", "1. Run the app and add a recipe; it appears in the list.", plan_lint.LITE_VERIFY_PLACEHOLDER)
        self.assertEqual(self.codes(plan_dir), set())
        mark_reviewed(plan_dir, "PLAN.md")
        self.assertEqual(self.codes(plan_dir, "execute"), set())
        edit(plan_dir / "PLAN.md", "status: reconciled ", "status: closed ")
        self.assertEqual(self.codes(plan_dir, "close"), {"E-PLACEHOLDER", "E-CLOSE"})

    def test_close_gate_needs_a_numbered_or_ticked_step(self):
        plan_dir = self.standard()
        mark_reviewed(plan_dir)
        edit(plan_dir / "00-context.md", "status: reconciled ", "status: closed ")
        for body in ("Open the app and look around.\n", "- [ ] add a recipe\n"):
            (plan_dir / "verify.md").write_text(body, encoding="utf-8")
            self.assertEqual(self.codes(plan_dir, "close"), {"E-CLOSE"}, body)
        for body in ("1. add a recipe; it shows\n", "- [x] add a recipe; it shows\n"):
            (plan_dir / "verify.md").write_text(body, encoding="utf-8")
            self.assertEqual(self.codes(plan_dir, "close"), set(), body)

    def test_close_gate_rejects_todo(self):
        plan_dir = self.lite()
        mark_reviewed(plan_dir, "PLAN.md")
        edit(plan_dir / "PLAN.md", "status: reconciled ", "status: closed ")
        edit(plan_dir / "PLAN.md", "1. Run the app and add a recipe; it appears in the list.", "1. TODO write the steps")
        result = run_lint(str(plan_dir), "--gate", "close")
        self.assertEqual(result.returncode, 1)
        self.assertIn("TODO", result.stdout)

    def test_templates_carry_the_intake_line(self):
        for name in ("PLAN-lite.md", "00-context.md"):
            text = (TEMPLATES / name).read_text(encoding="utf-8")
            execution = text.split("## Execution", 1)[1].split("```yaml", 1)[0]
            self.assertIn("intake: defaults-taken", execution, name)

    def test_custom_model_map(self):
        plan_dir = self.standard()
        edit(plan_dir / "00-context.md", "models: {strong: opus, standard: sonnet, cheap: haiku}",
             "models: {strong: big-model, standard: mid-model, cheap: small-model}")
        edit(plan_dir / "00-context.md", "phase: strong/medium", "phase: big-model/medium")
        edit(plan_dir / "00-context.md", "test: standard/medium", "test: mid-model/medium")
        edit(plan_dir / "00-context.md", "red_team: strong/high", "red_team: big-model/high")
        self.assertEqual(self.codes(plan_dir), set())
        edit(plan_dir / "00-context.md", "red_team: big-model/high", "red_team: mid-model/high")
        self.assertEqual(self.codes(plan_dir), {"E-FLOOR"})
        edit(plan_dir / "00-context.md", "red_team: mid-model/high", "red_team: opus/high")
        self.assertEqual(self.codes(plan_dir), {"E-MODEL"}, "a model outside the plan's map is unknown")

    def test_default_model_names_are_accepted(self):
        plan_dir = self.standard()
        edit(plan_dir / "00-context.md", "red_team: strong/high", "red_team: opus/high")
        self.assertEqual(self.codes(plan_dir), set())

    def test_red_team_floor_rejects_low_effort(self):
        plan_dir = self.standard()
        edit(plan_dir / "00-context.md", "red_team: strong/high", "red_team: strong/low")
        self.assertEqual(self.codes(plan_dir), {"E-FLOOR"})

    def test_all_uses_plans_dir(self):
        self.standard("alpha")
        self.lite("beta")
        env = dict(os.environ, PLANS_DIR=str(self.tmp))
        result = run_lint("--all", env=env)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(result.stdout.splitlines(), ["alpha\tstandard\tdraft", "beta\tlite\tdraft"])

    def test_default_plans_dir(self):
        env = {k: v for k, v in os.environ.items() if k != "PLANS_DIR"}
        with unittest.mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(plan_lint.plans_root(), Path("~/plans").expanduser())

    def test_all_reports_missing_plans_dir(self):
        env = dict(os.environ, PLANS_DIR=str(self.tmp / "nowhere"))
        result = run_lint("--all", env=env)
        self.assertEqual(result.returncode, 2)
        self.assertIn("plans folder not found", result.stdout)

    def test_missing_pyyaml_gives_clear_message(self):
        hide_yaml = (
            "import runpy, sys; sys.modules['yaml'] = None; "
            f"sys.argv = ['plan_lint.py', '--self-test']; runpy.run_path({str(LINT_PATH)!r}, run_name='__main__')"
        )
        result = subprocess.run([sys.executable, "-c", hide_yaml], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("PyYAML is not installed", result.stdout)
        self.assertIn("venv", result.stdout, "advice must work where pip is refused (externally managed Python)")
        self.assertIn("python3-yaml", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_self_test_passes(self):
        result = run_lint("--self-test")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.splitlines()[-1], "plan-lint self-test: PASS")

    def test_bad_usage_exits_2(self):
        self.assertEqual(run_lint(str(self.tmp / "missing")).returncode, 2)
        self.assertEqual(run_lint(str(self.tmp), "--gate", "ship").returncode, 2)


def read_front_matter(path):
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---", 4)
    return yaml.safe_load(text[4:end]) if end != -1 else None


def shipped_text_files():
    roots = [SKILLS, AGENTS, REPO / "examples"]
    files = [p for root in roots if root.is_dir() for p in root.rglob("*") if p.is_file()]
    files += [p for p in (REPO / "README.md",) if p.is_file()]
    return [p for p in files if "__pycache__" not in p.parts]


MD_LINK_RE = re.compile(r"\]\(([^)\s]+)\)")
SKILL_PATH_RE = re.compile(r"`((?:scripts|templates)/[\w./-]+)`")
NAMED_SKILL_RE = re.compile(r"`([a-z][a-z0-9-]+)` (skill|agent)\b")
MACHINE_PATH_RE = re.compile(r"/Users/[A-Za-z]|/home/[a-z]|[A-Za-z]:\\Users\\")


def skill_root(path):
    if SKILLS in path.parents:
        return SKILLS / path.relative_to(SKILLS).parts[0]
    return None


class ShippedFiles(unittest.TestCase):
    def test_skills_have_valid_front_matter(self):
        skill_dirs = [d for d in SKILLS.iterdir() if d.is_dir()]
        self.assertTrue({"dev-plan", "plan-red-team"} <= {d.name for d in skill_dirs})
        for skill_dir in skill_dirs:
            with self.subTest(skill=skill_dir.name):
                front = read_front_matter(skill_dir / "SKILL.md")
                self.assertIsInstance(front, dict, "SKILL.md needs --- front matter ---")
                self.assertEqual(front.get("name"), skill_dir.name)
                self.assertIsInstance(front.get("description"), str)
                self.assertGreater(len(front["description"].strip()), 40)

    def test_agents_have_valid_front_matter(self):
        agent_files = sorted(AGENTS.glob("*.md"))
        self.assertIn("prior-art.md", [p.name for p in agent_files])
        for agent in agent_files:
            with self.subTest(agent=agent.name):
                front = read_front_matter(agent)
                self.assertIsInstance(front, dict)
                self.assertEqual(front.get("name"), agent.stem)
                self.assertIsInstance(front.get("description"), str)
                self.assertTrue(str(front.get("tools") or "").strip(), "agent needs a tools line")

    def test_markdown_links_resolve(self):
        for path in shipped_text_files():
            for target in MD_LINK_RE.findall(path.read_text(encoding="utf-8")):
                if re.match(r"(https?:|mailto:|#)", target):
                    continue
                with self.subTest(file=str(path.relative_to(REPO)), link=target):
                    self.assertTrue((path.parent / target.split("#")[0]).exists())

    def test_skill_relative_paths_resolve(self):
        for path in shipped_text_files():
            root = skill_root(path)
            if root is None:
                continue
            for target in SKILL_PATH_RE.findall(path.read_text(encoding="utf-8")):
                with self.subTest(file=str(path.relative_to(REPO)), path=target):
                    self.assertTrue((root / target).exists())

    def test_named_skills_and_agents_are_shipped(self):
        for path in shipped_text_files():
            for name, kind in NAMED_SKILL_RE.findall(path.read_text(encoding="utf-8")):
                with self.subTest(file=str(path.relative_to(REPO)), name=name):
                    target = SKILLS / name / "SKILL.md" if kind == "skill" else AGENTS / f"{name}.md"
                    self.assertTrue(target.is_file(), f"`{name}` {kind} is referenced but not shipped")

    def test_no_machine_specific_paths(self):
        for path in shipped_text_files():
            with self.subTest(file=str(path.relative_to(REPO))):
                self.assertIsNone(MACHINE_PATH_RE.search(path.read_text(encoding="utf-8")))

    def test_manifests_name_the_plugin(self):
        plugin = json.loads((REPO / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        market = json.loads((REPO / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual(plugin["name"], "plan-to-prod")
        self.assertRegex(plugin["version"], r"^\d+\.\d+\.\d+$")
        self.assertNotIn("types", plugin)
        self.assertEqual([p["name"] for p in market["plugins"]], [plugin["name"]])
        self.assertIn(f"/plugin install {plugin['name']}@", (REPO / "README.md").read_text(encoding="utf-8"))


class ReleaseGateConfig(unittest.TestCase):
    TEMPLATE = SKILLS / "release-gate" / "templates" / "release-gate.md"

    def fields(self):
        found = {}
        for line in self.TEMPLATE.read_text(encoding="utf-8").splitlines():
            match = re.match(r"^- ([a-z0-9_]+):(.*)$", line)
            if match:
                found[match.group(1)] = match.group(2).strip()
        return found

    def test_unedited_template_has_blank_required_fields(self):
        fields = self.fields()
        for name in ("integration_branch", "production_branch", "build", "unit"):
            with self.subTest(field=name):
                self.assertIn(name, fields)
                self.assertEqual(fields[name], "", "a required field must ship blank so an unedited copy fails step 0")

    def test_template_stage_fields_ship_blank(self):
        fields = self.fields()
        stages = ("install", "typecheck", "lint", "integration", "e2e", "settings", "feature_flags",
                  "migrations", "secrets", "url", "checks", "log_sources")
        for name in stages:
            with self.subTest(field=name):
                self.assertEqual(fields.get(name), "", "a stage must not look configured in an unedited copy")


class ExamplePlans(unittest.TestCase):
    def test_examples_lint_clean(self):
        plan_dirs = sorted(p for p in (REPO / "examples").iterdir() if p.is_dir())
        self.assertTrue(plan_dirs, "examples/ should hold at least one plan")
        for plan_dir in plan_dirs:
            gates = ["draft", "execute"] if (plan_dir / "red_team.yaml").is_file() else ["draft"]
            for gate in gates:
                with self.subTest(plan=plan_dir.name, gate=gate):
                    result = run_lint(str(plan_dir), "--gate", gate)
                    self.assertEqual(result.returncode, 0, result.stdout)
                    self.assertNotIn("WARN", result.stdout)

    def test_example_breaks_when_review_is_reopened(self):
        plan_dir = Path(tempfile.mkdtemp()) / "example"
        self.addCleanup(shutil.rmtree, plan_dir.parent)
        shutil.copytree(REPO / "examples" / "recipe-box-tags", plan_dir)
        edit(plan_dir / "red_team.yaml", "open_criticals: 0", "open_criticals: 1")
        self.assertEqual(run_lint(str(plan_dir), "--gate", "execute").returncode, 1)


if __name__ == "__main__":
    unittest.main()
