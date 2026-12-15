#!/usr/bin/env python3
"""plan_lint.py — check a plan folder against the dev-plan rules.

  plan_lint.py <plan-dir> [--gate draft|execute|close]
  plan_lint.py --all [<plans-root>]     one line per plan folder: slug, tier, status
                                        (root defaults to $PLANS_DIR, else ~/plans)
  plan_lint.py --self-test              builds plans from ../templates and checks the checker

Exit 0 = pass (warnings allowed), 1 = errors, 2 = usage or missing dependency. The last line
printed is the verdict.
Needs Python 3.8+ and PyYAML. If `python3 -m pip install pyyaml` is refused because your Python is
"externally managed", install your OS package (for example `python3-yaml` on Debian or Ubuntu), or
use a virtual environment: `python3 -m venv .venv && .venv/bin/pip install pyyaml`, then run this
script with `.venv/bin/python`.
"""
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

try:
    import yaml
except ImportError:
    yaml = None

DEFAULT_MODELS = {"strong": "opus", "standard": "sonnet", "cheap": "haiku"}
ROLE_TIERS = ("strong", "standard", "cheap")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
TIERS = ("lite", "standard", "full")
STATUSES = ("draft", "reconciled", "executing", "merged", "closed", "shelved")
REVIEWED = ("reconciled", "executing", "merged", "closed")
MERGE_DEPTHS = ("feature-only", "to-plan-branch", "to-integration", "to-production")
ROLE_RE = re.compile(r"^([A-Za-z0-9._-]+)/([a-z]+)$")
TEST_ID = r"(?:UT|RT|IT|CT|E2E|VS|PV)-\d+[a-z]?"
TEST_ID_RE = re.compile(rf"\b{TEST_ID}\b")
# An id is DEFINED where it leads a table row, list item or heading, not where a table merely cites it.
TEST_ID_DEF_RE = re.compile(rf"^\s*(?:\|\s*|[-*#]+\s+)?[*`]*({TEST_ID})\b", re.MULTILINE)
NO_CODE_RE = re.compile(r"^\s*N/A\s*[—-]+\s*no code", re.IGNORECASE | re.MULTILINE)
NO_TESTS_RE = re.compile(r"^tests: none\s*[—-]+\s*\S", re.MULTILINE)
NUMBERED_RE = re.compile(r"^(\d\d)-.*\.md$")
DOC_SPEC_RE = re.compile(r"^\d\d-.*documentation.*\.md$", re.IGNORECASE)
PLACEHOLDER_RE = re.compile(r"<[^<>\n]{2,}>")
EMPTY_CELL_RE = re.compile(r"\|\s*\|")
TEMPLATES = Path(__file__).resolve().parent.parent / "templates"
VERIFY_STEP_RE = re.compile(r"^\s*(?:\d+[.)]|[-*]\s+\[[xX]\])\s+\S", re.MULTILINE)
TODO_RE = re.compile(r"\bTODO\b")
PYYAML_HELP = (
    "plan-lint: PyYAML is not installed. Install it with `python3 -m pip install pyyaml`. If pip says "
    "your Python is externally managed, install your OS package instead (for example `python3-yaml` on "
    "Debian or Ubuntu), or use a virtual environment: `python3 -m venv .venv && .venv/bin/pip install "
    "pyyaml`, then run this script with `.venv/bin/python`."
)
VERIFY_FILE = "verify.md"
LITE_VERIFY_PLACEHOLDER = "<At close: numbered steps (1. 2. 3.) that show each change working. Left as is until then.>"
CONTEXT_MAX_LINES = 150
CHARTER_MAX_LINES = 25
LITE_MAX_PHASES = 2
MAX_PLACEHOLDER_REPORTS = 5


class Report:
    def __init__(self):
        self.errors, self.warnings = [], []

    def error(self, code, msg):
        self.errors.append((code, msg))

    def warn(self, code, msg):
        self.warnings.append((code, msg))

    def codes(self):
        return {c for c, _ in self.errors}


def front_matter(text):
    """(mapping, problem). No front matter at all is ({}, None)."""
    if not text.startswith("---\n"):
        return {}, None
    end = text.find("\n---", 4)
    if end == -1:
        return {}, "front matter is opened with --- but never closed"
    try:
        data = yaml.safe_load(text[4:end])
    except yaml.YAMLError as exc:
        return {}, f"front matter is not valid yaml: {str(exc).splitlines()[0]}"
    if not isinstance(data, dict):
        return {}, "front matter is not a key: value mapping"
    return data, None


