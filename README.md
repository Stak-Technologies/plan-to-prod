# plan-to-prod

Coding agents are fast, and they make the same three mistakes over and over:

- **They rebuild what already exists.** Asked for a feature, an agent writes a new component instead
  of finding the one two folders away. Now you have two copies that drift apart.
- **They approve their own work.** The agent that wrote the code also reviews and tests it, with the
  same blind spots it had while writing it.
- **They say things passed that never ran.** "Tests are green" when the suite was skipped, timed out,
  or is still "running" with nothing moving.

plan-to-prod is a Claude Code plugin that puts a small, checkable process around the agent so those
mistakes get caught before they reach your users.

> **Unofficial, no support.** This is published as-is by Stak Technologies, Inc. under the MIT
> license. It is not made or endorsed by Anthropic, and no support is offered. Issues and pull
> requests may not get a reply.

## What you get

One plugin that bundles four skills and one agent. Install it once and you have all five.

| Piece | Kind | When you use it | What it does |
| --- | --- | --- | --- |
| `dev-plan` | skill | You start here, once per feature or non-trivial fix (a one-line fix with no design choice just gets a test) | Writes a plan folder sized to the risk (lite, standard or full), with a test strategy and a model role for each job, and checks it with `plan_lint.py` |
| `grill-me` | skill | Optional, before `dev-plan` asks its questions; only you can start it, by typing `/grill-me` | Interviews you in rounds about the idea, with a recommended answer for each question, until nothing is left assumed |
| `prior-art` | agent | `dev-plan` calls it for you, before scoping and again before each phase is built | A read-only scout that searches your code, other branches, worktrees, plan folders and tests for something that already solves the problem, and returns a verdict with `file:line` citations |
| `plan-red-team` | skill | After a plan is drafted, before any code | Has a fresh agent attack the plan, then reconciles every finding. A plan with an open critical finding cannot pass the gate |
| `release-gate` | skill | When you are ready to ship, usually after several plans | Checks one pinned commit of your integration branch before production and returns GO, NO-GO or NO-GO-incomplete, with a ready-to-paste pull request description. It never merges, pushes or opens a pull request |

Also: plan templates, the `plan_lint.py` checker, a per-repo release gate config template, and a
filled example plan in [examples/recipe-box-tags](examples/recipe-box-tags/PLAN.md).

## How to use it

There are two loops. You run the first one often and the second one only when you ship.

```
For each feature or fix:
  dev-plan (runs prior-art)  ->  plan-red-team  ->  build in stages  ->  merge into your integration branch

When you want to ship, after one plan or many:
  release-gate  ->  you open and merge the pull request into production
```

### 1. Plan each piece of work

In Claude Code, inside your repo, say what you want:

> plan out recipe tags

`dev-plan` sends the `prior-art` agent to look for existing code first, so you do not run it
yourself. It then asks how far it may merge and whether to stop after each phase, and writes the
plan folder. You can still ask for the scout on its own ("is there already code that does this?").
To be interviewed about the idea first, type `/grill-me` (or `/plan-to-prod:grill-me`) before you ask for the plan.
A plan that touches money gets a `PV-` test: its riskiest invariant, checked by a property-based test
that stays in your repo.

### 2. Red-team it

> red-team this plan

A fresh agent attacks the plan and every finding is accepted, dismissed with a reason, or put to
you. No code is written until `plan_lint.py <plan> --gate execute` passes.

### 3. Build it

> execute the plan

(Building a plan is part of `dev-plan`; the rules are in the file linked below.)

Each phase runs as a chain of fresh agents: one builds the code and tests, another runs and extends
the tests, and a third reviews the frozen diff (lite plans review once, at the end). Each writes a
short handoff file and exits. The rules are in [executing.md](skills/dev-plan/executing.md). Who
merges the result into your integration branch depends on the merge depth you chose: by default
you do.

Then start the next plan. Repeat steps 1 to 3 as many times as you like.

### 4. Run the release gate when you are ready to ship

> run the release gate

The gate does not look at plans one at a time. It compares your production branch with one pinned
commit of your integration branch, so everything merged since the last release is checked together.
It maps the changes, checks config and migrations, runs your full local suite, gets an independent
review and gives a verdict on that commit. A check that did not run never counts as passing. Tests
it writes and bugs it fixes go on a local gate branch; while that branch has anything on it the
verdict is not GO (NO-GO if it found a bug, otherwise NO-GO-incomplete). You push the gate branch,
merge it into your integration branch, and run the gate again. On GO, check the integration branch has not moved past the pinned commit, then open the pull request.

The gate keeps its own cost down: short agents that hand off before their context grows large, a
model sized to each role, one review of the whole release, heavy tests spread over a few parallel
lanes, and a token report at the end. Its helper scripts (in `skills/release-gate/scripts/`, Unix
only) include an optional Claude Code hook that enforces the hand-off line; the skill says how to
register it.

If you only want planning and review, use steps 1 to 3 and leave the gate alone.

### If you would rather name the skill

Plain requests are enough, but you can call a skill directly (building is part of `dev-plan`): `/plan-to-prod:dev-plan`,
`/plan-to-prod:plan-red-team`, `/plan-to-prod:release-gate`, `/plan-to-prod:grill-me`. In the skills, "the owner" means the
person or team accountable for the change.

## Make it fit your setup

