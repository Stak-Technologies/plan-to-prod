# `02-test-strategy.md`: what goes in it

Part of the dev-plan skill. Write this once the plan names concrete functions, files and behaviour
at risk. Another engineer (or agent) should be able to write the tests from this file without
guessing. The skeleton is [templates/02-test-strategy.md](templates/02-test-strategy.md).

## Sections

**Scope.** What the plan changes; point at the phases in `01-inventory.md`.

**Unit tests (UT-).** For each new or materially changed piece of pure logic (parsers, validators,
calculations, transforms):
- id, target file and function
- why a unit test (not integration), one line
- cases as input → expected output, including empty input, boundaries and error paths
- exact test file path, and the phase that writes it

**Regression tests (RT-).** For each existing behaviour the plan could break (an API response shape,
a saved file format, a sort order, a computed count):
- id, the behaviour at risk, and what in this plan could break it
- the guard: a golden file, a fixture path, or an explicit assertion
- exact test file path, and the phase that writes it

**Money verification (PV-).** Required when the plan touches money (amounts, totals, splits, taxes,
balances). For each:
- id (e.g. PV-01), and the riskiest invariant named in one sentence (e.g. the split parts always
  sum to the original total, to the cent)
- a property-based test that checks the invariant over generated inputs (many random amounts,
  counts and rounding cases), not a handful of hand-picked examples
- a rerunnable check left in the repo: exact test file path in the tree your CI runs, so the
  invariant is re-checked on every later change
- the phase that writes it

**Other test types.** Integration (IT-), contract (CT-), end-to-end (E2E-), visual (VS-),
load. Leave a type out only with a one-line reason.

**Per-phase exit criteria.** For each phase, the test ids that must be green before it merges.

**Test-first note.** Which phases write tests before the code, and why any do not.

## Unit versus regression

- **Unit** covers *new* logic. Name concrete input and output pairs.
- **Regression** covers *existing* behaviour next to the change. Name the failure it guards against.

## Rules that make tests worth having

- **No skipped tests.** A test that no longer applies is deleted, with the reason in the commit.
  A test blocked by a missing environment (database, local service) means the environment needs fixing.
- **Mock only what you do not own.** Mock a third-party API, the clock or the network, never your
  own code to make a failing test pass.
- **Every I/O boundary gets a real test.** Database, HTTP client, file system: test against a real
  local instance, a stub server or a temporary folder. A mock is not coverage of the boundary.
- **External formats get a contract test.** If another system sends or receives data in a format
  you do not control, assert the shape against a sample captured from that system.
- **Known-good outputs get a golden test.** If a transformation has a correct output on record,
  compare new output against it exactly.
- **Assert the contract, not "it ran".** A test that only checks nothing was thrown would stay green
  if the behaviour were wrong.

## Money verification: credit

The `PV-` step is adapted from the property-verification ideas in Lauren Tan's pstack for Cursor (<https://github.com/cursor/plugins>).

## When a test fails

1. Read the failure and understand it; do not guess.
2. Fix the code, or fix the test if the code is right and the assertion was wrong.
3. If neither fits, stop and ask. Never silence a failing test.