def yaml_block(text, key):
    """The first fenced yaml block whose top-level mapping has `key`; (value, problem)."""
    problem = None
    for body in re.findall(r"```yaml\n(.*?)```", text, re.DOTALL):
        if not re.search(rf"^{key}:", body, re.MULTILINE):
            continue
        try:
            data = yaml.safe_load(body)
        except yaml.YAMLError as exc:
            problem = f"`{key}` block is not valid yaml: {str(exc).splitlines()[0]}"
            continue
        if isinstance(data, dict) and key in data:
            return data[key], None
    return None, problem or f"no fenced yaml block with a top-level `{key}:` key"


def section(text, heading):
    """Body of a `## heading` section, or None."""
    match = re.search(rf"^## {re.escape(heading)}[^\n]*\n(.*?)(?=^## |\Z)", text, re.DOTALL | re.MULTILINE)
    return match.group(1) if match else None


def is_filled(body):
    return bool(body and body.strip() and not PLACEHOLDER_RE.fullmatch(body.strip()))


def template_sentinels():
    """Template lines a filled plan must not still contain: placeholders and empty table cells."""
    lines = set()
    for path in TEMPLATES.glob("*.md"):
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if PLACEHOLDER_RE.search(stripped) or EMPTY_CELL_RE.search(stripped):
                lines.add(stripped)
    return lines


def section_lines(lines, heading):
    """1-based line numbers inside a `## heading` section, heading line included."""
    inside, numbers = False, set()
    for n, line in enumerate(lines, 1):
        if line.startswith("## "):
            inside = line[3:].strip().startswith(heading)
        if inside:
            numbers.add(n)
    return numbers


def check_placeholders(rep, paths, skip_section=None):
    """skip_section: a `## heading` whose template lines are allowed to stay unfilled at this gate."""
    sentinels = template_sentinels()
    for path in paths:
        lines = path.read_text(encoding="utf-8").splitlines()
        skipped = section_lines(lines, skip_section) if skip_section else set()
        hits = [n for n, line in enumerate(lines, 1) if line.strip() in sentinels and n not in skipped]
        for n in hits[:MAX_PLACEHOLDER_REPORTS]:
            rep.error("E-PLACEHOLDER", f"{path.name}:{n} is an unfilled template line")
        if len(hits) > MAX_PLACEHOLDER_REPORTS:
            rep.error("E-PLACEHOLDER", f"{path.name}: {len(hits) - MAX_PLACEHOLDER_REPORTS} more unfilled template lines")


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def model_map(rep, execution):
    """role tier -> model name. The plan may override any tier with its own `models:` mapping."""
    models = dict(DEFAULT_MODELS)
    custom = execution.get("models")
    if custom is None:
        return models
    if not isinstance(custom, dict) or not all(
        tier in ROLE_TIERS and isinstance(name, str) and name and "<" not in name for tier, name in custom.items()
    ):
        rep.error("E-MODEL", f"execution.models must map some of {ROLE_TIERS} to model names")
        return models
    models.update(custom)
    return models


def role_tier(value, models):
    """(tier, effort) for a `<tier-or-model>/<effort>` value, or None if it names nothing known."""
    match = ROLE_RE.match(str(value or ""))
    if not match or match.group(2) not in EFFORTS:
        return None
    name, effort = match.groups()
    if name in ROLE_TIERS:
        return name, effort
    for tier, model in models.items():
        if model == name:
            return tier, effort
    return None


def check_role(rep, where, value, models):
    resolved = role_tier(value, models)
    if resolved is None:
        names = "|".join(list(ROLE_TIERS) + sorted(set(models.values())))
        rep.error("E-MODEL", f"{where} must be <{names}>/<{'|'.join(EFFORTS)}>, got {value!r}")
    return resolved


