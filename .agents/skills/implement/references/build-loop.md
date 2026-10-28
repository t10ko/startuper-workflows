Build-loop reference for the `/implement` skill: how the lead cuts the task
list, keeps every slot busy, briefs builders, merges finished tasks, and
holds every finding for the review's one fix wave.

## Cut the task list

Read each spec's requirements, acceptance criteria, and Build hints once —
the Build hints name the shared contracts to build first and the files many
requirements touch, and may list requirement groups with rough line counts,
which are non-binding input to the cut — and each spec's grounding artifact's
file inventory (`docs/specs/grounding/<spec>.md`), since a spec itself
carries no file inventory — then write one task list across all the specs of
the group, every task into the task file before dispatching any
(`references/run-state.md`). The cut follows
`.agents/rules/sizing-agent-work.md` §3, and the lead self-checks it before
any builder starts:

- **Few, big build tasks.** A shared contract, renamed symbol, or moved file
  goes into the one `contracts` task, which depends on nothing; every `build`
  task may need that task and nothing else, so all of them start together;
  the small last step that connects them is the one `wiring` task (§3.1,
  §3.2).
- **Join to reach the size floor:** first the task that reads the same files,
  then unrelated leaf work; work that needs another build task's result
  joins that task (§3.2).
- **One file, one owning task, listed exactly.** `Owns` names every file the
  task changes — never a pattern — and marks each file it removes
  `(delete)`, so the check counts those lines (§3.1, §3.2).
- **A test and the code it proves are one task**, and **every task has its
  own finish line:** the specs' `Check:` commands for the acceptance criteria
  it delivers, plus a narrow test command (§3.2, §3.4). **Every Acceptance
  cell is alias-qualified** — `a:AC-001, b:AC-002`, a range keeping one
  alias (`a:AC-001..003`), a contracts or wiring task with no criterion
  writing `-` — because each spec numbers its ids from 001; the plan check
  fails a bare id, an unknown alias, or an id with no `Check:` line, and
  no packet is written until it passes.
- **Plan from the check, then pass it:** walk each task's counted lines and
  the simulated slots against §3's rules; every problem is fixed before any
  builder starts — when the simulation fails, move whole files from the
  longest build task to the shortest (§3.3). No packet can be written, and
  so no builder dispatched, until the check passes. *Standalone degradation:
  upstream enforces this with `implement_run.py plan-check`; here the lead
  performs the check directly.*

Then set `Phase: build`.

## Fill every free slot

At the start of every turn, and after every harvest or merge:

1. Read the run's state from the task file: the phase, the ready tasks
   (every task in their `Needs` has merged and no building task owns one of
   their files), the building tasks, and the free slots — the cap minus this
   run's leased task worktrees
   (`python3 .agents/scripts/worktree_acquire.py status --run plan/<run-slug>`).
   *Standalone degradation: upstream prints this with
   `implement_run.py status`; here the lead reads the task file.* A row that
   names a file only in words is read before it is dispatched.
2. Pick ready tasks, in this same turn: acquire and bootstrap each pick's
   worktree (`references/run-state.md`), write its brief, and dispatch its
   builder as a background dispatch (`run_in_background: true` on Claude
   Code; the equivalent background flag of the host's subagent tool on
   ZCode) — never a blocking call. Issue all of a turn's
   dispatches in one response so they start at once, then verify each
   launch returned an id: a refused launch (account concurrency) is a
   queued pick, re-dispatched one per completion, never counted as in
   flight. Close the turn with the `progress-report` bar and stop calling
   tools; each completion notification opens the next turn to harvest,
   merge, and refill the freed slot. The lead never holds a turn open on
   a builder — no blocking dispatch, no waiting on a result: mid-turn
   text does not reach the owner, so a held turn is the run going silent.
3. A slot left empty while tasks still wait is a stop: it gets one log line
   naming what each waiting task waits on.

## The brief

Write `docs/runs/build-runs/<run-slug>/briefs/T-nn.md`, then dispatch
`sdd-implementer` by its agent type with the brief's absolute path and
nothing else — no pasted spec text (`.agents/rules/sizing-agent-work.md` §4):

```markdown
Task: T-nn (contracts | build | wiring | merge) — <one-line goal>
Worktree: <absolute path>   Branch: sdd/<run-slug>-t<nn>
Spec: <alias>=<absolute path> for each spec the task's ids name —
  requirements <alias:REQ ids>; acceptance <alias:AC ids>; the packet quotes
  them, so open a spec only for a line it does not quote
Grounding: <alias>=<absolute path of docs/specs/grounding/<that spec's file
  name>, one per spec that has one> — for a claim the packet cannot settle
Packet: <absolute path of docs/runs/build-runs/<run-slug>/briefs/T-nn.packet.md>
  — read it before opening any source
  (.agents/references/context-gathering.md)
Personas: docs/USER_PERSONAS.md — for a product-facing task, when the file exists
Owns: <files> — edit only these and their tests
Consumes: <what earlier tasks added: file and symbol>
Blocking: a problem that stops your own checks or work is yours to fix, in
  this task's commit, even in a file outside `Owns` — the smallest fix that
  unblocks you, named on your card's `Not covered:` line; when another
  unmerged task owns that file, end BLOCKED naming it instead
Lines: <the task's forecast changed lines, from its Lines column>
Checks: <the acceptance check commands, then the merge's quick checks over
  the files you changed (below); every one passes at your commit before you
  report SUCCESS>
Tests: <the task's scenario lines from the spec and the narrow test command;
  one test may prove several scenarios of one flow, value variants are
  parameter rows, and no other new test (.agents/references/test-admission-gate.md)>
Integration test decision: <REQUIRED | NOT REQUIRED — one-line reason
  (.agents/references/test-admission-gate.md §6)>
Work kind: <executable behavior | prompt or documentation text>
Resume: if this worktree already holds commits for this task, check them
  against this brief, finish only what is missing, and rerun the checks
Notes: <absolute path of docs/runs/build-runs/<run-slug>/notes/T-nn.md> —
  write it only when you end BLOCKED or FAILED or notice a problem you do
  not fix; at most 20 lines, one line per problem as `file:line — what is
  wrong — the command or quote that proves it`; a fresh builder on this
  task replaces the file, never appends
```

