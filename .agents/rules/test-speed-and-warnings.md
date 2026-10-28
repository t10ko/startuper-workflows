---
trigger: glob
globs: "tests/**"
paths:
  - "tests/**"
---

# Test Speed and Warnings

Why fast, cheap tests matter: `.agents/references/test-admission-gate.md`,
`.agents/rules/sizing-agent-work.md`. This states the obligation only.

- A test stays as fast as possible.
- A test never waits on real wall-clock time when a fake clock, an
  injectable event, or an equivalent stand-in proves the same behavior; a
  new real sleep or real wait under `tests/` is a defect, and an existing
  one is converted or exempted with a one-line reason.
- A test uses the smallest input that proves the behavior.
- After a run, judge slowness by processor time and by waiting time on an
  idle machine — never by clock time alone on a busy one.
- A full-suite run stays fast enough that nobody skips running it; when a
  change pushes it past that, that change fixes or removes the named
  contributors rather than normalizing the slowness.
- A test a change adds or edits, if it is measurably slow, is made faster,
  or the reason it cannot be is stated in that change's report to the
  owner. This obligation covers only a test a change adds or edits; it
  does not, by itself, require auditing every existing test.
- A warning fails a test. A new warning is fixed at its source; an ignore
  entry is added only with a concrete, stated reason recorded beside it.
