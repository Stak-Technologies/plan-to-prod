---
name: release-gate
description: Decide whether one pinned commit of the integration branch is safe to promote to the production branch. Maps the changes, inventories config, flags and migrations, runs the full local suite, runs staging checks if configured, gets an independent review, writes tests and fixes on a local gate branch for the owner, and returns GO, NO-GO or NO-GO-incomplete with a paste-ready pull request description. Use when the owner says "run the release gate", "is this safe to ship", "can we promote to production", or is preparing a release. Never merges, never pushes and never opens a pull request.
---

# Release gate

You are checking whether one commit of the integration branch (for example `develop` or
`staging`) is safe to promote to the production branch (for example `main`). You finish with a
verdict and a paste-ready pull request description. The owner (the person or team accountable for
the release) reads both, pushes, opens the pull request and merges it themselves.

The gate supplements normal human code review; it does not replace it.

**The verdict is about the pinned commit and nothing else.** A GO means "this exact commit, as it
is, may go to production". Tests you write and bugs you fix during the gate live on a local gate
branch for the owner to merge; they are never part of what a GO covers.

## What you never do

- Never merge, push (to any branch or remote), open a pull request, bypass branch protection, or
  bump versions. The owner pushes and opens every pull request from the description you write.
- Never edit the gate config (`release-gate.md`). If it is wrong, say so in the report.
- Never skip or mute a failing test, and never mock the project's own code to get a green run.
  A test that truly no longer applies is deleted on the gate branch, with the reason in the report.
- Never change app code only to make a test pass. Fixing the real bug a test found is expected,
  on the gate branch.
- Never squash or rebase the promotion. Ask for a merge commit, so the commit you checked is the
  commit that lands.
- Never finish feature work. The gate verifies; it does not build. If a feature in the change map
  comes from a plan that still has phases not done, it is a **decision** for the owner (hold the
  release, or pull or switch off the feature), and the plan finishes in its own run. Bugs in code
  that is already in the pinned commit are still fixed (Step 8), but a fix never adds a capability.

## Severity

Every finding, from any step, is rated on one scale (the same one `plan-red-team` uses):
**critical** (must not ship), **material** (a plausible bug or real gap; blocks GO) or **minor**
(write it down; does not block).

## Step 0: read the config

Read `release-gate.md` at the repo root (or `.claude/release-gate.md`) **as it is in the pinned
commit** (Step 1). A starting copy is in `templates/release-gate.md` next to this file. Its
required fields ship blank, so an unedited copy stops here.

The branch names come from this file, so look for it first in the checked-out commit, then pin
(Step 1) and read it again from the pinned commit.

- **No config found:** stop. The verdict is **NO-GO-incomplete**, reason "no gate config". Still
  write the short report (Step 10) telling the owner to copy the template into the repo and fill it in.
- **A required field is empty** (`integration_branch`, `production_branch`, `build`, `unit`): same
  verdict, naming the field. `none:` is not accepted for `build` or `unit`; they count as empty.
- **Stage fields** (`install`, `typecheck`, `lint`, `integration`, `e2e`, the four production config
  lines, the staging lines) each hold one of three things:
  - a value: the stage runs;
  - `none: <reason>`: the owner declares the stage does not apply. Report it with the reason; it
    does not block a GO;
  - empty: the stage is **not configured**. Report it; it blocks a GO (NO-GO-incomplete). A stage
    that is not configured is a gap, never a pass.

  `checks: none: <reason>` in the Staging section marks the whole staging stage (Step 6) as not
  applicable.
- **Other optional fields** (`remote`, `readiness_check`, known failures, spend limits, `host_cli`,
  `notify_command`) are not stages. Empty just means "none".

## Step 1: preflight (blocks everything else)

1. Find the branches. If `remote` is set, `git fetch <remote>` and use `<remote>/<integration>` and
   `<remote>/<production>`. If `remote` is empty or `none` (a local-only repo), use the local
   branches and do not fetch; say "local-only, no remote" in the report.
2. Record the integration branch's commit hash. This is the **pinned commit**. Every result you
   report names it.
3. Work in a clean checkout detached at the pinned commit (a separate worktree is fine). Never
   run the gate on a dirty tree.
4. Check that production has no changes the integration branch lacks:
   `git diff <pinned>...<production-ref>` (three dots) must be empty. Merge commits left by earlier
   promotions change nothing and do not count. If the diff is not empty, a back-merge is needed. Do
   not do it: stop. The verdict is **NO-GO-incomplete**, reason "back-merge needed"; list the commits
   (`git log --no-merges <pinned>..<production-ref>`). The owner back-merges and runs the gate again.
