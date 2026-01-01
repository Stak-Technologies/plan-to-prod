# P<N> — <name>

- **Goal:** <one line>
- **Complexity:** low | medium | high
- **Blocked by:** <phase or open question, or "nothing">
- **Next:** <phase>

## Inputs
<What must exist before this phase starts.>

## Work
<What changes, file by file. Decisions already made, with their reason.>

## Out of bounds for this phase
<Neighbouring code the phase must not touch, even to fix something it finds. Where such finds go.>

## Exit tests
<Ids from `02-test-strategy.md` that must be green: UT-.., RT-..>

A phase with nothing to test replaces the line above with one line starting `tests: none —` and the reason.

## Prior-art targets
<What the per-phase prior-art run should look for, by concept.>

## Rollout
<How the change reaches users: on by default, or behind a flag (name it and its default).>

## Outputs
<What exists when the phase is done, including its handoff file.>
