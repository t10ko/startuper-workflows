Run-start reference for the `/implement` skill: the names a run uses, how a
fresh run is set up, and how a resume picks up where the last session
stopped.

## The names a run uses

- **Run slug:** printed by `implement_run.py admit` (`SKILL.md`, "When this
  skill runs"). The specs are ordered by date prefix, then stem; the slug is
  the first spec's stem without its `YYYY-MM-DD-` prefix, plus
  `-plus-<n-1>` for a group of n —
  `docs/specs/2026-09-26-example-change.md` alone gives `example-change`,
  and with two more specs `example-change-plus-2`.
- **Aliases:** `a`, `b`, `c` in that same order. Every id the task list,
  the briefs and the packets cite is written with its alias (`a:AC-001`),
  because every spec numbers its ids from 001.
- **Run branch:** `plan/<run-slug>`, checked out in the integration worktree
  `.agents.worktrees/<run-slug>`.
- **Task `T-nn`:** branch `sdd/<run-slug>-t<nn>`, worktree
  `.agents.worktrees/<run-slug>-t<nn>`.
- **Run folder:** `docs/runs/build-runs/<run-slug>/` in the main checkout
  (git-ignored) — the task file `tasks.md`, the task briefs under `briefs/`,
  and the builders' notes under `notes/` (`references/run-state.md`).

A second `/implement` on the same specs (in any order) resolves to the same
names: **it resumes, it never restarts.** Check ownership as described below before using an existing run. Fresh admission (`admit`) refuses a `Built` spec
with `"already built"` before any finished-run check, validates every
`**Realizes:**` target (the decision note exists, its status is `accepted` or
`partly built`, and every named `D<n>` decision id exists in the note),
validates `**Depends on:**` (every prerequisite spec is `Built`), and refuses
a spec already in another run folder's header, so a spec builds in one run
only.

## Check the specs' citations

Run this once per spec:

```bash
python3 .agents/scripts/spec_staleness.py <spec-path>
```

- **exit 0** — every file the spec cites is unchanged since its anchor;
  trust its citations.
- **exit 1** — re-read the files it names as changed before cutting tasks.
  A citation that no longer holds is a spec correction the lead makes under
  the run's mode (`SKILL.md`, Execution modes), never a reason to stop.
- **exit 2** — the spec's anchor commit is unknown to this repository; stop
  and tell the owner the spec must be re-anchored.

## Check for an existing run

Before fresh admission, look for the run record at its derived slug (for spec-backed lean, look for the lean checkpoint). If either exists for this slug, prove the current invocation's ownership before using saved modes, PRs or SHAs:

```bash
python3 .agents/scripts/spec_workflow.py check-claim --owner <stable-session-or-queue-job-id> --mode <implement-or-lean> --spec <spec>
```

Repeat `--spec` for every requested member. Use the actual host conversation ID or parent-supplied queue job owner and the requested build mode. The check reads the admission claim without admitting against current main. It requires the same owner, mode and complete set of canonical paths. Also match the task file's `Specs:` group or the lean checkpoint's owner and group to the invocation. On a missing, incomplete or conflicting claim or mismatched record, stop and preserve it. The branch alone supplies no authority to resume or to acquire a fresh claim over saved work.

`python3 .agents/scripts/plan_run_record.py show --branch plan/<run-slug>`:

- **Neither a run record nor a lean checkpoint exists** — use fresh admission before creating a recorded run or starting a lean build.
- **`Run status: InProgress` and the task file exists** — resume (below).
- **`Run status: InProgress` and no task file** — a stale record from an older
  engine with no task file. Stop and tell the owner the record must be
  removed; never adopt it.
- **`Run status: Finished`** — this spec already has a completed run. Ask the
  owner what they want instead of restarting it. (A finished spec named in a
  new group never reaches this point: `admit` refuses it.)

## Fresh run

1. `git fetch origin main`, then `git branch plan/<run-slug> origin/main`.
   On a name collision with an existing branch, stop and report it — never
   reuse or overwrite a branch.
2. Note the base: `git rev-parse plan/<run-slug>`.
3. Create the run record **before** acquiring the integration worktree — the
   lease script reads it to exempt that worktree from the per-run cap:
   `python3 .agents/scripts/plan_run_record.py create --branch plan/<run-slug> --worktree .agents.worktrees/<run-slug>`
4. Acquire the integration worktree, then bootstrap it
   (`references/run-state.md`, Worktree lifecycle):
   `python3 .agents/scripts/worktree_acquire.py acquire --name <run-slug> --branch plan/<run-slug> --run plan/<run-slug>`
5. Write the task file's header — the `Specs:` line `admit` printed
   (`a=<path>, b=<path>`), base, mode, `Profile:`, `Phase: tasks` and required
   `Workflow: groups-v1` — then cut
   the task list (`references/build-loop.md`); cutting the task list is done
   directly by the lead and never delegated to a subagent. `Profile: flash`
   when the host is Antigravity or OMP launched with the `zai` or
   `gemini` provider profile under `.omp/profiles/`
   (`.agents/rules/host-app-detection.md`, `.agents/rules/model-assignment.md`),
   `Profile: claude` otherwise; the lead decides it here once and never changes
   it; a task record in an older format is refused, and the owner converts or
   discards it, never a silent runtime conversion.
6. Record the lead. `.agents/rules/model-assignment.md` rule 8 owns what
   the lead runs on for the whole run, and no step of any run switches it by
   hand. Write one Log line, `lead: <what the host reports>`, or
   `lead: unreadable` when the host does not expose it. On OMP, read the
   `default` role of the profile the session launched with
   (`.omp/profiles/<provider>.yml`); when the host reports something else,
   the run-start report shows both values side by side and the run proceeds
   with nothing changed.
7. Pick up the ledger: list the carried notes near every file the task list
   owns —
   `python3 .agents/scripts/carried_findings.py --root .agents.worktrees/<run-slug> near --files <owned files>`
   — and handle each one under `references/finding-admission.md` section 5.

## Resume

After the claim and record match, `Phase: landing` resumes directly without `admit` or `handoff`, including when main marks the spec `Built`. Read the saved mode and the run record's PR URL, verified SHA and secret-scan SHA. Finish the published PR under `landing-and-pr.md`. If publication was interrupted before recording its URL, inspect the PR for this repository, base, branch and verified SHA before creating or updating one. Continue incomplete closeout from actual main even after the implementation checkout has been released.

Read the task file's canonical state and `Phase:` under `SKILL.md`'s Lifecycle
contract; never treat a clean branch or commits beyond the run tip as proof
that a builder finished or that its source passed complete group checks.

Reconcile each durable publication intent against its exact candidate evidence
and the actual Git reference before accounting or cleanup; an already
published group is not reapplied, reset or credited twice.

For source-prepared members, retain exact start/source pins and local outcomes,
then pin dependents, park or verify the complete group; for paused building
members, preserve edits and revalidate every prerequisite/pin before continuing
the same worktree; stale pins require explicit repair/replan, never silent
reset, rebase or discard.

Published groups derive member `merged` status; fill every free slot with
ready work and continue from the recorded phase without rebuilding published
work; a usage-limit pause costs no failed-builder dispatch. In
`Phase: review`, the task file's `Review:` line says whether the one review
round was already dispatched: once it was, resume at its fix phase
(`code-review-fix-loop`, Step 4) from the reports on disk, and re-dispatch
only a lens whose report is missing, as the same round, never as a new one.