Every path outside `Owns` is absolute, because the specs, their grounding
artifacts, and the run folder live in the main checkout, not in the builder's
worktree. A grounding artifact is its spec's research record — file
inventory, symbol map, and excerpts — which the lead uses to name the
packet's functions; the builder opens it, after
`.agents/references/grounding-freshness.md`'s check, only for a claim the
packet cannot settle.

The code packet is the builder's whole start, so its first edit does not wait
on its own search: the spec requirements and decisions the task's acceptance
lines cite, each quoted section titled with its spec's alias; every named function's full body, the signatures it
relies on, and its callers; an outline of each `Owns` file; and the tests
that call each function with the helpers, constants, and fixtures they use.
It keeps its 120,000-character room and names any section it leaves out
rather than failing, so a task the plan check requires to be big is never
refused for size; the tests go last, so the budget cuts them first.
Before dispatch, the lead writes it against the builder's worktree, naming
every function the task changes or consumes — from the grounding symbol map
and the `Consumes` line — plus every `Owns` file and the task row's
acceptance lines, and runs the plan check over the task list first: a packet
whose first line is not `Plan check: passed` is refused by the builder, and
the lead writes that line only when the check passes. *Standalone
degradation: upstream assembles the packet with
`implement_run.py packet --symbol <file>::<name>`; here the lead reads the
named functions and assembles the document directly.*

A brief whose `Owns` files are prompt, workflow, or documentation text says
so on its `Work kind` line, and the builder skips deep reasoning for it
(`.agents/rules/sizing-agent-work.md` §1).

## Harvest a finished builder

The builder answers with its six-line status card.

- **`SUCCESS`** — merge the task (below).
- **`BLOCKED` or `FAILED`** — read its notes, resolve the cause in the brief
  (a missing contract, a wrong file list, another task's file it must wait
  for under `Needs`, a spec question the lead decides under the run's
  mode), and dispatch a fresh builder on the same worktree.
  At most two fresh dispatches per task; a third failure becomes a finding
  held like any other (below), or a stop under `--allow-stop`.
- **Every finding** on the card's `Not covered:` line or in its notes is
  recorded and held (below); nothing is dispatched for it now.

## Merge a finished task

The lead merges one task at a time, from the main checkout, performing every
step below itself. *Standalone degradation: upstream runs one
`implement_run.py merge --run <run-slug> --task T-<nn>` command that does
these steps and writes the task file's cells; here the lead is that
executor.* Give each check the longest Bash timeout: acceptance commands can
be slow. Keep each check's full output in a file under `logs/`, and read
only a failure's tail.

1. The task worktree must be clean; otherwise the builder did not commit —
   dispatch a fresh builder to commit it.
2. In the integration worktree, merge `sdd/<run-slug>-t<nn>` with
   `git merge --no-ff`. On a conflict, `git merge --abort` so the run branch
   stays exactly as it was, and note the conflicting files — dispatch a
   fresh builder on the task to merge `plan/<run-slug>` into its branch,
   resolve every conflict keeping both sides' intent, re-test, and commit.
3. **Quick checks only.** The builder already passed every test its brief
   names at its own commit, so the merge does not re-run them. Over the
   files the merge changed (`git diff --name-only ORIG_HEAD HEAD`): the
   conflict-marker check, the project's commit-gate quick checks — lint,
   format, and types (for a pre-commit project:
   `SKIP=pytest pre-commit run --files <changed files>`) — then each
   acceptance command the task's row names, read from the `Check:` lines of
   the spec each qualified id names, stopping at the first red. The
   project's whole-project checks run once per turn, after that turn's last
   merge, never after every merge.
4. **Red** — undo the merge (`git reset --hard ORIG_HEAD` in the integration
   worktree, which the worktree-scoped deny-list permits), keep the failing
   tail, and dispatch a fresh builder on the task with that output in its
   brief. **Green** — mark the task `merged`, write its acceptance results
   and its actual changed lines beside the forecast on its row, mark `ready`
   every waiting task whose needs have now all merged, release its worktree
   through `.agents/scripts/worktree_acquire.py`, delete its branch, and
   count the run's free slots. Refill them in this same turn. A release
   failure or a kept branch is a stop to resolve before the next merge.

When the last build task merges, set `Phase: main-sync`
(`references/main-sync.md`).

## Findings wait for the end

The build fixes nothing that was only noticed. Every finding — a card's,
a notes file's, a third failed attempt's, a project lint failure, or a
carried note picked up at run start — is one Findings row with ending
`open`, appended by the lead in the same turn, held for the review's one
fix wave. A finding is one line —
`file:line`, what is wrong, and the proof its finder gave — and a finding
with no proof is not recorded. The lead hands them all to
`code-review-fix-loop` (`references/landing-and-pr.md`), which dedupes and
judges them together with its reviewers' findings and fixes the admitted
ones in a few grouped batches sized by the fix-batch band, never one task or
one fixer per finding.

A problem that stops a task is the one exception: it is fixed in place by
the task that hits it — in the builder's own commit (the brief's
`Blocking:` line), or by a fresh builder on the same task after a red or
conflicting merge — never held and never a task of its own.
