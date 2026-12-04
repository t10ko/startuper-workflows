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
(`references/run-state.md`). Cutting the task list is owned by the lead
session itself and never delegated to a subagent. The cut follows
`.agents/rules/sizing-agent-work.md` §3, and a script checks it:

- **Bounded assignments, minimal groups.** Agree interfaces before dispatch;
  retain existing assignment kinds and profile limits, but use actual source
  and publication prerequisites rather than a fixed contracts/build/wiring
  topology; record a concrete contract, consumer or check reason per group
  under `SKILL.md`'s Lifecycle contract.
- **Meet the unchanged size floor:** join by shared reading before independent
  leaf work; genuine sequential prerequisites remain explicit, and neither
  group size nor dependency-limited parallelism grants a sizing waiver.
- **One file, one owning task, listed exactly.** `Owns` names every file the
  task changes — never a pattern — and marks each file it removes
  `(delete)`, so the check counts those lines (§3.1, §3.2).
- **Every task row names what it consumes.** The `Consumes` cell is the one
  owner of the task's consumed symbols: comma-separated
  `<repo-relative path>::<dotted name>` entries, or `—` for none. The plan
  check rejects a table without the column and an entry with no `::` or an
  absolute path.
- **A test and the code it proves share one verification group**, and **every
  assignment has its own bounded finish line:** owned edits, exact local
  outcomes and source evidence; group publication runs every member's assigned
  acceptance checks plus the full affected check population. **Every Acceptance
  cell is alias-qualified** — `a:AC-001, b:AC-002`, a range keeping one
  alias (`a:AC-001..003`), a contracts task with no criterion writing `-`
  — because each spec numbers its ids from 001; the plan check fails a bare
  id, an unknown alias, or an id with no `Check:` line, and no packet is
  written until it passes.
- **Every goal has an owner.** Every AC of the run's specs is cited by exactly
  one assignment, which owns its fail-first test files; entry, via and producer
  repairs may have different owners only inside that same complete group.
  An unchanged, unowned existing entry remains allowed when its end-to-end
  check proves the connection; a shared test file always has one owner.
  A `keep-passing` or `manual` check needs no new test file.
