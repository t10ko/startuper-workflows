---
name: implement
description: >-
  Use when the owner types `/implement <spec>` on a specification that is
  `Status: Approved` and `Readiness: Engineering-ready` — never on any other
  trigger, and never picked proactively. This session is the build's lead on
  every host: it cuts the spec into a short task list, keeps every free
  worktree slot busy with `sdd-implementer` builders, merges each finished
  task into the run branch with quick checks, fixes a blocking problem in
  the task that hits it and holds every other finding, catches up with
  main, runs one `code-review-fix-loop` over the whole change whose one
  quick fix wave fixes the held findings, and opens the pull request.
  Defaults: no halting on a fixable stop, no asking what it can decide,
  every admitted finding that belongs to the run fixed in it;
  `--allow-stop`, `--allow-ask`, `--allow-defer` opt out.
argument-hint: "<spec> [<spec> <spec>] [--allow-stop] [--allow-ask] [--allow-defer]"
---

# implement

`/implement` is the one path from an approved specification to an open pull
request. The session that receives the command is the run's **lead**, on
every host: it decides, dispatches, merges, and lands. There is no engine
script and no planner agent — builders build, scripts lease worktrees and
guard the push, and the lead does everything in between.

## When this skill runs

A run starts only from the owner's own typed `/implement <spec>` command,
naming one to three specs; refuse every other trigger. Before anything else,
read each named spec and confirm it carries both `Status: Approved` and
`Readiness: Engineering-ready`. If either is missing, stop and name which
one, and the next action (approve the spec, or finish its readiness work).
Then admit the group, before any branch, record or worktree exists, by
checking all three refusal conditions and deriving the names
(`references/run-start.md`): more than three specs or a repeated path, a
spec not approved and engineering-ready, or a spec already in another run
(this file's "When this skill runs" and "Grouping checks" sections, and
`references/run-start.md`). A refused group stops the run; choosing a
different group is the owner's call. A spec written by a retired planning
flow still runs: the owner pastes the steering note from
`references/old-spec-handoff.md` after the command, and the run replans its
task split and tests under the current rules. *Standalone degradation:
upstream runs these checks with `implement_run.py admit`; here the lead
performs them and derives the slug and alias map directly.*

## Grouping checks

A group is one run: one branch, one task list, one review, one pull request,
so a spec that cannot ship with the others does not belong in it. The owner
chooses the group; the lead confirms all three at admission:

- **(a) No spec in the group needs another's result.** A spec may cite
  another member's file or a function it defines; only a result that has to
  exist before the spec can build is a dependency, and admission does not
  judge it: the lead does, here.
- **(b) Same area.** Files the specs share get one owning task instead of
  merge conflicts; the plan check's one-owner-per-file rule enforces it once
  the list is cut.
- **(c) Fine to ship together.** One stuck spec holds the others: no spec is
  ever dropped or carved out of a running group, and a stuck task follows the
  same rules and modes as in a single-spec run.

A group's larger total fills more build tasks at the unchanged size floor,
which is why it exists; a group that fails any check runs as separate runs.

## Execution modes

Three behaviors are on by default. Each opt-out flag turns one off for the
whole run, and the run's task file records the mode once, at run start, so
a resume keeps it.

| Default behavior | Opt-out flag | What the flag restores |
|---|---|---|
| **Never halts on a stop it can fix.** A blocked builder, a merge conflict, a red check, or a full slot pool is diagnosed and fixed, and the work goes on. | `--allow-stop` | Every such stop halts and is reported to the owner. |
| **Never asks what it can decide.** Every open question and every spec correction is decided by the lead with its best engineering judgment — root-cause fixes, clean typing, MVP contracts, no shims — and each decision goes into the final Decisions Table. | `--allow-ask` | Open questions go to the owner in one batched question, and a spec correction that is hard to undo is asked first. |
| **Fixes every admitted finding that belongs to the run.** A finding `references/finding-admission.md` admits is fixed inside the run when it lies in a file the run changed, the run broke it, it is serious, or it is a carried note the run picked up — unless its fix waits on work not yet on main; any other is carried to the ledger. | `--allow-defer` | Only what the run broke and serious problems are fixed; older defects in the run's own files and picked-up notes are carried too. |

No mode waives a hard invariant (below).

## The run, start to finish

1. **Start or resume** — admit the group, then branch, run record,
   integration worktree, and task file (`references/run-start.md`).
2. **Cut the task list** — one list across every spec of the group: one
   small `contracts` task first, then a few big build tasks that start together and fill every slot, every file owned
   by exactly one task, each task with its own finish line; the plan check
   must pass before any builder starts (`references/build-loop.md`).
