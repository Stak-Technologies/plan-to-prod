---
name: dev-plan
description: >-
  Write a development plan for a feature or fix before any code is built: pick a size tier
  (lite, standard or full), fill the plan files from templates, give every phase tests and model
  roles, check the plan with plan_lint, then hand it to the plan-red-team skill. Use when you are
  asked to "write a plan", "plan out <feature>", "draft a plan for X", "add a phase to the plan",
  "what is this plan missing", "execute the plan", "start phase N" or "run the plan", and when starting or closing a plan and you need its rules.
  Do NOT use to review a finished draft (that is plan-red-team) or for a one-line fix that has no
  design choice in it.
---

# dev-plan: write a plan that can be built and tested

A plan is a small folder of markdown files that says what will change, how it will be tested, and
who builds, tests and reviews each part. It is sized to its risk, checked by a script, and reviewed
by an agent that did not write it before anyone writes code.

The whole flow, for orientation:

1. **Prior art.** Run the `prior-art` agent first. It looks for code that already solves the
   problem, so you generalize it instead of building a second copy.
2. **Plan.** This skill.
3. **Red-team.** The `plan-red-team` skill: a fresh agent attacks the plan; you reconcile.
4. **Execute** in short stages, with a different agent for building, testing and reviewing:
   [executing.md](executing.md).
5. **Release.** Plans can pile up on your integration branch. When you are ready to ship, after one
   plan or many, check that branch with the `release-gate` skill before it goes to production.

| Read this | When |
| --- | --- |
| [templates/](templates/) | Writing any plan file. Start from these files, not from memory |
| [test-strategy.md](test-strategy.md) | Writing `02-test-strategy.md` (or the `## Tests` section of a lite plan) |
| [executing.md](executing.md) | Running the plan: stages, handoffs, checking that work is really progressing |
| `scripts/plan_lint.py` | The checker. Its usage is at the top of the file |

## Where plans live

Plans live in `$PLANS_DIR/<kebab-slug>/`. If `PLANS_DIR` is not set, use `~/plans`. Keep plans
outside the code repository unless your team wants them reviewed there; either works with the
checker. Never put loose files at the plans root. Claude Code asks before writing outside the folder it was started in, so either add the plans folder as an allowed directory (`/add-dir`, or `permissions.additionalDirectories` in your settings) or set `PLANS_DIR` to a folder inside your repo; otherwise an autonomous run stops at the first permission prompt. If a write to the plans folder is refused, tell the owner which of those two fixes to use before going on, rather than quietly writing the plan somewhere else.

Run the checker from this skill's folder:

```bash
PLANS="${PLANS_DIR:-$HOME/plans}"
python3 scripts/plan_lint.py "$PLANS/<slug>"                  # draft gate
python3 scripts/plan_lint.py "$PLANS/<slug>" --gate execute   # before any code is written
python3 scripts/plan_lint.py "$PLANS/<slug>" --gate close     # before calling the plan done
python3 scripts/plan_lint.py --all                            # every plan: slug, tier, status
```

It needs Python 3.8+ and PyYAML: `python3 -m pip install pyyaml`. If pip refuses because your Python
is "externally managed", install the OS package (for example `python3-yaml` on Debian or Ubuntu), or
use a virtual environment: `python3 -m venv .venv && .venv/bin/pip install pyyaml`, then run the
checker with `.venv/bin/python` instead of `python3`.

## 1. Start

1. Run the `prior-art` agent with a plain description of what you want to build. Wait for its
   verdict. Its report becomes `prior-art.md` (or the `## Prior art` section of a lite plan).
   Do not scope anything until it returns: its answer often removes whole pieces of work. If the agent
   cannot be started, follow its instructions (`agents/prior-art.md` in this plugin) yourself, read-only,
   and say in the report that it was done by hand.
2. Pick the tier (below).
3. Ask the owner (the person or team accountable for the change) the few questions only they can answer: how far
   you may merge on your own, and whether to stop after each phase or run straight through. The
   templates carry the line `intake: defaults-taken` under `## Execution`, just above the yaml
   block. If the owner answered, change it to `intake: asked`. If they said "use defaults", already
   said, or did not answer, leave it and keep the template defaults (`stop-at-each-phase`,
   `feature-only`); never pick `autonomous` for an owner who was not asked. Before these questions
   the owner can type `/grill-me` (or `/plan-to-prod:grill-me`) to be interviewed about the idea first (optional, off by default;
   agents cannot invoke it).
