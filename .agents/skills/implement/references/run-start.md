Run-start reference for the `/implement` skill: the names a run uses, how a
fresh run is set up, and how a resume picks up where the last session
stopped.

## The names a run uses

- **Run slug:** derived at admission (`SKILL.md`, "When this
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
names: **it resumes, it never restarts.** Admission refuses a spec already in
another run folder's header, so a spec builds in one run only.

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

Read the run record at `docs/runs/plan-runs/plan-<run-slug>.md` (parse its
fields with `agentic_workflows.plan_run_state.parse_plan_run_state`):

- **No record (no file)** — a fresh run; continue below.
- **`Run status: InProgress` and the task file exists** — resume (below).
- **`Run status: InProgress` and no task file** — a record of the retired
  parallel-SDD engine, whose tooling left with it. Stop and tell the owner
  the record must be removed; never adopt it.
- **`Run status: Finished`** — this spec already has a completed run. Ask the
  owner what they want instead of restarting it. (A finished spec named in a
  new group never reaches this point: admission refuses it.)

## Fresh run

1. `git fetch origin main`, then `git branch plan/<run-slug> origin/main`.
   On a name collision with an existing branch, stop and report it — never
   reuse or overwrite a branch.
2. Note the base: `git rev-parse plan/<run-slug>`.
3. Create the run record **before** acquiring the integration worktree — the
   lease script reads it to exempt that worktree from the per-run cap:
   write it with `agentic_workflows.plan_run_state.write_plan_run_state` at
   `record_path_for_branch("plan/<run-slug>")`, with `Run status: InProgress`,
   the branch, and the integration worktree path
   (`.agents.worktrees/<run-slug>`) filled in
   (`references/run-state.md`). *Standalone note: upstream writes this
   record with `plan_run_record.py`; the runtime module is this repository's
   equivalent, and the protected-path guard refuses direct file edits to the
   record for the same reason.*
4. Acquire the integration worktree, then bootstrap it
   (`references/run-state.md`, Worktree lifecycle):
   `python3 .agents/scripts/worktree_acquire.py acquire --name <run-slug> --branch plan/<run-slug> --run plan/<run-slug>`
5. Write the task file's header — the `Specs:` line
   (`a=<path>, b=<path>`), base, mode, `Phase: tasks` — then cut the task
   list (`references/build-loop.md`).
6. Pick up the ledger: list every note under `docs/decision-notes/carried/`
   whose related files share a folder with a file the task list owns, and
   handle each one under `references/finding-admission.md` section 5.
   *Standalone degradation: upstream lists these with
   `carried_findings.py near`; here the lead searches the note files
   directly.*

## Resume

Read the task file; its `Phase:` line says where the run stands. Then, for
every task marked `building`:

- its branch holds commits beyond the run branch and its worktree is clean —
  the builder finished; merge it (`references/build-loop.md`);
- otherwise — dispatch a fresh builder on the same brief; its `Resume:` line
  makes it finish only what the worktree still lacks.

Tasks marked `merged` are done. Fill every free slot and continue from the
recorded phase; nothing that already merged is built again. In
`Phase: review`, the task file's `Review:` line says whether the one review
round was already dispatched: once it was, resume at its fix phase
(`code-review-fix-loop`, Step 4) from the reports on disk — never a second
review round.
