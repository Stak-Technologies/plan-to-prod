---
plan: <kebab-slug>
schema: 1
tier: lite
status: draft             # draft | reconciled | executing | merged | closed | shelved
repos: [<repo>]
created: <YYYY-MM-DD>
---

# <Plan title>

## Purpose
<Two or three sentences.>

## Charter
- **Goal:** <outcome>
- **Non-goals:** <not doing>
- **Boundaries:** <must not touch>
- **Invariants:** <must stay true>
- **Done when:** <checkable conditions>

## Prior art
<What already exists and how this plan reuses it, with file:line. From the prior-art agent.>

## Scope
| Phase | Goal | Files touched | Exit tests |
| --- | --- | --- | --- |
| P1 | <one line> | `<path>` | UT-01, RT-01 |

## Tests
| Id | Type | Target (file + symbol) | Cases: input → expected | Test file |
| --- | --- | --- | --- | --- |
| UT-01 | unit | `<path>:<fn>` | <case> | `<test path>` |
| RT-01 | regression | <behaviour that must not break> | <guard> | `<test path>` |

## Merge policy

```yaml
merge_policy:
  depth: feature-only
```

## Execution

intake: defaults-taken

```yaml
execution:
  autonomy: stop-at-each-phase
  models: {strong: opus, standard: sonnet, cheap: haiku}
  phase_models:
    P1: {phase: strong/medium, test: standard/medium, red_team: strong/medium, reason: "<why>"}
  prior_art:
    plan_level: PLAN.md
    per_phase: required
```

## Rollout
<On by default, or behind a flag (name it and its default).>

## Documentation
<What needs documenting and for whom, or "none needed" with the reason.>

## Verify
<At close: numbered steps (1. 2. 3.) that show each change working. Left as is until then.>
