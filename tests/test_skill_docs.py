"""The optional /grill-me step, the PV- money-verification step, and the files that ship them.

Run from the repo root: python3 -m unittest discover -s tests
"""
import importlib.util
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
SKILLS = REPO / "skills"
DEV_PLAN = SKILLS / "dev-plan"
LINT_PATH = DEV_PLAN / "scripts" / "plan_lint.py"
GRILL_ME = SKILLS / "grill-me" / "SKILL.md"
PSTACK_URL = "https://github.com/cursor/plugins"

spec = importlib.util.spec_from_file_location("plan_lint", LINT_PATH)
plan_lint = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plan_lint)


def read(path):
    return path.read_text(encoding="utf-8")


def edit(path, old, new):
    text = read(path)
    assert old in text, f"fixture drifted: {old!r} not in {path.name}"
    path.write_text(text.replace(old, new), encoding="utf-8")


class DevPlanNamesTheNewSteps(unittest.TestCase):
    def test_skill_offers_grill_me_before_the_owner_questions(self):
        text = read(DEV_PLAN / "SKILL.md")
        self.assertIn("`/grill-me`", text)
        self.assertIn("`/plan-to-prod:grill-me`", text)

    def test_skill_lists_the_pv_prefix(self):
        self.assertRegex(read(DEV_PLAN / "SKILL.md"), r"VS-, PV-\)")

    def test_test_strategy_describes_money_verification(self):
        text = read(DEV_PLAN / "test-strategy.md")
        self.assertIn("**Money verification (PV-).**", text)
        for phrase in ("riskiest invariant", "property-based", "rerunnable"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text.lower())

    def test_red_team_flags_a_money_plan_without_a_pv_row(self):
        self.assertIn("**Money plan with no `PV-` row:**", read(SKILLS / "plan-red-team" / "SKILL.md"))

    def test_plan_template_has_a_slot_for_money_verification(self):
        self.assertIn("money verification (PV-", read(DEV_PLAN / "templates" / "02-test-strategy.md"))


class PlanLintKnowsPv(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.plan_dir = self.tmp / "plan"
        plan_lint.build_standard_plan(self.plan_dir)

    def codes(self):
        return plan_lint.lint(self.plan_dir, "draft")[0].codes()

    def test_pv_is_a_test_id(self):
        self.assertIsNotNone(plan_lint.TEST_ID_RE.fullmatch("PV-01"))
        self.assertEqual(plan_lint.TEST_ID_DEF_RE.findall("| PV-01 | totals add up |"), ["PV-01"])

    def test_defined_and_cited_pv_id_passes(self):
        edit(
            self.plan_dir / "02-test-strategy.md",
            "## Other test types",
            "## Money verification\n| Id | Invariant | Property test | Rerunnable check | Test file | Phase |\n"
            "| --- | --- | --- | --- | --- | --- |\n| PV-01 | | | | | P1 |\n\n## Other test types",
        )
        edit(self.plan_dir / "03-p1.md", "UT-01, RT-01", "UT-01, RT-01, PV-01")
        self.assertEqual(self.codes(), set())

    def test_cited_but_undefined_pv_id_fails(self):
        edit(self.plan_dir / "03-p1.md", "UT-01, RT-01", "UT-01, RT-01, PV-09")
        self.assertEqual(self.codes(), {"E-TESTID"})


class GrillMeSkill(unittest.TestCase):
    def setUp(self):
        self.assertTrue(GRILL_ME.is_file(), "skills/grill-me/SKILL.md is not shipped")
        self.lines = read(GRILL_ME).splitlines()

    def closing_line(self):
        return self.lines.index("---", 1)

    def test_front_matter_parses(self):
        self.assertEqual(self.lines[0], "---")
        front = yaml.safe_load("\n".join(self.lines[1:self.closing_line()]))
        self.assertEqual(front.get("name"), "grill-me")
        self.assertIs(front.get("disable-model-invocation"), True)

    def test_license_and_pinned_source_follow_the_front_matter(self):
        after = "\n".join(self.lines[self.closing_line() + 1:self.closing_line() + 16])
        self.assertIn("MIT License", after)
        self.assertRegex(after, r"Source: https://github\.com/\S+/blob/8497ce4\S*/")


class Release(unittest.TestCase):
    def test_plugin_version_is_semver_and_past_0_1_0(self):
        plugin = json.loads(read(REPO / ".claude-plugin" / "plugin.json"))
        parts = tuple(int(x) for x in plugin["version"].split("."))
        self.assertEqual(len(parts), 3)
        self.assertGreaterEqual(parts, (0, 2, 0))

    def test_readme_mentions_both_steps(self):
        readme = read(REPO / "README.md")
        self.assertIn("grill-me", readme)
        self.assertIn("PV-", readme)

    def test_money_step_credits_pstack(self):
        text = read(DEV_PLAN / "test-strategy.md")
        self.assertIn("Lauren Tan's pstack", text)
        self.assertIn(PSTACK_URL, text)

    def test_readme_skill_count_matches_shipped_skills(self):
        count = sum(1 for d in SKILLS.iterdir() if (d / "SKILL.md").is_file())
        words = {3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight"}
        self.assertIn(count, words, "extend the count words")
        self.assertIn(f"bundles {words[count]} skills", read(REPO / "README.md"))


if __name__ == "__main__":
    unittest.main()