def check_execution(rep, execution, tier):
    if not isinstance(execution, dict):
        rep.error("E-EXEC", "execution block is not a mapping")
        return
    if execution.get("autonomy") not in ("stop-at-each-phase", "autonomous"):
        rep.error("E-EXEC", "execution.autonomy must be stop-at-each-phase or autonomous")
    models = model_map(rep, execution)
    if "orchestrator" in execution:
        check_role(rep, "execution.orchestrator", execution["orchestrator"], models)

    phases = execution.get("phase_models")
    if not isinstance(phases, dict) or not phases:
        rep.error("E-EXEC", "execution.phase_models needs one row per phase")
        phases = {}
    if tier == "lite" and len(phases) > LITE_MAX_PHASES:
        rep.error("E-TIER", f"lite allows at most {LITE_MAX_PHASES} phases; this plan has {len(phases)}: promote it")

    total = 0.0
    for name, row in phases.items():
        where = f"phase_models.{name}"
        if not isinstance(row, dict):
            rep.error("E-EXEC", f"{where} is not a mapping")
            continue
        check_role(rep, f"{where}.phase", row.get("phase"), models)
        check_role(rep, f"{where}.test", row.get("test"), models)
        red_team = check_role(rep, f"{where}.red_team", row.get("red_team"), models)
        if red_team and (red_team[0] != "strong" or red_team[1] == "low"):
            rep.error("E-FLOOR", f"{where}.red_team {row['red_team']} is below the floor: the strong model at medium effort or more")
        if "est_pct" in row:
            if not is_number(row["est_pct"]) or row["est_pct"] <= 0:
                rep.error("E-BUDGET", f"{where}.est_pct must be a number above 0, or left out")
            else:
                total += row["est_pct"]
        reason = row.get("reason")
        if not isinstance(reason, str) or not reason.strip() or "<" in reason or reason.strip() == "...":
            rep.error("E-EXEC", f"{where}.reason must say why these roles")

    budget = execution.get("budget")
    if budget is None:
        return
    if not isinstance(budget, dict) or not is_number(budget.get("plan_pct")) or budget["plan_pct"] <= 0:
        rep.error("E-BUDGET", "execution.budget.plan_pct must be a number above 0 (or leave budget out)")
        return
    if total > budget["plan_pct"]:
        rep.error("E-BUDGET", f"phase est_pct sum ({total:g}) exceeds budget.plan_pct ({budget['plan_pct']:g})")
    if "stop_pct" in budget and (not is_number(budget["stop_pct"]) or not 1 <= budget["stop_pct"] <= 100):
        rep.error("E-BUDGET", "execution.budget.stop_pct must be between 1 and 100")


def check_merge_policy(rep, text):
    policy, problem = yaml_block(text, "merge_policy")
    if policy is None:
        rep.error("E-MERGE", problem)
        return
    if not isinstance(policy, dict) or policy.get("depth") not in MERGE_DEPTHS:
        rep.error("E-MERGE", f"merge_policy.depth must be one of {', '.join(MERGE_DEPTHS)}")


def check_charter(rep, text):
    body = section(text, "Charter")
    if body is None:
        rep.error("E-CHARTER", "no `## Charter` section")
        return
    lines = [line for line in body.splitlines() if line.strip()]
    for field in ("Goal", "Non-goals", "Boundaries", "Invariants", "Done when"):
        if f"**{field}:**" not in body:
            rep.error("E-CHARTER", f"Charter is missing **{field}:**")
    if len(lines) > CHARTER_MAX_LINES:
        rep.warn("W-CHARTER", f"Charter is {len(lines)} lines; keep it to {CHARTER_MAX_LINES} so it fits every brief")


def check_open_questions(rep, text):
    for match in re.finditer(r"^### (OQ-\d+[^\n]*)\n(.*?)(?=^### |^## |\Z)", text, re.DOTALL | re.MULTILINE):
        if "Recommendation:" not in match.group(2):
            rep.error("E-OQ", f"{match.group(1).strip()} has no Recommendation: line")