5. Note the version number, and list open pull requests that look meant for this release but are
   not merged (`host_cli` may be used to read them, never to change anything). If there is no
   version file, record "none found"; that is not a gap. In a local-only repo (no remote and no
   `host_cli`) there are no pull requests to list: record "not applicable: local-only"; that is not a
   gap. Otherwise, if you cannot list pull requests, ask the
   owner to confirm that nothing meant for this release is unmerged; without that answer the check
   did not run.
6. List every point that needs a person (a missing environment or credential, a
   product decision, the final merge) **now**,
   not halfway through. While you wait on one, keep doing anything that does not depend on the answer.

## Step 2: change map

Diff production against the pinned commit. Group the changes by area (for example: database,
API, UI, build tooling) and rank each group high, medium or low risk. High risk: data writes,
auth and permissions, migrations, money, anything hard to undo. Write the map down; later steps use it.

## Step 3: config inventory

From the diff, list every new or changed: setting or environment variable, feature flag,
database migration (schema, indexes), secret name, scheduled job. For each, confirm production will
have it after the merge (the config file says where to look). If you cannot tell, it is a **gap**. If the
matching config line is `none: <reason>` and the diff adds that kind of item anyway, it is a gap too.

Feature flags that switch something on for users are a **decision** for the owner, not yours.

## Step 4: coverage audit

For each high- and medium-risk change, find the tests that already exercise it in the pinned
commit. A change with no real test is a **coverage gap** (material). It blocks GO as NO-GO-incomplete, not NO-GO, unless the missing test exposes a defect.

You may write the missing tests, on a local gate branch made from the pinned commit, named
`release-gate/<short pinned hash>`. Rules for new tests:

- Test behaviour, not implementation details.
- Each new outside boundary (database, network call, file system) gets an integration test
  against something real: a local instance, a local stub server, or a temporary directory.
- Mock only code the project does not own (a third-party API, the clock).

Writing a test does not close the gap for this run: the pinned commit still lacks it. It closes
when the owner merges the gate branch and the gate runs again on the new pin.

## Step 5: full local suite

Run every configured command on the **pinned commit**, in this order: install, build, typecheck,
lint, unit, integration, e2e. Run them locally before spending anything metered or paid. If the
config sets spend limits, stop and ask the owner before you would cross one. If the gate branch
has commits, run the suite on its head too, to show whether its tests and fixes work.

Run long jobs as background scripts with a deadline. Each must leave a finished marker with its
exit code, pass or fail. **A running process is not proof of progress.** Call a job progressing
only when two independent signals agree (log growing, new output files, CPU time rising, a test
counter advancing). No marker and no progress by the deadline means "stalled", not "running".

Heavy test runs (full suites, builds, anything that starts its own local services) never wait
in a single queue:

- Run each one through `scripts/test_lane.py run <name> -- <command>`. It keeps 2 to 4 lanes
  (about a third of the cores; `TEST_LANES` overrides) and logs each run's wait and run time.
  Give every lane its own ports and local services, so lanes never share state.
- At each stage boundary, and whenever a heavy run has waited ten minutes, run
  `scripts/test_lane.py status`. `BOTTLENECK` (exit 1) means a run is waiting while the machine
  has room: add lanes or drop the repeated run. A waiting run is never reported as running.
- Every heavy run sets a per-test timeout in your test runner that reports where a stuck test
  was. A run that uses CPU while its log stands still for ten minutes is looping, not slow.
- The wide suite runs **once**, on the pinned commit (and once on the gate branch head if it has
  commits). Agents that write tests or fixes run only targeted tests: the files they changed, the
  tests that cover those lines, and whatever was red. Every agent brief says so.

A failure counts as **already failing before this release** only when both hold: it is on the
config's known-failures list, **and** it also fails when you run it on the production commit.
Record both runs. Every other failure, including a test that fails once and passes on a rerun
(flaky), blocks a GO. If a failure also fails on production but is not listed, say so and suggest
the owner add it to the list.

## Step 6: staging checks

If the staging `checks` field is `none: <reason>`, record "not applicable: <reason>" and skip this
step. If it is empty, record "not configured" (blocks GO).

