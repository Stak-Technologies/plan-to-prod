---
name: plan-red-team
description: >-
  Run the independent review ("red-team") of a drafted development plan, then reconcile its
  findings into the plan and write red_team.yaml. Use when a plan written with the dev-plan skill
  is drafted or majorly revised, or when asked to "red-team this plan", "review the plan",
  "critique the plan", "is this plan ready", or why a plan is still blocked. A plan is not ready to
  build until this has run and every critical finding is resolved. Do NOT use to write a plan
  (that is dev-plan) or to review a code diff.
---

# plan-red-team: an independent attack on the plan

A plan is **not ready to build** until an agent that did not write it has tried to find what is
wrong with it, and every finding has been accepted, dismissed with a reason, or escalated.

**Applies to:** every new plan of every tier, and major revisions (phases added or removed, scope or
tier changed). One pass per plan. A `lite` plan's pass reads its one `PLAN.md`.

**Skip only** when the owner (the person or team accountable for the change) explicitly says to.
Record it in `red_team.yaml`: `status: skipped`, a `skip_reason`, `approved_by` naming the owner and where they agreed, and `open_criticals: 0`. The
checker fails a skip without `approved_by`.

## 1. Lint first

Run the dev-plan skill's checker, [../dev-plan/scripts/plan_lint.py](../dev-plan/scripts/plan_lint.py),
on the plan folder: `python3 ../dev-plan/scripts/plan_lint.py <plan-dir>` from this skill's folder.
It must pass before a reviewer is spawned. Missing files, an unfilled
Execution block and test ids no phase owns are the script's job; the reviewer's attention is for
what a script cannot see.

## 2. Spawn an independent reviewer

A fresh agent that did **not** write the draft (never continue the authoring conversation), on the
`strong` role, effort set explicitly: `medium` or more for `lite` and `standard`, `high` for `full`.
It is read-only: it does not edit plan files. If no second agent can be started, do not review your
own plan: tell the owner, who either arranges a reviewer or approves a skip.

Its brief includes the plan folder, the repo and branch, the Charter, the merge policy, and this:

> This plan is someone else's work, and its author may have missed things that are obvious from
> outside. Check every claim it makes about the code against the code itself. Spend the most
> effort on the test strategy.

Also tell it to return its findings as the `red_team_review:` block described under
"Reviewer output" below, so they can be copied into `red_team.yaml` without reformatting.

### What the reviewer hunts for

**The plan itself:** unstated assumptions, missing dependencies, wrong order of phases, scope that
drifts from the Charter, no rollback for a migration, verification holes, merge-policy mismatches,
environment prerequisites assumed but not listed, references to files that do not exist, open
questions disguised as decisions, risks with no owner or mitigation, and **claims about existing
code that the code contradicts** (`factual_errors`: quote the claim and the `file:line` that refutes
it).

**How it will be run:**
- **Wrong tier.** A `lite` or `standard` plan that touches money, data integrity, security or
  permissions, a migration, or more than one repo. Promote it.
- **A weak Charter.** Boundaries or invariants nobody could check drift against.
- **Prior-art ignored.** The prior-art report names an existing component and the plan builds a new
  one anyway.
- **Settings nobody chose.** `intake: defaults-taken` beside `autonomous` means the owner never
  chose to run unattended.
- **`autonomous` with a predictable hard stop in the middle:** a phase that needs a missing
  prerequisite (an environment or a credential), spending, a production write, or a merge past
  `merge_policy.depth`, with nothing that settles it before the run starts.
- **Generic model rows** ("strong for everything"), a risky phase on a weak role, or a `reason` that
  just restates the row.
- **A phase that can finish without an independent test stage or a review of its frozen diff**; a
  `standard` or `full` plan with no final whole-plan review and full test run.
- **No close artifact** (`verify.md` or `## Verify`), or one whose steps could not actually be
  followed.
- **No rollout line**, or a phase that cannot ship on its own presented as if it could.

**The test strategy (the highest-risk part of any plan).** For every phase and every changed file
in the inventory, challenge:
- **Missing unit tests:** new logic with no UT row, no input → output cases, or no test file path.
- **Missing regression tests:** neighbouring behaviour, data formats, sort orders, saved files or
  migrations that could break with no RT row.
- **Weak assertions:** tests that only check "it ran" or "nothing was thrown".
- **Happy path only:** no empty-input, boundary or error-path case where the plan adds a branch.
- **Wrong test type:** a mock where a real database, server or file system test is needed; a slow
  integration test where a unit test would pin the logic.
- **Exit gates that would not notice:** a phase whose exit ids would stay green if its behaviour
  were wrong.
- **Fixtures not specified:** a regression row with no fixture path or golden file.
- **Money plan with no `PV-` row:** a plan that touches money names no property-based check of its
  riskiest invariant, or leaves no rerunnable check in the repo.
- **Tests in the wrong place:** tests that your CI will never run.
- **Deferred testing:** "add tests later", or no test-first note.

File every critical under `critical:`, including test gaps and factual errors: the checker reads only that list. Mark a test gap `critical` when the plan could ship a behaviour change with nothing guarding it, and
`material` when coverage exists but would miss a plausible regression.

### Reviewer output

The `red_team_review:` block of the dev-plan skill's template,
[../dev-plan/templates/red_team.yaml](../dev-plan/templates/red_team.yaml), as YAML, plus a
`verdict: pass_with_changes | needs_user_input | blocked` line. Each finding, including the items under
`factual_errors` and the `test_strategy` lists, has `id`, `finding`, `why_it_matters`,
`suggested_fix`, `affected_phases`, and `test_id` when it challenges a specific test row. Severity is
the shared scale: **critical**, **material**, **minor**.

## 3. Reconcile (the plan's author)

One pass over every finding, of every severity. Each gets one entry under `reconciliation`; the
checker enforces this only for criticals, but a finding with no entry is a finding nobody answered.
- **Accept** → edit the plan files, update open questions, re-run the checker.
- **Dismiss** → record it under `dismissed_by_author` with a one-line reason. The author may not
  dismiss a `critical` alone: that needs a `ruling:` from a second independent agent (strong model,
  high effort) given the finding, the evidence and the options.
- **Escalate** → an unresolved `critical` becomes an open question with your recommendation, for the
  owner.

Write `<plan-dir>/red_team.yaml` from the template: the full review, the reconciliation, and the
top-level keys the gate reads:

```yaml
status: reconciled        # pending | reconciled | needs_user_input | blocked | skipped
verdict: pass_with_changes
open_criticals: 0
reviewed: <YYYY-MM-DD>
reviewer: strong/medium   # the role or model and effort the reviewer ran on
```

Every critical's `id` must appear under `accepted`, `dismissed_by_author` (with a `ruling:`) or
`escalated`. The checker fails a `reconciled` review that leaves any critical without an entry, even
when `open_criticals` is 0. Then set the plan's front matter to `status: reconciled`.

## 4. Done

The plan is ready when `plan_lint.py <plan-dir> --gate execute` passes. Summarize for the owner:
what the review caught, what changed in the test strategy, what was dismissed and why, and the open
questions that remain.

## Hard rules

- Never skip the review silently.
- One reconciliation pass; no back-and-forth unless the owner asks for another round.
- No code is written and no phase pull request is opened until the execute gate passes.
- **An unresolved `critical` blocks, whatever else is true.** `status: reconciled` needs
  `open_criticals: 0`. Escalating a critical to an open question does not clear the gate.