def check_test_ids_numbered(rep, plan_dir, specs):
    strategy_path = plan_dir / "02-test-strategy.md"
    if not strategy_path.is_file():
        return
    strategy = strategy_path.read_text(encoding="utf-8")
    if NO_CODE_RE.search(strategy):
        return
    defined = set(TEST_ID_DEF_RE.findall(strategy))
    if not defined:
        rep.error("E-TESTID", "02-test-strategy.md defines no test ids (or say `N/A — no code: <why>`)")
        return
    referenced = set()
    for spec in specs:
        text = spec.read_text(encoding="utf-8")
        ids = set(TEST_ID_RE.findall(text))
        if not ids and not NO_TESTS_RE.search(text):
            rep.error("E-TESTID", f"{spec.name} names no exit test ids (or write `tests: none — <reason>` on its own line)")
        referenced |= ids
    for test_id in sorted(referenced - defined):
        rep.error("E-TESTID", f"{test_id} is used in a phase spec but not defined in 02-test-strategy.md")
    if specs:
        for test_id in sorted(defined - referenced):
            rep.error("E-TESTID", f"{test_id} is defined in 02-test-strategy.md but no phase spec owns it")


def check_test_ids_lite(rep, text):
    tests = section(text, "Tests") or ""
    if NO_CODE_RE.search(tests):
        return
    defined = set(TEST_ID_DEF_RE.findall(tests))
    if not defined:
        rep.error("E-TESTID", "`## Tests` defines no test ids (or say `N/A — no code: <why>`)")
    for test_id in sorted(set(TEST_ID_RE.findall(section(text, "Scope") or "")) - defined):
        rep.error("E-TESTID", f"{test_id} is used in `## Scope` but not defined in `## Tests`")


def finding_id(item):
    if isinstance(item, dict):
        return str(item.get("id") or "").strip()
    return str(item).split(":")[0].split()[0].strip() if str(item).strip() else ""


def check_red_team(rep, plan_dir, front_status, gate):
    path = plan_dir / "red_team.yaml"
    needs_review = gate in ("execute", "close") or front_status in REVIEWED
    if not path.is_file():
        if needs_review:
            rep.error("E-REDTEAM", "red_team.yaml is missing: run the plan-red-team skill")
        return
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError:
        data = None
    if not isinstance(data, dict) or "status" not in data:
        rep.error("E-REDTEAM", "red_team.yaml needs a top-level `status:` key (copy templates/red_team.yaml)")
        return
    status = data["status"]
    if status not in ("pending", "reconciled", "needs_user_input", "blocked", "skipped"):
        rep.error("E-REDTEAM", f"red_team.yaml status `{status}` is not a known value")
    if status == "skipped":
        if not str(data.get("skip_reason") or "").strip():
            rep.error("E-REDTEAM", "status: skipped requires a skip_reason")
        approver = str(data.get("approved_by") or "").strip()
        if not approver or "<" in approver:
            rep.error("E-REDTEAM", "status: skipped requires `approved_by:` naming the owner who agreed to skip the review")
        if data.get("open_criticals") != 0:
            rep.error("E-REDTEAM", "status: skipped requires open_criticals: 0")
        return
    if needs_review and status != "reconciled":
        rep.error("E-REDTEAM", f"red-team status is `{status}`; execution needs reconciled (or skipped with a reason)")
    if status != "reconciled":
        return

    # A reconciled review must account for every critical it raised; zeroing the count is not enough.
    review = data.get("red_team_review") if isinstance(data.get("red_team_review"), dict) else {}
    recon = data.get("reconciliation") if isinstance(data.get("reconciliation"), dict) else {}
    criticals = [finding_id(item) for item in review.get("critical") or []]
    if any(not cid for cid in criticals):
        rep.error("E-REDTEAM", "every critical finding needs an id")
    accepted = {finding_id(i) for i in recon.get("accepted") or []}
    escalated = {finding_id(i) for i in recon.get("escalated") or []}
    dismissed = {finding_id(i): i for i in recon.get("dismissed_by_author") or []}
    for cid in filter(None, criticals):
        if cid in dismissed:
            item = dismissed[cid]
            if not (isinstance(item, dict) and str(item.get("ruling") or "").strip()):
                rep.error("E-REDTEAM", f"critical {cid} was dismissed without a `ruling:` from an independent decision agent")
        elif cid in escalated:
            rep.error("E-REDTEAM", f"critical {cid} is escalated, so it is still open: status cannot be reconciled")
        elif cid not in accepted:
            rep.error("E-REDTEAM", f"critical {cid} has no entry under reconciliation (accepted, dismissed_by_author or escalated)")
    if data.get("open_criticals") != 0:
        rep.error("E-REDTEAM", "status: reconciled requires open_criticals: 0")


