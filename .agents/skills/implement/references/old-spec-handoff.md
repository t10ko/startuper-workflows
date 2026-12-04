# Handoff for specs written by the old `/spec` flow

A spec written before the entry-point flow has no `Entry:` segment on its
acceptance criteria. `implement_run.py admit` refuses it, listing those AC ids
and saying to return the spec through `/spec`; the owner returns it there,
where each `Entry:` is authored and the spec is approved again. No script
writes `Entry:` lines, and no run starts on such a spec.

A spec that does carry `Entry:` on every AC may still hold what the old flow
wrote of its own: a task split, a test plan, a verification cadence — things
the current skill owns. Paste the steering note below after the
`/implement <spec>` command when starting a build on such a spec. It
re-points the run at the current rules for everything they own, so the spec
supplies WHAT to build and the skill supplies HOW.

## The steering note

```text
This spec was written by the old /spec flow. Take WHAT to build from it
(scope, requirements, acceptance criteria, decisions, contracts); take HOW
to cut, test, review and verify only from the current skill and rules.
Record every adjustment below as a Decisions row; never edit the spec file
during task cutting or building (only the landing `mark-built` step writes
`Status: Built`, which supersedes any legacy `Status: Implemented` check and
is refused upfront by `admit` with `"already built"`).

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
   item starts" wording, retired launcher and run-record scripts, pins,
   items and test jobs. Each builder writes its failing test first inside
   its own task.
5. Retire on rewrite: each task deletes or migrates the tests of behavior
   it replaces (.agents/rules/test-suite-hygiene.md §1). If the spec has
   no Suite-cost delta line, compute net tests and net runtime delta at
   landing and put them in the PR body.
6. Ignore anything in the spec about review rounds, per-group reviews,
   verification cadence, or agent tiers; the skill owns those.
7. If the spec changes a stored data shape, ship the migration and its
   test in this run; running it on live persisted data happens at landing.
```

## Why the note shrinks over time

Earlier versions of this note also had to override the old sizing
contradictions (a shared contract under the floor, filling idle slots),
ask for `forecast → actual` lines, and ask for ledger dedup before `add`.
Those are rules now — `sizing-agent-work.md` §3 and its plan check,
`run-state.md`'s Lines column, and `finding-admission.md` §5 — so the note no
longer carries them. If a future flow change moves another HOW-decision into
the rules, delete its line here in the same diff.