- **The `wiring` task only connects.** It waits on at least one `build` task
  through a declared prerequisite, cites at least one AC, and owns only the entry files, `via`
  files, Appendix Part H reader files, and fail-first test files of the ACs it
  cites plus `(repair N)` seam files; it never owns a `(delete)` file. When two
  or more `build` tasks produce pieces that meet at a shared caller or a
  cross-subsystem parity check, assign that connection and parity AC to the
  `wiring` task with exact source/publication prerequisites for the work it
  connects, so complete group checks run against the actual pinned code. Keep
  standalone data migrations (e.g., `scripts/migrations/migrate_*`,
  `scripts/migrate_*`, or the repo's migration scripts)
  in their own `build` task rather than mixed into prompt-authoring tasks
  whenever the total forecast exceeds the build floor. A retirement or deletion
  goes to the build task that retires the code, and the importers of a deleted
  file are assigned to that task as `path (repair N)`; different deleting/repair
  owners must share one complete verification group rather than move files to
  bypass ownership.
- **The forecast counts breakage.** The plan check lists the existing
  importers of every owned Python file that no task's `Owns` covers and
  writes the list to the Log; the lead assigns the ones its change will break
  as `path (repair N)` by judgment, and a task's `Lines` forecast is at least
  its repair sum. That list misses injected callables, dynamic dispatch,
  prompts, frontends, and tests or fixtures that build the changed shape
  without importing its module. So before cutting, the lead dispatches one
  `Explore` scout that searches the repository's source, tests, and scripts
  for every name the specs remove or change (function, class, field, event
  type, stored key, file path) and returns the matching files; the lead
  assigns each returned file the change breaks as `path (repair N)`, or
  writes one Log line naming the file and why it is not broken. The search
  is evidence, not a promise: a file a builder or a publication finds later
  joins the task whose change breaks it: add it to that task's `Owns` cell,
  add its lines to `Lines` and run `plan-check`. `replan` is only for a
  change to groups, prerequisites or start pins.
- **Plan from the check's report, then pass it:**
  `python3 .agents/scripts/implement_run.py plan-check --run <run-slug>` prints
  each assignment's counted lines, graph/coverage problems and advisory
  forecast balance; actual readiness and available capacity decide dispatch,
  without a line-derived worker minimum. No packet can be written or builder dispatched
  until it prints `Plan check: passed`.

Then set `Phase: build`.

## Act only on changed facts

Four events change what the lead does: a builder's handback, a check
result, a changed prerequisite or source pin, and a newly reported blocker.
A wake that brings none of them, such as a wait that timed out, is not a
turn: the lead writes no record, sends no builder message, reports nothing
and waits again. Ready tasks, free slots and group state are read from
`status`, never reconstructed by hand, and one turn's record changes are
written together after its harvests.

## Fill every free slot

At the start of every turn, and after every harvest or merge:

1. Count free slots and ready tasks with one command:
   `python3 .agents/scripts/implement_run.py status --run <run-slug>`. It
   prints the phase, the ready tasks, the building tasks, and the run's
   free slots — the cap minus this run's leased task worktrees.
2. Pick ready assignments only when ALL exact source and publication
   prerequisites are satisfied and ownership is free; pin each start and all
   sources before dispatch, checkout materialization and packet generation.
   The command sees the exact paths in `Owns`, not files mentioned in prose.
3. For every pick, in this same turn: prepare the whole wave with one
   command (below), complete each stamped brief skeleton, and dispatch its builder
   as a background dispatch (`run_in_background: true` in Claude Code, or
   parallel `swarm(action="add", ...)` / `invoke_subagent` calls in one
   response in Antigravity naming `.agents/specialists/sdd-implementer.md`
   and the brief's absolute path, preserving the lead's settings per `.agents/rules/model-assignment.md` rule 2 on every launch or retry,
   defining `sdd-implementer` via `define_subagent` first when using
   `invoke_subagent`) — never a blocking call. Issue all of a turn's
   dispatches in one response so they start at once, then verify each
   launch returned an id: a refused launch (account concurrency) is a
   queued pick, re-dispatched one per completion, never counted as in
   flight. **Codex only:** follow the canonical active-turn collection
   procedure in `.agents/references/codex.md`.
   **All other hosts:** Close the turn with the `progress-report` bar only when
   its milestone cadence calls for a report, otherwise without a progress update,
   and stop calling tools; each completion notification opens the next turn to harvest,
   merge, and refill the freed slot. The lead never holds a turn open on
   a builder — no blocking dispatch, no waiting on a result: mid-turn
   text does not reach the owner, so a held turn is the run going silent.
4. Fill free slots with unrelated ready work; if none is ready, report newly
   blocking prerequisites for the next milestone once, without padding forecasts or adding
   unrelated assignments; a PREPARED source can be parked to free capacity.

## Prepare a wave

One command, run from the main checkout, leases a worktree for each picked
task, writes its packet, and stamps its brief skeleton:

```bash
python3 .agents/scripts/implement_run.py wave-prep --run <run-slug> --task T-nn [--task T-mm ...]
```

It prints one line per task: `prepared`, `already prepared`, `rolled back`,
or `refused: <reason>`, and exits nonzero on any refusal. It is
all-or-nothing: one failed lease or packet releases every lease this call
took and stamps no brief. It sweeps stale worktrees first, and it fails
before leasing, naming the free count, when the run's free slots are fewer
than the tasks needing a lease. A rerun keeps a task's lease and brief and
rewrites its packet, so a changed `Owns` or `Consumes` cell never leaves a
stale packet. Bootstrapping a worktree stays as `references/run-state.md`
(Worktree lifecycle) describes.

The packet it writes holds the task's spec requirements and decisions, its
`Owns` files, its acceptance lines, and each `Consumes` entry (as a signature
for pre-existing repository code, and under `Profile: flash` with the full body
for pinned upstream source files modified since the recorded start/base).
Packets also carry the group, all exact prerequisites/start/source pins and
local outcomes, without transferring inherited file ownership.
The lead adds a function the task changes by naming it with
`implement_run.py packet --run <run-slug> --task T-nn --worktree <worktree> --symbol <file>::<name> --out <packet path>`.

## The brief

Complete `docs/runs/build-runs/<run-slug>/briefs/T-nn.md`, then dispatch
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
Personas: docs/USER_PERSONAS.md — for a product-facing task only (when present)
Owns: <files> — edit only these files; `(repair N)` marks a file to repair
  because your change breaks its importers, `(delete)` a file you delete
Consumes: <the task row's Consumes cell, unchanged; the packet carries each entry>
Blocking: a needed change to a file outside `Owns` is reported, never made:
  write it as one line at the notes path; end BLOCKED naming the file (and
  the row that owns it, when one does) only when you cannot finish your own
  task without that change
Lines: <the task's forecast changed lines, from its Lines column>
Group: <assignment's verification group and concrete reason>
Prerequisites: <every source/publication requirement and exact revision>
Start: <actual pinned start/base before dispatch>
Source pins: <immutable inherited source revisions and their owners>
Local outcomes: <exact outcomes and durable logs, including pending checks>
Checks: <the task's own acceptance check commands and the commit hook for SUCCESS;
  The merge runs the quick checks; PREPARED
  discloses red/collection-failed/not-run outcomes without claiming success;
  lint/type checks always run and full candidate checks precede publication>
Tests: <the task's scenario lines from the spec and the narrow test command;
  one test may prove several scenarios of one flow, value variants are
  parameter rows, and no other new test (.agents/references/test-admission-gate.md);
  an end-to-end test enters through the AC's `Entry:` and uses no stand-in for in-repo code;
  for a spec with an appendix part H, the proving test of each row shows the changed set
  reaches every listed reader (`.agents/rules/value-changes-reach-every-reader.md`)>
Integration test decision: <REQUIRED | NOT REQUIRED — one-line reason
  (.agents/references/test-admission-gate.md §6)>
Work kind: <executable behavior | prompt or documentation text>
Resume: if this worktree already holds commits for this task, check them
  against this brief and exact pins, finish only what is missing, and rerun
  checks without reset/rebase/discard or inferring completion from a clean tip; a
  `Reference:` line, when the lead adds one, names a branch holding a stopped
  builder's later work: re-verify anything you take from it before relying on it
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
`wave-prep` writes it against the builder's worktree; every `Owns` file, the
task row's acceptance lines, and each `Consumes` signature are added by the
command itself. The lead names each function the task changes — from the
grounding symbol map — and rewrites the packet:

```bash
python3 .agents/scripts/implement_run.py packet --run <run-slug> --task T-nn --worktree <worktree> --symbol <file>::<name> --out <packet path>
```

Each `--symbol` repeats once per name. The command runs the plan check first
and writes nothing while it fails; a passing packet's first line is
`Plan check: passed`, and a builder refuses a packet without it. It fails
naming a symbol it cannot find, or an acceptance id its spec does not define;
correct the name or the task row rather than dropping it. The packet is
written by the command, never by the lead's own output.

A brief whose `Owns` files are prompt, workflow, or documentation text says
so on its `Work kind` line, and the builder skips deep reasoning for it
(`.agents/rules/sizing-agent-work.md` §1).

## Recover before escalating

Do not treat a refused command, failed commit or blocked builder as proof that
the run must stop. Under the default mode, retain all work and first finish
permitted repairs, try the normal gated path, and resolve an ownership gap in the
`Owns` cells, or a dependency cycle through the engine's work-preserving replan,
before asking the owner.
Continue independent ready work while an individual action remains blocked.

Intermediate checkpoints remain explicitly UNVERIFIED and earn no completion
credit; accepted results still require every complete-group and final gate.
Use only checkpoint methods already permitted by the repository and host, and
never hide a rejected action in a wrapper, environment change or alternate Git
operation. Retry that action only after relevant inputs or authority change,
and ask only when the remaining work genuinely needs external permission or an
owner decision after the permitted recovery paths have been exhausted.

## Harvest a finished builder

The builder answers with its six-line status card.

- **`PREPARED`** — preserve immutable source and exact local outcomes, including
  collection failure or not-run checks; run `source-prepare --run <run-slug>
  --task T-nn`, pin dependents, or use `park --run <run-slug> --task T-nn`
  through the existing manager; no SUCCESS/acceptance/merged credit or failed
  retry charge is granted.
- **`SUCCESS`** — retain its passing local facts as source, then verify/publish
  its complete group (below); local success alone grants no merged credit.
- **`BLOCKED` or `FAILED`** — read its notes and resolve the cause in the
  brief (a missing contract, a wrong file list, another task's file it must
  wait for through a prerequisite, a spec question the lead decides under the
  run's mode). Then preserve work before repair:
  1. Retain uncommitted work in the task's worktree and use an already-permitted
     `wip: <task> stopped` checkpoint when possible, preferring a normal gated
     commit. If it cannot pass yet, continue permitted repairs, widen `Owns` or
     replan the group; an unavailable checkpoint method is not
     a reason to stop the run or bypass a guard.
  2. **A re-dispatch is a continuation of preserved work.** Retain the
     actual start, consumed source/publication pins and every checkpoint;
     keep later work reachable and identify its exact revision in the brief.
     Re-verify any repaired source and invalidate dependent/candidate evidence
     if an input changes; never silently reset, rebase or discard work.
  3. **A green checkpoint alone proves no completion fact.** Resolve the cause in
     place, fix the `Owns` cells or replan the group while retaining all
     edits; report an unchanged structural/provenance/permission refusal once
     with its owner and recovery action, then wait for changed inputs or
     authority rather than retrying new wording.
  4. Dispatch the builder on the same worktree. At most two fresh dispatches
     per task after the first attempt; a third failure becomes a finding held
     like any other (below), or a stop under `--allow-stop`. A builder
     killed by a usage-limit pause (`references/usage-guard.md`) did not stop
     on its own: it resumes in place with the same pins after readiness is
     revalidated, and a builder re-dispatched after a publication refusal for
     another row's file (below) did not fail either, so neither costs a
     dispatch.
- **Every finding** on the card's `Not covered:` line or in its notes is
  recorded and held (below); nothing is dispatched for it now.

## Publish a complete group

Never advance the published run reference while assembling or checking a
candidate; one current passing group publishes atomically through the shared
engine, with a singleton using the same operation:

```bash
python3 .agents/scripts/implement_run.py publish --run <run-slug> --group <group-id>
```

`merge --run <run-slug> --task T-nn` remains a singleton/group entry to this
same engine, never an independent task landing path; retain full check logs
outside disposable worktrees and inspect every failure scope and owner.

1. Require every member's immutable source and exact start/input pins; compare
   each authored delta to its actual start, so inherited source remains its
   producer's responsibility; incomplete coverage or cross-owner edits require
   an explicit `Owns` edit or a work-preserving replan of the group, never
   automatic ownership acquisition.
2. Assemble the full candidate away from the published tip; conflicts name
   paths/owners and preserve every source and the prior verified tip for repair.
3. Check the union of all member deltas and checkpoint history, including
   deleted files, reaching tests, lint, format, types and every assigned
   acceptance check; local results never omit a required candidate check.
4. Bind evidence to the exact expected run tip, run/main bases, plan, every
   member/start/source pin, candidate and complete check scope/outcomes;
   revalidate before publication and reject every stale or failed candidate
   without advancing/resetting the verified run tip or losing source.
5. Persist passing publication intent before guarded reference advancement;
   reconcile an interruption with `reconcile --run <run-slug> --group
   <group-id>` against durable evidence and the actual Git reference, complete
   accounting once, then release leases and only safely unreachable-from-needs
   source refs; derived completion/acceptance updates all group members once.

When every group is verified and accounted, set `Phase: main-sync`
(`references/main-sync.md`).

## Findings wait for the end

The build fixes nothing that was only noticed. Every finding — a card's,
a notes file's, a third failed attempt's, a lint/quick-check failure, or a
carried note picked up at run start — is one Findings row with ending
`open` (`.agents/scripts/implement_run.py finding add`), held for the review's one
fix wave. A finding is one line —
`file:line`, what is wrong, and the proof its finder gave — and a finding
with no proof is not recorded. The lead hands them all to
`code-review-fix-loop` (`references/landing-and-pr.md`), which dedupes and
judges them together with its reviewers' findings and fixes the admitted
ones in a few grouped batches sized by the fix-batch band, never one task or
one fixer per finding.

A problem that stops a task is the one exception: it is fixed in place,
never held and never a task of its own — by the lead (below), or by a
fresh builder on the same task after a red or conflicting merge. A builder
that hits a problem in a file it does not own reports it (the brief's
`Blocking:` line) and ends BLOCKED only when it cannot finish its own task
without that change; the lead re-cuts so one unmerged task owns that file and
carries the change in that task's brief.

## Small fixes the lead makes

A dispatch costs a brief, a builder start-up and a report, which is more than
a few mechanical lines are worth. After a red merge the lead fixes the failure
itself, in the task's worktree, when all of these hold:

- No builder is running in that worktree (the task's builder has reported),
  so there is still one writer.
- The whole fix is at most 20 changed lines across at most 3 files, and it
  is mechanical: a missing final newline, formatting or import order, a stale
  baseline entry lowered to what the tree holds, a type narrowed at its
  producer, a one-line rename. The limit is a starting value, not measured.
- It needs no design decision, no new or changed test, and no splitting or
  moving of code. A file over the line limit is therefore a builder's job.

The lead commits the fix on the task's branch — while the group cannot pass the
commit gate yet, as a `wip:` checkpoint with `--no-verify`
(`.agents/rules/block-git-mutations.md`) — runs the failing check over the
changed files, then runs `source-prepare` and `merge` again. A fix that outgrows the limit, or a
second red merge on the same task, goes to a fresh builder with the failing
output in its brief (still at most two fresh dispatches per task). The lead
edits nothing else in a task worktree, and never a worktree with a running
builder.