def check_close(rep, plan_dir, text, status):
    if status != "closed":
        rep.error("E-CLOSE", "front matter status must be closed")
    verify_file = plan_dir / VERIFY_FILE
    candidates = [("`## Verify`", section(text, "Verify"))]
    if verify_file.is_file():
        candidates.append((VERIFY_FILE, verify_file.read_text(encoding="utf-8")))
    filled = [(name, body) for name, body in candidates if is_filled(body)]
    if not filled:
        rep.error("E-CLOSE", f"close needs a filled `## Verify` section or a {VERIFY_FILE} checklist in the plan folder")
    for name, body in filled:
        if not VERIFY_STEP_RE.search(body):
            rep.error("E-CLOSE", f"{name} has no numbered (`1.`) or ticked (`- [x]`) step")
        if TODO_RE.search(body):
            rep.error("E-CLOSE", f"{name} still contains TODO")


def lint(plan_dir, gate="draft"):
    rep = Report()
    main = next((plan_dir / n for n in ("00-context.md", "PLAN.md") if (plan_dir / n).is_file()), None)
    if main is None:
        rep.error("E-FILE", "no 00-context.md or PLAN.md")
        return rep, None
    text = main.read_text(encoding="utf-8")
    front, problem = front_matter(text)
    if problem:
        rep.error("E-FRONT", problem)
    if front.get("schema") != 1 or isinstance(front.get("schema"), bool):
        rep.error("E-FRONT", f"front matter `schema` must be the number 1 (copy it from the templates), got {front.get('schema')!r}")

    tier, status = front.get("tier"), front.get("status")
    if tier not in TIERS:
        rep.error("E-FRONT", f"front matter tier must be one of {TIERS}")
    if status not in STATUSES:
        rep.error("E-FRONT", f"front matter status must be one of {STATUSES}")
    for key in ("plan", "repos", "created"):
        if not front.get(key) or "<" in str(front[key]):
            rep.error("E-FRONT", f"front matter `{key}` is missing or still a placeholder")
    if tier == "lite" and main.name != "PLAN.md":
        rep.error("E-TIER", "a lite plan is one PLAN.md; this folder has 00-context.md")
    if tier in ("standard", "full") and main.name != "00-context.md":
        rep.error("E-TIER", f"a {tier} plan needs the numbered files, not a lone PLAN.md")

    numbered = sorted(p for p in plan_dir.iterdir() if p.is_file() and NUMBERED_RE.match(p.name))
    specs = [p for p in numbered if int(p.name[:2]) >= 3 and not DOC_SPEC_RE.match(p.name)]
    if tier in ("standard", "full"):
        for name in ("prior-art.md", "01-inventory.md", "02-test-strategy.md"):
            if not (plan_dir / name).is_file() or not (plan_dir / name).read_text(encoding="utf-8").strip():
                rep.error("E-FILE", f"{name} is missing or empty")
        if not specs:
            rep.error("E-FILE", "no phase spec (03-*.md onward)")
        if not any(DOC_SPEC_RE.match(p.name) for p in numbered):
            rep.error("E-FILE", "no documentation spec (last numbered file, e.g. 05-documentation.md)")
        if len(text.splitlines()) > CONTEXT_MAX_LINES:
            rep.warn("W-CONTEXT", f"00-context.md is {len(text.splitlines())} lines; move logs and decisions to sessions/ (≤ {CONTEXT_MAX_LINES})")
        check_test_ids_numbered(rep, plan_dir, specs)
        check_placeholders(rep, [p for p in [main, plan_dir / "01-inventory.md", plan_dir / "02-test-strategy.md", *specs] if p.is_file()])
    elif tier == "lite":
        for heading in ("Prior art", "Scope", "Tests", "Rollout", "Documentation"):
            if not (section(text, heading) or "").strip():
                rep.error("E-FILE", f"PLAN.md has no `## {heading}` section")
        check_test_ids_lite(rep, text)
        check_placeholders(rep, [main], skip_section=None if gate == "close" else "Verify")

    check_charter(rep, text)
    check_merge_policy(rep, text)
    check_open_questions(rep, text)
    execution, problem = yaml_block(text, "execution")
    if execution is None:
        rep.error("E-EXEC", problem)
    else:
        check_execution(rep, execution, tier)
    check_red_team(rep, plan_dir, status, gate)

    if gate in ("execute", "close") and status not in REVIEWED:
        rep.error("E-STATUS", f"front matter status is `{status}`; set it to reconciled once the review is")
    if gate == "close":
        check_close(rep, plan_dir, text, status)
    return rep, {"tier": tier, "status": status}


