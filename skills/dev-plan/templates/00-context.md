---
plan: <kebab-slug>
schema: 1
tier: standard            # lite | standard | full
status: draft             # draft | reconciled | executing | merged | closed | shelved
repos: [<repo>]
created: <YYYY-MM-DD>
---

# <Plan title>

## Purpose
<Two or three sentences: the problem, who has it, why now.>

## Charter
- **Goal:** <the outcome, in one or two lines>
- **Non-goals:** <what this plan deliberately does not do>
- **Boundaries:** <files, modules, data or systems no phase may touch>
- **Invariants:** <what must stay true throughout, e.g. "existing saved files still load">
- **Done when:** <observable conditions, each checkable>

## Constraints and key paths
- <constraint or path>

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
  orchestrator: standard/medium
  phase_models:
    P1: {phase: strong/medium, test: standard/medium, red_team: strong/high, reason: "<why these roles>"}
  prior_art:
    plan_level: prior-art.md
    per_phase: required
```

## Phases

| Phase | Goal | Complexity | Spec |
| --- | --- | --- | --- |
| P1 | <one line> | low | `03-<name>.md` |

## Open questions

### OQ-1 <short title>
- **At stake:** <the exact field, value or behaviour>
- **Options:** A) <option → consequence> · B) <option → consequence>
- **Recommendation:** <pick> because <reason>. If wrong: <what breaks>.
