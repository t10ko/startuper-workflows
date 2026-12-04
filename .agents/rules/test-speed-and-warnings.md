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

# Test Speed and Warnings

- A test stays as fast as possible.
- **New/expanded cases must be effectively instant**, including setup/cleanup;
  ACs and faster totals grant no exception. Use the narrowest public API and
  in-process data: no installation copies, repeated repositories/worktrees,
  nested runners or subprocess flows when an in-process call proves the same
  contract.
- Separate decisions/I/O through production interfaces and supported DI;
  never internal monkeypatches, hand-rolled Git simulators or mock tautologies.
  Measure cases before acceptance; report shared startup separately; redesign
  unnecessary work. Product-required I/O runs only in named, separately
  reported operational commands; never rename, mark, or move tests to hide cost
  or claim unchanged coverage.
- Never wait on real wall-clock time; use a fake clock, injectable event or
  stand-in. A new real sleep or real wait under `tests/` is a defect, and an
  existing one is converted or exempted with a one-line reason.
- Use the smallest input that proves behavior; mark whole-tree scans explicitly
  when a project isolates them.
- Judge slowness by processor time and idle-machine waiting time, never
  busy-machine clock time alone.
- Keep the full suite fast enough that nobody skips running it; when a change
  pushes it over the project's suite budget, fix or remove the named
  contributors rather than normalizing the slowness.
- Redesign new/expanded slow cases before acceptance without waivers; for old
  cases a change adds or edits, make them faster or state the reason. No
  unrelated audit is required.
- A warning fails a test; each new warning is fixed at its source, and any
  ignore entry records a concrete reason beside it.