def run(plan_dir, gate):
    rep, info = lint(plan_dir, gate)
    for code, msg in rep.errors:
        print(f"ERROR {code} {msg}")
    for code, msg in rep.warnings:
        print(f"WARN  {code} {msg}")
    verdict = "FAIL" if rep.errors else "PASS"
    detail = f"tier={info['tier']} status={info['status']} " if info else ""
    print(f"plan-lint: {verdict} gate={gate} {detail}({len(rep.errors)} errors, {len(rep.warnings)} warnings) {plan_dir.name}")
    return 1 if rep.errors else 0


def plans_root(argv_root=None):
    if argv_root:
        return Path(argv_root).expanduser()
    return Path(os.environ.get("PLANS_DIR") or "~/plans").expanduser()


def list_all(root):
    if not root.is_dir():
        print(f"plan-lint: plans folder not found: {root}")
        return 2
    for plan_dir in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")):
        main = next((plan_dir / n for n in ("00-context.md", "PLAN.md") if (plan_dir / n).is_file()), None)
        front = front_matter(main.read_text(encoding="utf-8"))[0] if main else {}
        print(f"{plan_dir.name}\t{front.get('tier', '-')}\t{front.get('status', '-')}")
    return 0


def fill_template(text):
    """A template with every placeholder replaced by plausible values, as a filled-in plan would be."""
    for old, new in (
        ("<kebab-slug>", "demo"), ("<repo>", "demo-repo"), ("<YYYY-MM-DD>", "2000-01-01"),
        ('reason: "<why these roles>"', 'reason: "medium change, single repo"'),
        ('reason: "<why>"', 'reason: "small fix"'),
        ("<Ids from `02-test-strategy.md` that must be green: UT-.., RT-..>", "UT-01, RT-01"),
        (LITE_VERIFY_PLACEHOLDER, "1. Run the app and add a recipe; it appears in the list."),
        ("| UT-01 | | | | | P1 |", "| UT-01 | a.py:f | pure | 1 → 2 | t.py | P1 |"),
        ("| RT-01 | | | | | P1 |", "| RT-01 | list order | new sort key | golden.json | t.py | P1 |"),
    ):
        text = text.replace(old, new)
    while PLACEHOLDER_RE.search(text):
        text = PLACEHOLDER_RE.sub("x", text)
    return text


def build_standard_plan(root):
    """A standard-tier plan folder built from the shipped templates, filled in."""
    root.mkdir(parents=True)
    for name in ("00-context.md", "01-inventory.md", "02-test-strategy.md"):
        (root / name).write_text(fill_template((TEMPLATES / name).read_text(encoding="utf-8")), encoding="utf-8")
    (root / "prior-art.md").write_text("NONE found; coverage listed.\n", encoding="utf-8")
    (root / "03-p1.md").write_text(fill_template((TEMPLATES / "phase-spec.md").read_text(encoding="utf-8")), encoding="utf-8")
    (root / "04-documentation.md").write_text("None needed: internal change.\n", encoding="utf-8")


def build_lite_plan(root):
    root.mkdir(parents=True)
    (root / "PLAN.md").write_text(fill_template((TEMPLATES / "PLAN-lite.md").read_text(encoding="utf-8")), encoding="utf-8")