4. Code changes go on one branch per repo made for this plan, cut from the integration branch (for example
   `plan/<kebab-slug>`), never directly on your main branch. The plan folder itself needs no branch
   when it lives outside the code repo.

## 2. Tier

| | `lite` | `standard` | `full` |
| --- | --- | --- | --- |
| Use when | at most 2 phases, one repo, none of the `full` triggers | everything else | any trigger: money, data integrity, security or permissions, a migration or backfill, more than one repo, 8 or more phases, a new screen your users will see |
| Plan files | one `PLAN.md` + `red_team.yaml` | the numbered set (§3) | the numbered set, plus mockups for anything users see |
| Plan red-team | one pass, `strong/medium` or more | one pass, `strong/medium` or more | one pass, `strong/high` |
| Code review (executing.md stage 3) | once, on the final diff of the whole plan | every phase | every phase |
| Final whole-plan pass (review + full test suite) | no | yes | yes |
| Close artifact | `## Verify` section in `PLAN.md` | `verify.md` | `verify.md` |

Smaller than `lite` (no design choice to make): skip the plan and just fix it, with a test.
Move a plan up a tier (lite → standard → full) as soon as a trigger applies. Do not move it down to avoid a check.

## 3. Files (standard and full)

| File | Content |
| --- | --- |
| `prior-art.md` | What already exists to reuse or generalize. Written first |
| `00-context.md` | Front matter (`plan`, `schema: 1`, `tier`, `status`, `repos`, `created`), **Charter**, merge policy, **Execution block**, open questions. At most about 150 lines: logs go in `sessions/` |
| `01-inventory.md` | Files touched, dependencies, inputs and outputs per phase |
| `02-test-strategy.md` | Tests with ids (UT-, RT-, IT-, CT-, E2E-, VS-, PV-), per-phase exit criteria. A plan with no code: one line, `N/A — no code: <why>` |
| `03-*.md` onward | One spec per phase (§5) |
| last numbered file | Documentation spec, e.g. `05-documentation.md`. May conclude "none needed" with a reason |
| `red_team.yaml` | The review record. Its top-level `status:` line is the gate |
| `sessions/` | Everything that grows: stage handoffs, `decisions.md`, `execution-log.md` |
| `verify.md` | At close: the steps to see each change working, ticked |

A `lite` plan puts the same sections in one `PLAN.md` ([templates/PLAN-lite.md](templates/PLAN-lite.md)).
It has no phase specs: phases run in the order of the `## Scope` table (P2 is blocked by P1), and the
`## Prior art` section is what the per-phase prior-art run starts from.

**The Charter** is the plan's goal, non-goals, boundaries, invariants and done-when in at most 25
lines. Paste it into every agent brief. Make each line specific enough that someone with
no other context could tell when work goes outside it: "keep it clean" is not a boundary; "no phase edits `recipebox/importers/`" is.

## 4. Authoring order

0. `prior-art.md`
1. `00-context.md`: front matter, Charter, merge policy, open questions
2. `01-inventory.md` and the phase list (name, complexity, files), concrete enough to test against
3. The Execution block (§5)
4. `02-test-strategy.md`, based on the files and behaviour the inventory says will change
5. Phase specs. When a spec adds scope, update the test strategy at the same time
6. Documentation spec
7. `python3 scripts/plan_lint.py <plan-dir>` until it passes
8. Hand to the `plan-red-team` skill

## 5. Phase spec and Execution block

Copy [templates/phase-spec.md](templates/phase-spec.md) once per phase. Every phase states its goal
in one line, its complexity (`low | medium | high`), inputs, outputs, files touched, what blocks it,
**exit tests by id** (from `02-test-strategy.md`), what the per-phase prior-art run should look for,
and how it rolls out (on by default, or behind a named flag).

### Model roles