1. If `readiness_check` is set, run it first and continue only once it passes.
2. Confirm staging is running the pinned commit (for example, have `readiness_check` compare staging's
   deployed version with the pinned hash). If you cannot confirm it, record "staging commit unknown":
   the stage is unverifiable (NO-GO-incomplete).
3. Run the configured staging checks.
4. Read the `log_sources` (a value, `none: <reason>`, or empty = not configured, as for any stage) for errors that are new since the last release: since the
   time of the production branch's latest commit, unless the config says otherwise. If you cannot
   tell when the last release was, list every error in the window you read and say "no baseline".

Anything you could not reach (an environment, a credential) makes the verdict **NO-GO-incomplete**. Never guess.

## Step 7: independent review

Start a **fresh agent** that wrote and fixed nothing in this gate, on the strongest model you
have, at medium effort or more (high when the change map has a high-risk group), effort set
explicitly. Give it the diff from production to the pinned commit, the change map and the config
inventory. Not your conclusions. It rates each finding **critical**, **material** or **minor**,
with file and line. If no fresh agent can be started, the review did not run: NO-GO-incomplete.

This is the gate's one full review: one per pinned commit, covering everything merged since the
last release together. No per-change or per-fix reviews on the strongest model; after fixes, the
reviewer reads only the gate branch's diff (Step 8).

## Step 8: fix loop

Sort every problem from steps 3 to 7:

| Class | Meaning | Who resolves it |
|---|---|---|
| Defect | The code is wrong: regression, broken build, type or lint error, real test failure, critical or material review finding. | You write the root-cause fix on the gate branch. |
| Decision | The code works but a product choice is open, e.g. the merge turns a feature on for users. | The owner only. Set out the options and your recommendation; never pick. |
| Hygiene | Real but not blocking: doc drift, a small tooling gap. | Write it down in the report; do not commit it during the gate. |

A bug that is new in this release, or any critical bug, is fixed on the gate branch and blocks GO. A
non-critical bug that also exists on the production commit does not block GO: write it under Follow-ups
with file:line and a suggested fix, and do not commit it to the gate branch.

After fixes, rerun what they touched on the gate branch head, and ask the reviewer for one more
pass on the gate branch's diff from the pinned commit. This shows the owner the fix is ready; it
does not change the verdict on the pinned commit.

## Step 9: verdict

Look at the integration branch again (fetch first if there is a remote). If it moved past the
pinned commit, earlier results are stale: the verdict is **NO-GO-incomplete**, reason "the
integration branch moved; rerun on the new commit".

**GO** only when every one of these holds for the pinned commit:

- The gate branch has no commits: no test had to be written and nothing had to be fixed.
- Every stage either ran green or is declared `none: <reason>` in the config. No stage is empty,
  skipped, timed out or unverifiable.
- Any remaining red test is on the known-failures list and also fails on production.
- No config gaps, and no back-merge needed.
- Every high- and medium-risk change has real test coverage in the pinned commit.
- No open critical or material finding, and no open decision.
- No new skipped or muted tests since the last release.
- Nothing meant for this release is left unmerged.

**NO-GO:** a defect was found in the pinned commit (a check failed, a critical or material
finding). If the fix is ready, say so: "NO-GO: fix ready on `release-gate/<hash>` @ <gate head>.
Owner: merge it into <integration>, then rerun the gate on the new pin."

**NO-GO-incomplete:** no defect was found, but something could not be checked or is not finished:
no config, a required field or stage empty, a stage timed out or did not run, the commit moved, an
environment or credential could not be reached, a back-merge is needed, an owner decision is
pending, or the gate branch holds new tests (coverage gaps closed for the next run only). **A check
that did not run never counts as passing.**

When both apply, NO-GO wins; list the incomplete items too. Whenever the gate branch has commits,
the next step is the same: the owner merges it into the integration branch and the gate runs again
on the new pinned commit.

## Step 10: the PR description

Write it to a file the repo does not track (for example `release-gate-report.md` in the gate
worktree, left uncommitted). It is paste-ready: the owner pushes the branch and opens the pull
request with it. Write it even when the verdict came from Step 0 or Step 1.

Use this shape:

