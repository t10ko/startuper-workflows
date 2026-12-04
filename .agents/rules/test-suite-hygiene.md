---
trigger: glob
globs: "tests/**,test/**,**/__tests__/**,**/*.test.*,**/*.spec.*,**/*_test.*"
paths:
  - "tests/**"
  - "test/**"
  - "**/__tests__/**"
  - "**/*.test.*"
  - "**/*.spec.*"
  - "**/*_test.*"
---

# Test-suite hygiene — retirement, cost budget, and justification

Single canonical owner of three obligations that keep the suite from
re-bloating. The spec template and builder briefs carry the mechanical hooks.

## 1. Retire on rewrite — never accumulate

A change that replaces existing behavior MUST delete or migrate the tests of
the superseded behavior in the same diff — the testing analog of
`.agents/rules/migrate-projects-never-shim.md`. A rewrite that lands new
suites while the old ones survive is a defect: the review loop rejects it.
"Migrate" means the surviving test carries the old assertions that still hold,
under the new contract's name — not a copy.

## 2. The cost line — retire first, then grow, and keep the suite fast

Every spec applies this discipline rather than letting test cost creep upward:

- **Retire first.** Before adding new tests, retire tests in the changed area
  that no longer earn their place: tests of superseded behavior (§1); old-style
  tests written per file, function or private helper instead of per flow or
  failure case (`.agents/references/test-admission-gate.md`); tests that make
  no sense (§3); and tests whose assertion a surviving test or a new scenario
  already proves.
- **Then grow.** New tests follow the admission gate; a new case that takes
  an existing test's path joins that test as a variant instead of a new test.
- **State the line.** Every PR/spec states its suite-cost delta: retired tests
  and runtime, added tests and runtime, speed-ups, and the net delta from
  measured durations. Aim for net-zero or faster; any notable positive delta
  requires paired retirements or an explicit owner waiver in the spec.

## 3. Justified tests — no tests written for writing tests

- **Stated-failure contract:** every new test's docstring completes the
  sentence "Fails when ⟨specific behavior change⟩". A test whose author
  cannot complete that sentence does not ship.
- **Observable assertion and meaningful red:** checks 1–2 of
  `.agents/references/test-admission-gate.md`.
- **No tautologies:** tests that assert their own setup, test a mock instead
  of the behavior, or snapshot without a stated invariant are rejected in
  review — same discipline as the anti-pattern blacklists.
- **Traceability:** every test file's header names its owning spec or
  requirement, so orphaned suites are findable at the next rewrite.

## Enforcement

- Review: the code review loop checks the cost line and the stated-failure
  docstrings like any other pinned contract.
- Periodic: per-directory mutation scoring (a test that kills no mutants its
  siblings kill is a deletion candidate with evidence), heaviest families
  first, results filed as deletion menus for owner sign-off.
