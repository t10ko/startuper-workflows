# Handoff for specs written by a retired planning flow

A spec written by a retired planning flow (this repository's earlier
`/task-spec` or `/detailed-plan` skills, or upstream's pre-2026-10 `/spec`)
may carry its own task split,
test plan, and verification cadence — things the current skill owns. Paste
the steering note below after the `/implement <spec>` command when starting
a build on such a spec. It re-points the run at the current rules for
everything they own, so the spec supplies WHAT to build and the skill
supplies HOW.

## The steering note

```text
This spec was written by a retired planning flow. Take WHAT to build from it
(scope, requirements, acceptance criteria, decisions, contracts); take HOW
to cut, test, review and verify only from the current skill and rules.
Record every adjustment below as a Decisions row; never edit the spec file.

1. Tasks: ignore any task list, item ids, parallel groups, phases, or
   file-by-file plan in the spec and cut from scratch (build-loop.md,
   sizing-agent-work.md §3). This holds for a spec of the old flow only: a
   new-format spec's Build hints may list labeled, non-binding groups of
   requirement ids with rough line counts, and those groups are input to the
   cut, never a task list. The spec has no line forecasts: forecast each
   file from the grounding artifact's inventory plus `wc -l` / `rg -c` on
   the regions it changes, never by reading whole files.
2. Tests: re-plan from the acceptance criteria by flow
   (.agents/references/test-admission-gate.md): one test per flow's main
   path, one per distinct failure case, value variants as parameter rows.
   A separate "Test plan" section in the spec is input for finding
   scenarios, never a list of tests to write. Group the criteria into
   flows before cutting, and give one flow's criteria to one task. Where
   consolidation leaves a criterion's `Check:` naming a test that will not
   exist, add one Decisions row per flow naming its criteria and the
   shared check command; briefs and acceptance checks use that command.
3. Every brief states `Integration test decision: REQUIRED | NOT REQUIRED`
   with a one-line reason.
4. No test-writer and nothing pinned: ignore any "seen failing before its
   item starts" wording, the retired tooling's launcher and run-record
   scripts, pins, items and test jobs. Each builder writes its failing test
   first inside its own task.
5. Retire on rewrite: each task deletes or migrates the tests of behavior
   it replaces (.agents/rules/test-suite-hygiene.md). State the net
   test-count delta of the change in the spec's cost-delta line, or compute
   it at landing and put it in the PR body.
6. Ignore anything in the spec about review rounds, per-group reviews,
   verification cadence, or agent tiers; the skill owns those.
7. If the spec changes a stored data shape, ship the migration and its
   test in this run (.agents/rules/migrate-projects-never-shim.md); running
   migrations against real data is never part of this run.
```

## Why the note shrinks over time

Earlier versions of this note also had to override the old sizing
contradictions (a shared contract under the floor, filling idle slots),
ask for `forecast → actual` lines, and ask for ledger dedup before writing
a carried note. Those are rules now —
`sizing-agent-work.md` §3, `run-state.md`'s Lines column, and
`finding-admission.md` §5 — so the note no longer carries them. If a future
flow change moves another HOW-decision into the rules, delete its line here
in the same diff.