def self_test():
    def codes(root, gate="draft"):
        return lint(root, gate)[0].codes()

    def edit(path, old, new):
        text = path.read_text(encoding="utf-8")
        assert old in text, f"self-test fixture drifted: {old!r} not in {path.name}"
        path.write_text(text.replace(old, new), encoding="utf-8")

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)

        good = tmp / "good"
        build_standard_plan(good)
        rep, info = lint(good)
        assert not rep.errors, f"filled standard templates should pass: {rep.errors}"
        assert info == {"tier": "standard", "status": "draft"}

        raw = tmp / "raw"
        raw.mkdir()
        shutil.copy(TEMPLATES / "00-context.md", raw / "00-context.md")
        assert {"E-FRONT", "E-FILE", "E-EXEC", "E-PLACEHOLDER"} <= codes(raw), "unfilled template must fail"

        cases = {
            "E-FILE": lambda d: (d / "prior-art.md").unlink(),
            "E-MODEL": lambda d: edit(d / "00-context.md", "phase: strong/medium", "phase: strong"),
            "E-FLOOR": lambda d: edit(d / "00-context.md", "red_team: strong/high", "red_team: standard/high"),
            "E-BUDGET": lambda d: edit(d / "00-context.md", "  prior_art:", "  budget: {plan_pct: 0}\n  prior_art:"),
            "E-TESTID": lambda d: edit(d / "03-p1.md", "UT-01, RT-01", "UT-01, RT-09"),
            "E-CHARTER": lambda d: edit(d / "00-context.md", "## Charter", "## Chartr"),
            "E-OQ": lambda d: edit(d / "00-context.md", "**Recommendation:**", "**Thoughts:**"),
            "E-MERGE": lambda d: edit(d / "00-context.md", "depth: feature-only", "depth: yolo"),
            "E-EXEC": lambda d: edit(d / "00-context.md", "autonomy: stop-at-each-phase", "autonomy: sometimes"),
            "E-FRONT": lambda d: edit(d / "00-context.md", "schema: 1", 'schema: "1"'),
            "E-PLACEHOLDER": lambda d: shutil.copy(TEMPLATES / "01-inventory.md", d / "01-inventory.md"),
        }
        for code, mutate in cases.items():
            case_dir = tmp / f"case-{code}"
            build_standard_plan(case_dir)
            mutate(case_dir)
            found = codes(case_dir)
            assert found == {code}, f"mutation for {code} produced {found}"

        raw_spec = tmp / "raw-spec"
        build_standard_plan(raw_spec)
        shutil.copy(TEMPLATES / "phase-spec.md", raw_spec / "03-p1.md")
        assert {"E-PLACEHOLDER", "E-TESTID"} <= codes(raw_spec), "an unedited phase-spec copy must not pass"

        ids = tmp / "ids"
        build_standard_plan(ids)
        (ids / "05-docker-setup.md").write_text("# P2\nExit: E2E-01, IT-02\n", encoding="utf-8")
        assert codes(ids) == {"E-TESTID"}, "`doc` in a file name must not hide a phase spec, and E2E-/IT- ids count"
        edit(ids / "02-test-strategy.md", "## Other test types", "## Other test types\n- E2E-01 golden path\n- IT-02 saves to a temporary folder")
        assert not codes(ids), "ids defined as list items should be recognised"
        edit(ids / "02-test-strategy.md", "| P1 | UT-01, RT-01 |", "| P1 | UT-01, RT-01, IT-07 |")
        edit(ids / "03-p1.md", "UT-01, RT-01", "UT-01, RT-01, IT-07")
        assert codes(ids) == {"E-TESTID"}, "an id that only appears in the exit table is not defined"

        gated = tmp / "gated"
        build_standard_plan(gated)
        assert codes(gated, "execute") == {"E-REDTEAM", "E-STATUS"}, "unreviewed plan must not pass the execute gate"
        shutil.copy(TEMPLATES / "red_team.yaml", gated / "red_team.yaml")
        edit(gated / "red_team.yaml", "status: pending ", "status: reconciled ")
        edit(gated / "00-context.md", "status: draft ", "status: reconciled ")
        assert not codes(gated, "execute"), "reconciled plan with no criticals should pass the execute gate"
        edit(gated / "red_team.yaml", "  critical: []", "  critical:\n    - {id: C-1, finding: f}")
        assert codes(gated, "execute") == {"E-REDTEAM"}, "a critical with no disposition must block even at open_criticals: 0"
        edit(gated / "red_team.yaml", "  dismissed_by_author: []", "  dismissed_by_author:\n    - {id: C-1, reason: nah}")
        assert codes(gated, "execute") == {"E-REDTEAM"}, "the author alone cannot dismiss a critical"
        edit(gated / "red_team.yaml", "{id: C-1, reason: nah}",
             '{id: C-1, reason: nah, ruling: "second reviewer agreed the risk is covered by RT-01"}')
        assert not codes(gated, "execute"), "a critical dismissed with a recorded ruling passes"
        edit(gated / "red_team.yaml", "open_criticals: 0", "open_criticals: 1")
        assert codes(gated, "execute") == {"E-REDTEAM"}, "an open critical must block"
        edit(gated / "red_team.yaml", "open_criticals: 1", "open_criticals: 0")
        assert codes(gated, "close") == {"E-CLOSE"}, "close needs status closed and a verify checklist"
        edit(gated / "00-context.md", "status: reconciled ", "status: closed ")
        assert codes(gated, "close") == {"E-CLOSE"}, "close needs a verify checklist"
        (gated / VERIFY_FILE).write_text("Run the app and check it works.\n", encoding="utf-8")
        assert codes(gated, "close") == {"E-CLOSE"}, "a verify file with no numbered or ticked step must fail"
        (gated / VERIFY_FILE).write_text("1. TODO\n", encoding="utf-8")
        assert codes(gated, "close") == {"E-CLOSE"}, "a verify file still saying TODO must fail"
        (gated / VERIFY_FILE).write_text("- [x] run the app and add a recipe; it appears in the list\n", encoding="utf-8")
        assert not codes(gated, "close"), "closed + verify checklist passes"

        skipped = tmp / "skipped"
        build_standard_plan(skipped)
        shutil.copy(TEMPLATES / "red_team.yaml", skipped / "red_team.yaml")
        edit(skipped / "red_team.yaml", "status: pending ", "status: skipped ")
        edit(skipped / "red_team.yaml", 'skip_reason: ""', 'skip_reason: "one-line config change"')
        edit(skipped / "00-context.md", "status: draft ", "status: reconciled ")
        assert codes(skipped, "execute") == {"E-REDTEAM"}, "a skipped review with no approved_by must fail"
        edit(skipped / "red_team.yaml", 'approved_by: ""', 'approved_by: "the owner, in chat 2000-01-01"')
        assert not codes(skipped, "execute"), "a skipped review approved by the owner passes"
        edit(skipped / "red_team.yaml", "open_criticals: 0", "open_criticals: 1")
        assert codes(skipped, "execute") == {"E-REDTEAM"}, "a skipped review cannot carry an open critical"

        lite = tmp / "lite"
        build_lite_plan(lite)
        rep, info = lint(lite)
        assert not rep.errors and info["tier"] == "lite", f"filled lite template should pass: {rep.errors}"
        draft_verify = tmp / "draft-verify"
        build_lite_plan(draft_verify)
        edit(draft_verify / "PLAN.md", "1. Run the app and add a recipe; it appears in the list.", LITE_VERIFY_PLACEHOLDER)
        assert not codes(draft_verify), "an unfilled Verify section is allowed before the close gate"
        edit(draft_verify / "PLAN.md", "status: draft ", "status: closed ")
        shutil.copy(TEMPLATES / "red_team.yaml", draft_verify / "red_team.yaml")
        edit(draft_verify / "red_team.yaml", "status: pending ", "status: reconciled ")
        assert codes(draft_verify, "close") == {"E-PLACEHOLDER", "E-CLOSE"}, "the close gate checks Verify"
        extra = 'phase: strong/medium, test: cheap/low, red_team: strong/medium, reason: "x"}\n'
        edit(lite / "PLAN.md", "    P1: {phase", f"    P0: {{{extra}    P2: {{{extra}    P1: {{phase")
        assert codes(lite) == {"E-TIER"}, "a third phase must force promotion out of lite"

        bare = tmp / "bare"
        bare.mkdir()
        (bare / "PLAN.md").write_text("# A plan with no front matter\n", encoding="utf-8")
        assert "E-FRONT" in codes(bare), "a plan with no front matter fails"

    print("plan-lint self-test: PASS")
    return 0


def main(argv):
    if yaml is None:
        print(PYYAML_HELP)
        return 2
    if argv == ["--self-test"]:
        return self_test()
    if argv and argv[0] == "--all":
        return list_all(plans_root(argv[1] if len(argv) > 1 else None))
    gate = "draft"
    if "--gate" in argv:
        index = argv.index("--gate")
        if index + 1 >= len(argv) or argv[index + 1] not in ("draft", "execute", "close"):
            print(__doc__)
            return 2
        gate = argv[index + 1]
        argv = argv[:index] + argv[index + 2:]
    if len(argv) != 1 or not Path(argv[0]).expanduser().is_dir():
        print(__doc__)
        return 2
    return run(Path(argv[0]).expanduser(), gate)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