3. **Build with every slot busy** — whenever a worktree slot is free and a
   task is ready, a builder starts on it in the same turn; each finished
   task merges into the run branch with quick checks
   (`references/build-loop.md`). A problem that stops a task is fixed in
   place by the task that hits it; every other finding is recorded and
   held for the review's one fix wave, and nothing is dispatched for it
   during the build (`references/finding-admission.md`).
4. **Catch up with main** — merge `origin/main` into the run branch, run
   the merge quick checks, then run the scoped commit-gate checks over the
   run's changed files once (`references/main-sync.md`).
5. **Review and fix once** — one `code-review-fix-loop` over the run's
   whole change: the lead hands it every finding the build held, it dedupes
   and judges them together with its reviewers' findings, and fixes the
   admitted ones in one quick wave of a few file-disjoint batches sized by
   the fix-batch band, never one fixer per finding; what that wave turns up is
   carried, never fixed, and its closing verification — the project's
   verify command (`[project] verify_cmd` in `.agents/config.toml`) — is
   the run's one full verification
   (`references/landing-and-pr.md`).
6. **Land** — record the verified commit, scan for secrets, push, open the
   pull request, write the ledger notes, release the worktree
   (`references/landing-and-pr.md`).

## Slots are never left idle

The slot count is the per-run worktree cap — `.agents/config.toml`'s
`[worktrees] max_concurrent`, enforced by the lease script
(`python3 .agents/scripts/worktree_acquire.py status --run plan/<run-slug>`
reports it).
**Whenever a slot is free, the lead fills it in the same turn**, in this
order: a ready task, then the review loop's next fix batch. A slot stays empty only when nothing is ready, and the lead
then writes one line to the task file's log naming what every waiting task
waits on. Build tasks wait only on the `contracts` task, so slots sit empty only
before it merges and after the last build task finishes; a cut that leaves
them empty otherwise fails the plan check and is redone
(`.agents/rules/sizing-agent-work.md` §3.3).

## Builders run in the background

Every builder and fixer dispatch is a background dispatch
(`run_in_background: true` on Claude Code; the equivalent background flag of
the host's subagent tool on ZCode), and the lead never holds a turn open on
a builder — no
blocking agent call, no waiting on a result. Only a turn's final message
reaches the owner, so a blocking dispatch is the run gone silent: the
chat loads for the whole build and no bar can render. Dispatch the wave,
close the turn with the `progress-report` bar and stop calling tools, and
let each completion notification open the next turn — harvest, merge,
refill the freed slot, close with a bar. A turn ends only with builders
in flight or the run finished; the Agent-tool hook refuses a blocking
`sdd-implementer` dispatch outright.

## Progress

Invoke the `progress-report` skill at the end of every turn that changes
the run's state — a dispatch, a merge, a finding, a phase change. Its
numbers come from the run's task file (`references/run-state.md`).

## References

- `references/run-start.md` — starting or resuming a run.
- `references/run-state.md` — the run record, the task file, and the
  worktree lifecycle.
- `references/build-loop.md` — cutting tasks, filling slots, briefs,
  merging, and holding findings for the end.
- `references/finding-admission.md` — which ending every finding gets:
  fixed, refused, or carried to the ledger.
- `references/main-sync.md` — catching up with main.
- `references/landing-and-pr.md` — the review loop, verification, the push,
  the pull request, and the final report.
- `references/old-spec-handoff.md` — the steering note for a spec written
  by a retired planning flow.

## Hard invariants no run overrides

- **No execution mode waives an invariant.** The defaults move judgment from
  the owner to the lead; they never pass a red check and never skip
  anything below.
- **No dispatch overrides what an agent type runs on.** Every dispatch
  passes only its agent type; the type's own definition is the whole
  mechanism.
- **No dispatch blocks the lead's turn.** Builders and fixers run as
  background dispatches; a turn ends with builders in flight or the run
  finished, never held open on a builder's result.
- **One task per builder, one writer per worktree.** A builder carries
  exactly one task and returns; only the lead writes the integration
  worktree.
- **Consent gates are never overridden.** The one stated exception is the
  ledger writes this invocation authorizes
  (`.agents/rules/findings-go-in-decision-notes.md`).
- **Worktrees move only through `.agents/scripts/worktree_acquire.py`.**
  Release is always durability-gated — nothing uncommitted is ever
  discarded.
- **The secret scan is a hard stop.** A match halts before any push, named
  by file and line to the owner, never by value.
- **The main checkout is never committed.** Every commit lands in a
  worktree — the run's integration worktree or a task's.
