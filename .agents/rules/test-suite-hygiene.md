---
trigger: glob
globs: "tests/**"
paths:
  - "tests/**"
---

# Test-suite hygiene — retirement, cost budget, and justification

Single canonical owner of three obligations that keep the suite from
re-bloating. Established 2026-10-04 after a suite grew 3.5x in two months
with no retirement path.

## 1. Retire on rewrite — never accumulate

A change that replaces existing behavior MUST delete or migrate the tests of
the superseded behavior in the same diff — the testing analog of
`.agents/rules/migrate-projects-never-shim.md`. A rewrite that lands new
suites while the old ones survive is a defect: the review loop rejects it.
"Migrate" means the surviving test carries the old assertions that still
hold, under the new contract's name — not a copy.

## 2. The cost line — net-zero suite budget by default

Every PR/spec states its suite-cost delta: net test-count and net suite
runtime (approximate, from the runner's report). A positive delta beyond a
stated threshold requires either paired retirements in the same change or
an explicit owner waiver recorded in the spec. This makes suite growth a
review-time decision instead of a surprise after the run.

## 3. Justified tests — no tests written for writing tests

- **Stated-failure contract:** every new test's docstring completes the
  sentence "Fails when ⟨specific behavior change⟩". A test whose author
  cannot complete that sentence does not ship.
- **Recorded red:** a new test must have been observed failing for its
  stated reason before it lands (the process already demands red-first;
  asserting it without the recorded observation is a defect).
- **No tautologies:** tests that assert their own setup, test a mock instead
  of the behavior, or snapshot without a stated invariant are rejected in
  review — same discipline as the anti-pattern blacklists.
- **Traceability:** every test file's header names its owning spec or
  requirement, so orphaned suites are findable at the next rewrite.

## Enforcement

- Review: the code review loop checks the cost line and the stated-failure
  docstrings like it checks any other pinned contract.
- Periodic: per-directory mutation scoring (a test that kills no mutants its
  siblings kill is a deletion candidate with evidence), heaviest families
  first, results filed as deletion menus for owner sign-off.
