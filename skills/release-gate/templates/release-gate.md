# Release gate config

Copy this file to the root of your repo as `release-gate.md` and fill it in. The `release-gate`
skill reads it (as it is in the commit being checked) and never edits it.

The required fields ship blank on purpose: an unedited copy stops the gate at its first step.

Every other command or location line is a **stage**, and takes one of three values:

- the command or location: the gate runs that stage;
- `none: <reason>`: the stage does not apply to this repo (for example `e2e: none: command-line
  tool with no UI`). The gate reports it and it does not block a GO;
- empty: the stage is **not configured**. The gate reports it and it blocks a GO, so an empty line
  never passes by accident.

## Branches (`integration_branch` and `production_branch` are required)

`remote` is optional and not a stage: for example `origin`. Leave it empty, or write `none`, for a
repo with no remote; the gate then uses the local branches.

- integration_branch:
- production_branch:
- remote:

## Commands (`build` and `unit` are required)

Each command runs from the repo root and must exit non-zero on failure. `build` cannot be `none:`:
if your project has no build step, use a cheap check that the code loads (for Python,
`python3 -m compileall -q <package>`).

- install:
- build:
- typecheck:
- lint:
- unit:
- integration:
- e2e:

## Known failures (optional, not a stage)

Tests already known to fail on the production branch. One per line, each with a reason.
A test counts as a known failure only when it is listed here **and** it also fails on production.

-

## Where production config lives (stages)

How the gate checks that new settings, flags, database migrations (schema, indexes) and secrets
will exist in production.
For example: "env vars are listed in deploy/production.env.example", "migrations run on deploy
from db/migrations", or `none: this app has no database`.

- settings:
- feature_flags:
- migrations:
- secrets:

## Staging (stages)

`url` is the environment; `checks` is a command that runs tests against it; `log_sources` are
commands or paths to read recent error logs. `readiness_check` is optional and not a stage: a
command that must pass before the checks run (leave it empty if you have none).
`checks: none: <reason>` marks the whole staging stage as not applicable (for example
`checks: none: no staging environment`); the other lines are then ignored.

- url:
- readiness_check:
- checks:
- log_sources:

## Spend limits (optional, not a stage)

Caps on anything metered or paid that the gate might use.
The gate stops and asks rather than go over.

-

## Pull request (optional, not a stage)

The gate never pushes or opens a pull request. It writes a paste-ready description; you push and open it.

`host_cli` (for example `gh`) is used only to read open pull requests. Leave it empty if you have none.

- host_cli:

## Notify (optional, not a stage)

A single command the gate runs with the verdict line when it finishes or needs you.
It receives the message as its last argument.

- notify_command:
