# Executing a plan

Part of the dev-plan skill. Start only after `plan_lint.py <plan-dir> --gate execute` passes.

## The shape: short stages, different agents

Run each phase as a chain of short, fresh agents. Each one has one job, reads a handoff file, does
its job, writes a handoff file, and exits.

| Stage | Who | Does | Must not |
| --- | --- | --- | --- |
| 0. Prior-art | the `prior-art` agent | finds today's `file:line` targets for the phase | edit anything |
| 1. Build | a builder agent (the phase's `phase:` role) | writes the code and the tests the phase spec lists | review its own work |
| 2. Test | a different agent (the `test:` role) | runs the phase's exit tests, adds the missing failure-path and regression cases, reports results | change production code to make a test pass |
| 3. Review | a different agent (the `red_team:` role, never below `strong/medium`) | reviews the frozen diff against the Charter and the phase spec | fix what it finds |
| 4. Fix round | a fresh builder | fixes the review's findings, then stages 2 and 3 run again on the new diff | |

**Lite plans** run stages 0 to 2 for each phase, then stages 3 and 4 once, after the last phase, on
the final diff of the whole plan, at the strongest `red_team` role in its `phase_models`. Standard and
full plans run every stage for every phase. This is the "code review" row of the tier table in
SKILL.md.

Reviews rate each finding **critical** (must be fixed before merging), **material** (should be
fixed; a plausible bug or gap) or **minor**. The same scale is used by `plan-red-team` and
`release-gate`.

If an independent agent cannot be started for the test or review stage, stop and tell the owner
(the person or team accountable for the change).
Never review or test your own work in its place.

Why different agents: the agent that wrote the code has the same blind spots when it checks it. A
fresh agent with only the handoff and the diff sees what the author cannot.

Why short agents: every turn an agent takes re-reads its whole conversation. Long-lived agents get
slower, cost more and drift. A fresh agent reading a one-page handoff starts clean.

Stage 0 uses the `prior-art` agent's own model; do not set one on its spawn.

## Briefing an agent

Every brief carries:
- the Charter, pasted in full
- the phase spec path and the exit test ids
- the handoff file to read and the handoff file to write
- what it must not touch (the phase's "Out of bounds")
- the model and effort, set explicitly on the spawn, never inherited by accident

## Handoff files

Each stage writes `<plan-dir>/sessions/<phase>-<stage>-handoff.md`:

```markdown
# P1 build handoff
- **State:** done | blocked | partial
- **Branch and commit:** plan/recipe-tags @ 1a2b3c4
- **Files changed:** recipebox/store.py, tests/test_tags.py
- **Tests run:** `python3 -m unittest tests.test_tags` → OK (12 tests)
- **Next step:** test stage runs UT-03, RT-02
- **Open issues:** none
```

The next stage starts from this file alone. If it needs something that is not in the handoff, the
handoff was incomplete: fix the template you use, not just this one file.

Append one line per stage to `<plan-dir>/sessions/execution-log.md`, and record every decision you
made without asking in `<plan-dir>/sessions/decisions.md` (what, why, how to undo it).

## Running is not progressing

A long job (a test suite, a build, a data migration) can hang without exiting. A process that is
still listed, an open terminal, or a heartbeat that keeps updating shows the job has not ended; it
does not show the job is getting anything done.

Before you say a job is "running", check at least two of these, and say which:

1. **Output is growing.** Note the log file's size, wait 20 seconds or more, check again.
2. **Results are appearing.** New files in its output folder in the last few minutes.
3. **It is using CPU.** Its CPU time goes up between two checks taken 20 seconds or more apart.
4. **Its own counter advances.** Test number, step, item index, percentage.

A single signal can mislead either way. Some jobs write in bursts: result files pile up while
the log does not change for minutes. Call a job stalled only when the signals agree that nothing
is moving; when they conflict, report the conflict and check again.

Use the word "progressing" only with the numbers behind it ("log grew 12 KB in a minute, tests
140 → 163"). If you only know the process exists, report just that, and that progress is
unconfirmed. If it is stuck, say "stalled".

Give every long job a deadline, and make it leave a marker when it ends, success or failure:

```bash
( trap 'echo $? > job.done' EXIT; ./run-tests.sh > job.log 2>&1 ) &
```

A stage is never finished because nothing has gone wrong yet. It is finished when its marker
exists and its exit tests are green.

When you stop a stuck job, stop its child processes before the parent, so no worker is left
behind.

## Autonomy and hard stops

With `autonomy: stop-at-each-phase`, stop after each phase's review with a short plain-language
summary. With `autonomous`, keep going to the end of `merge_policy.depth`, deciding ordinary
questions yourself and recording them in `decisions.md`. Stop and ask the owner only for:

- a merge past `merge_policy.depth`, or any merge to production
- spending anything metered or paid, or anything that cannot be undone (deleting data, a production write)
- a missing prerequisite, such as an environment or credential you cannot reach
- an unresolved `critical` finding from a review
- a change to the Charter

## End of the plan

For `standard` and `full` plans, after the last phase: one fresh review of the whole change and one
run of the full test suite on the exact commit you will merge. Then close the plan (SKILL.md §7).
The `release-gate` skill is not part of closing a plan: run it when you are ready to ship what has
collected on the integration branch.