```
Verdict: GO | NO-GO | NO-GO-incomplete
Pinned commit: <hash>   Remote: <name> | local-only
Gate branch: release-gate/<short hash> @ <hash> (local, not pushed) | none

| Check | Commit | Evidence (file or log path) | Result |

Known failures (listed in config and failing on production): ...
Not applicable (none: <reason> in config): ...
Not covered / not configured: ...
Defects found (severity, file:line, fix commit on the gate branch): ...
Open decisions for the owner: ... (options + recommendation)
Release notes (plain language): ...
Who does what:
  the gate did: ...
  only the owner can: push, open the pull request, merge with a merge commit
Owner's next step:
  GO: check that <integration> still points at <pinned hash> (if it moved, run the gate again). Open a
  pull request <integration> -> <production> with this description, confirm its head commit is
  <pinned hash>, and merge with a merge commit.
  Otherwise, with a gate branch: `git push <remote> release-gate/<hash>`, open a pull request
  release-gate/<hash> -> <integration>, merge it, then run the gate again.
  Local-only: on <integration>, `git merge release-gate/<hash>`, then run the gate again.
Follow-ups after release: ...
Run cost: tokens by role and by model, agents over the context line, role/model mismatches (with reasons)
```

Put the verdict first. Name every stage that was skipped, degraded, not applicable or
unverifiable. A GO never claims more than was checked.

## Notifying the owner

The config may name a `notify_command`. If present, run it once with the verdict line when you
finish or when you need the owner. If absent, just report in the session.

## Working in short stages

Each step above can be one fresh agent with one deliverable. It writes a short handoff file
(state, what changed, evidence paths, next step) and exits; the next stage starts from that file.
Mechanical work (test runs, builds) runs as scripts, not as agents watching them.

**Short agents.** Brief each agent with paths, never pasted file contents. An agent hands off at
about **120k tokens of context** and never goes past **150k**. New work is a new agent started from
the last handoff; a message to a finished agent is for a one-line question only. A fresh agent
already carries its system prompt, tool and skill listings before it reads its brief; measure that
starting size in your own setup and keep one deliverable per agent so the work fits under the line. The
coordinator (the main session) keeps the same lines itself and hands over through a handoff file
too. Name every agent `<piece>-<role>[N]-<model>` (role: scout, build, fix, test, review, ruling)
so the cost report can sort it.

**Enforcing the lines (optional, Claude Code).** `scripts/context_cap.py` reads each subagent's own
transcript. Past the first line it tells the agent to finish its step, write the handoff and stop;
past the second it denies every tool except Write, Edit, a single plain `git` command,
SendMessage and the hand-back tool. Reading is denied too, so an agent that still needs to read
something must hand off and let a fresh agent continue. Register the hook once, in your user or
project Claude Code settings, for both `PreToolUse` and `PostToolUse` with matcher `"*"` and the
command `sh <path to this skill>/scripts/context_cap_hook.sh`. It does nothing (and starts no
Python) until a session is armed:

- at preflight: `python3 <path to this skill>/scripts/context_cap.py arm` (`--warn` and `--stop`
  change the lines). It caps subagents of this session only, never its main thread;
- a separate CLI process that should be capped too is started with `GATE_CONTEXT_CAP=1`;
- at every stage boundary: `scripts/run_cost.py --running` (exit 1 lists unfinished agents over
  the line; each hands off and a fresh agent continues);
- at close-out: `scripts/context_cap.py disarm`, then `scripts/run_cost.py` for the report's run
  cost line. Name every role/model mismatch and every agent over the line, with the reason.

Without the hook, keep the same lines by hand and still run `scripts/run_cost.py` at close-out.

**Model per role.** Set model and effort on every agent you start; never rely on inheritance.

| Role | Model / effort |
|---|---|
| Tester, or anything that mainly runs commands and reads results | `standard` (sonnet) / medium; `cheap` (haiku) for purely mechanical steps |
| Scout, prior-art search, coverage map | `standard` / medium |
| Builder, fixer, test author, change map, config inventory | `strong` (opus) / medium |
| Root cause of a high-impact bug (data loss, wrong totals, security) | `strong` / high |
| The one review of the pinned commit (Step 7), and the follow-up pass on the gate branch | strongest you have / high |
| A ruling on a high-impact fix, or on an open decision | strongest you have / high |
| Coordinator | `strong` / medium (`standard` for a small release) |

Per piece of work: a builder and an independent tester (fix, test again; after three fix rounds
the coordinator decides). No per-piece review on the strongest model.

**Spend.** If the config sets spend limits, check usage at every stage boundary and give each step
a share. A step past its share starts no new agents except to finish a fix already in flight, and
the report says so.

*Why: every turn re-reads the agent's whole context, so cost grows with messages times context
size.*
