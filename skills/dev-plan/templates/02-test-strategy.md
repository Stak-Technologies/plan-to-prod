# Test strategy

Rules for each section: the dev-plan skill's `test-strategy.md`.

## Scope
<What this plan changes; link to the phases in `01-inventory.md`.>

## Unit tests (new or changed pure logic)
| Id | Target (file + symbol) | Why unit | Cases: input → expected | Test file | Phase |
| --- | --- | --- | --- | --- | --- |
| UT-01 | | | | | P1 |

## Regression tests (behaviour that must not break)
| Id | Behaviour at risk | What in this plan could break it | Guard (golden, fixture, assertion) | Test file | Phase |
| --- | --- | --- | --- | --- | --- |
| RT-01 | | | | | P1 |

## Other test types
<Integration (IT-), contract (CT-), end-to-end (E2E-), visual (VS-), load, and money verification (PV-, required when the plan touches money: riskiest invariant, property-based test, rerunnable check). Omit a type only with a one-line reason.>

## Per-phase exit criteria
| Phase | Ids that must be green before the phase merges |
| --- | --- |
| P1 | UT-01, RT-01 |

## Test-first note
<Which phases write tests before code, and why any do not.>