Plans name **roles**, not specific models, so they keep working when models change:

| Role | Use it for | Default model |
| --- | --- | --- |
| `strong` | writing risky code, design, every review | `opus` |
| `standard` | ordinary code, tests, searching, driving the plan | `sonnet` |
| `cheap` | mechanical work: renames, formatting, running a script | `haiku` |

The defaults are only defaults. Override them per plan with a `models:` line. A role value is
`<role or model name>/<effort>`, effort one of `low, medium, high, xhigh, max`.

```yaml
execution:
  autonomy: stop-at-each-phase        # or autonomous: run to the end, stopping only for the hard stops in executing.md
  models: {strong: opus, standard: sonnet, cheap: haiku}
  orchestrator: standard/medium       # optional: the agent that drives the plan
  budget: {plan_pct: 10, stop_pct: 80}  # optional: percent of whatever usage limit you track, and where to stop
  phase_models:                       # one row per phase; reason is mandatory
    P1: {phase: strong/medium, test: standard/medium, red_team: strong/high, est_pct: 4, reason: "..."}
  prior_art:
    plan_level: prior-art.md
    per_phase: required
```

- **Right-size; never "strongest everywhere".** A row above the usual tier names the risk that
  justifies it; a row below says why the work is mechanical.
- **Review never drops below `strong/medium`.** The checker enforces this floor.
- **Prior-art runs twice on purpose.** Plan-level before review shapes scope; per-phase, just before
  building, gives `file:line` targets against today's code.
- **Budget is optional.** If you track usage against some limit (tokens, credits, hours), put a
  rough per-phase share of it, in percent, in `est_pct` and the plan's total in `budget.plan_pct`;
  the checker fails a plan whose phases add up to more than its total.

### Merge policy

Asked at the start, recorded beside the Execution block:

```yaml
merge_policy:
  depth: feature-only        # feature-only | to-plan-branch | to-integration | to-production
```

`feature-only`: all phases are committed on the plan branch; push it and open one pull request from it into the integration branch (with your host's command-line tool, such as `gh`, if installed; otherwise tell the owner the branch is ready); the owner merges. `to-plan-branch`: each phase is built on its own branch cut from the plan branch (for example `plan/<kebab-slug>-p1`) and you merge it
into the plan branch, which is not shared with other work. `to-integration`: you also
merge the finished plan into the integration branch. `to-production` is never done without the
owner's yes on that pull request.

Agents never bypass branch protection (a required review or check), at any depth. If protection
blocks a merge, stop and report it; the owner decides what happens next.

## 6. Gates

| Gate | Check | Blocks |
| --- | --- | --- |
| Draft complete | `plan_lint.py <dir>` passes | review |
| Reviewed | `red_team.yaml` has `status: reconciled` and `open_criticals: 0` (or `status: skipped` with `skip_reason`, the owner in `approved_by`, and `open_criticals: 0`); `plan_lint.py <dir> --gate execute` passes | writing code |
| Closed | `plan_lint.py <dir> --gate close` passes | calling the plan done |

The Verify section of a lite plan may stay a template line until the close gate; only the close gate
checks it.

Whether a gate passed is decided by the script's exit code, not by a report saying so. When you
say a gate passed, quote the script's last line.

## 7. Lifecycle

`status:` in front matter moves `draft → reconciled → executing → merged → closed` (or `shelved`).
Update it at each step.

**Close:** write `verify.md` (or fill `## Verify` in a lite plan) with the exact steps to see each
change working, as numbered (`1.`) or ticked (`- [x]`) steps with no `TODO` left, run them, list every decision you made on your own (from `sessions/decisions.md`)
so the owner can overturn any, set `status: closed`, and run the close gate.

## 8. Open questions

An open question names the exact field, value or behaviour at stake, each option's consequence, and
your recommendation (pick, reason, what breaks if wrong), so the owner can answer yes or no. The
checker fails an `### OQ-` heading with no `Recommendation:` line. If you can answer a question
yourself, answer it instead of listing it.

## Style

- The markdown files are the record. Keep prose short, and do not repeat a phase spec in the context file.
- Write each fact in one place and link to it from elsewhere.