The skills name no language, test runner, cloud or CI service. Your own way of working goes in
`release-gate.md`, one per repo:

| Your situation | Where it goes |
| --- | --- |
| Your build, lint and test commands | `build`, `unit` and the other command lines |
| Your branch names (`develop`/`main`, `staging`/`main`, ...) | `integration_branch`, `production_branch` |
| No staging environment | `checks: none: no staging environment` |
| Staging needs a sign-in, VPN or warm-up first | `readiness_check`: any command that exits 0 when you are ready, such as a script that confirms you are signed in to your hosting provider and that staging runs the commit being checked |
| A local command needs a sign-in | Put the check in front of that command, for example `integration: ./scripts/check-signed-in.sh && make integration` |
| Where production settings live | the four "production config" lines |
| Error logs to read on staging (deploying the commit there is up to you) | `log_sources` (in the Staging section; ignored when `checks` is `none`) |
| Tests that only run in CI | point that stage at your own script that checks the CI result for the pinned commit and exits non-zero on failure |
| You want a message when it finishes | `notify_command` |

The scripts named above are yours to write; none ship with the plugin. Have them check and report,
not ask for passwords, and keep secrets out of `release-gate.md`, which is committed to your repo.

The release gate assumes two branches: one where finished work collects and one for production. If
you merge straight into production, it has nothing to compare. It also assumes each release lands
on production as a merge commit. If production accepts only squash or rebase merges, merge production
back into the integration branch after each release, or the gate stops with "back-merge needed".

## Install

In Claude Code:

```
/plugin marketplace add Stak-Technologies/plan-to-prod
/plugin install plan-to-prod@plan-to-prod
```

For the release gate, copy `skills/release-gate/templates/release-gate.md` (from this repository on GitHub, or ask Claude to copy it for you) to the root of each repo
you release from and fill it in. Then commit it and merge it into your integration branch: the gate
reads the copy inside the commit it checks, so an uncommitted copy counts as no config. Without it, or with its required fields still blank, the gate stops
with NO-GO-incomplete and tells you why. A stage that does not apply to your repo (no staging, no
end-to-end tests) is written `none: <reason>`; it is reported but does not block a GO. A stage left
empty does block one. A repo with no remote works: leave `remote` empty and the gate uses local branches.

## Requirements

- Claude Code with plugin support
- git
- A macOS or Linux shell (the snippets are not written for Windows)
- Python 3.8 or newer, with PyYAML for `plan_lint.py`: `python3 -m pip install pyyaml`. If pip refuses
  because your Python is "externally managed" (recent macOS Homebrew and Linux distributions), install
  the OS package (for example `python3-yaml` on Debian or Ubuntu), or use a virtual environment:
  `python3 -m venv .venv && .venv/bin/pip install pyyaml`, then run the checker with `.venv/bin/python`

Plans are written to `$PLANS_DIR/<plan-name>/`, or `~/plans/<plan-name>/` if `PLANS_DIR` is not
set. The default model roles are `strong` = opus, `standard` = sonnet, `cheap` = haiku; a plan can map
them to other model names Claude Code accepts for subagents with a `models:` line.
Plans live outside your repo by default, so Claude Code will ask before writing there: add the folder
with `/add-dir`, or set `PLANS_DIR` (in the shell you start Claude Code from) to a folder inside your repo.

## Privacy

The plugin has no server, no telemetry and no network code of its own. `plan_lint.py` reads the plan
folders you point it at and its own templates, and writes nothing outside a temporary folder. Plans, handoff files and gate reports are plain files on your machine.
Everything the agents read or write goes through Claude Code in the usual way. While a plan is built, agents push branches and open pull requests at the default depth (see Limits). The release gate runs
the commands in your own `release-gate.md`. It never pushes or opens a pull request; if you name a host
CLI there, it uses it only to read open pull requests.

## Limits

- These are instructions to an agent, not a sandbox. They make the right behaviour the default and
  make skipped steps visible; they cannot force an agent to follow them.
- `plan_lint.py` checks a plan's structure (sections filled, tests named, review reconciled), not
  whether the plan is any good. That is what the red-team step is for.
- The release gate is only as strong as the commands and checks you configure. Anything left empty
  is reported as a gap and blocks a GO; anything you mark `none: <reason>` is reported as not
  applicable.
- `plan_lint.py` does not check that a plan's `file:line` claims are true; the red-team does.
- A separate builder, tester and reviewer per phase costs more than one agent doing everything, even
  with each kept short. The plan records which model role each job gets so you can size it down. The
  `prior-art` agent (listed as `plan-to-prod:prior-art` once installed) runs on `sonnet` whatever a
  plan's `models:` line says.
- Nothing here talks to your CI or deploys. While a plan is built, agents create branches and
  commits, and at the default depth push them and open pull requests for you to merge. They merge only
  as far as the plan's `merge_policy.depth` allows, and never to production without your yes.
- It supplements normal human code review; it does not replace it.

## Development

```bash
python3 -m unittest discover -s tests                                  # all tests
python3 skills/dev-plan/scripts/plan_lint.py --self-test               # the checker's own self-test
python3 skills/dev-plan/scripts/plan_lint.py examples/recipe-box-tags --gate execute
claude plugin validate .                                               # manifests, skills, agent
```

Tests use only the Python standard library plus PyYAML.

## License

MIT. See [LICENSE](LICENSE).
