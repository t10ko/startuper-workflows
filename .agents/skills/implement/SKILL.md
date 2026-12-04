---
name: implement
description: >-
  Use only when the owner invokes /implement on Approved, Engineering-ready specs.
  This session leads on every host: cut tasks, fill ready slots with sdd-implementers,
  pin prepared source, publish complete passing groups, fix blockers, hold other findings,
  catch up with main, run one whole-change code-review-fix-loop and land the verified implementation PR.
  Defaults: keep going, decide settled questions, fix all admitted in-scope findings;
  --lean runs in one session without builder subagents. --no-land leaves the implementation PR open.
argument-hint: "<spec> [<spec> <spec>] [--lean] [--no-land] [--allow-stop] [--allow-ask] [--allow-defer]"
---

# implement

`/implement` takes approved specs through the full `/land-pr` workflow by default. This session leads on every host, and scripts enforce worktree and push gates.

## When this skill runs

A fresh run starts from the owner's build request, or its authorized queue, naming one to three specs. First look for the recorded run or lean checkpoint. To resume one, prove the stable owner, build mode and exact spec group through `check-claim` under `references/run-start.md`, then follow the saved phase. An interrupted publication or closeout resumes directly, even after main marks the specs `Built`.
For fresh admission in both modes, resolve the source PRs and complete the Grouping checks using the reviewed versions. On Codex, use `.agents/references/codex.md`. Use the authoring checkout for read-only grouping when the file is absent from main. Confirm `Status: Approved`
and `Readiness: Engineering-ready`, then admit before any branch, record or worktree exists:

```bash
python3 .agents/scripts/spec_workflow.py handoff --owner <stable-session-or-queue-job-id> --mode <implement-or-lean> --spec <spec> --spec <spec>
```

Use the host's stable conversation ID for a direct build and the parent's supplied owner ID for a queued build, including on resume. Admission checks every group member's ownership before merging any PR. It lands each distinct sealed PR and finishes its owned cleanup via `/land-pr`, then repeats admission on updated main and claims the group. Complete the landing skill's migration, stash and record steps for each landed PR. Use the returned canonical paths, slug and aliases (`a`, `b`, `c`, date-prefix then stem order). A refusal names the failed condition.
Admission identifies invalid group size, repeated paths, a spec already built, missing approval or readiness, invalid `**Realizes:**`, unbuilt `**Depends on:**`, another run (`references/run-start.md`), and missing or malformed `Entry:`. Return refused specs through `/spec` (`references/old-spec-handoff.md`).

On an intentionally abandoned build, confirm its writers are quiescent and run `release-claim` with the original owner, mode and full spec group. Otherwise keep the claim through interruptions and open PRs. The original conversation can resume it.

## Grouping checks

A spec group is one run: one branch, one task list, one review, one pull request; verification groups define complete candidate boundaries inside it.
The owner chooses the group; before running `admit`, the lead confirms:

- **(a) No spec in the group needs another's result.** `admit` checks
  `**Depends on:**` (every prerequisite spec must be `Built`); the lead
  confirms no member waits on another group member's unbuilt result.
- **(b) Same area.** Files the specs share get one owning task instead of
  merge conflicts; the plan check enforces one owner per file.
- **(c) Fine to ship together.** One stuck spec holds the others: no spec is
  ever dropped or carved out of a running group.

## Execution modes

Record the chosen modes once for resume. Every mode keeps the hard invariants.

| Default behavior | Opt-out flag | What the flag restores |
|---|---|---|
| **Lands the verified implementation PR through `/land-pr`.** | `--no-land` | Leave that PR open. Admission still lands every prerequisite spec PR. |
| **Never halts on a stop it can fix.** A blocked builder, merge conflict, red check, or full slot pool is diagnosed and fixed. | `--allow-stop` | Every such stop halts and is reported to the owner. |
| **Never asks what it can decide.** Open questions and spec corrections are decided by the lead and recorded in the Decisions Table. | `--allow-ask` | Open questions go to the owner in one batched question. |
| **Fixes every admitted finding that belongs to the run, and never leaves the carried pool bigger.** Findings admitted by `references/finding-admission.md` are fixed in the run unless waiting on unmerged work; when the run would still open more carried notes than it closes, the floor in that file's §6 pulls in the nearest other notes. | `--allow-defer` | Only what the run broke and serious problems are fixed; others are carried, and the floor does not apply. |

Before escalating any refusal, read **Recover before escalating** in `references/build-loop.md`; its recovery and checkpoint rules apply to every stage.

**Lean single-session mode (`--lean`):** after `Grouping checks` and `admit` above pass, skip `plan_run_record.py`, `tasks.md`, task cutting, and `sdd-implementer` worktrees. Follow `.agents/skills/lean/SKILL.md` on branch `agent/<run-slug>` with the selected landing mode, including `progress-report` milestones and `mark-built --run <run-slug> --spec`.

## The run, start to finish

1. **Start or resume** — for an existing run, `check-claim` first and continue its saved phase. For a fresh run, admit the group before creating the branch, run record, integration worktree and task file (`references/run-start.md`).
2. **Cut the task list** — agree interfaces, preserve assignment sizes/kinds, declare minimal groups with concrete
   contract/consumer/check reasons and one owner per file/AC/test; entries/vias may have another owner inside the same group.
   `plan-check` must pass (`references/build-loop.md`).
3. **Build with every slot busy** — start a ready builder in the same turn; PREPARED provides pinned source
   and exact local outcomes, and complete groups pass before publication (`references/build-loop.md`).
   A blocker is fixed in place by the task that hits it; report foreign files for lead re-cut, never edit them.
   BLOCKED/FAILED retries retain work and exact input pins; OMP/Claude usage limits auto-resume
   (`references/usage-guard.md`). A changed value set reaches every reader part H lists through its test
   (`.agents/rules/value-changes-reach-every-reader.md`); hold all other findings for the one review fix wave
   (`references/finding-admission.md`).
4. **Catch up with main** — merge `origin/main`, run merge quick checks and
   scoped commit-gate checks (`references/main-sync.md`).
5. **Review and fix once** — one whole-change `code-review-fix-loop` includes held findings; the loop skips full verification under `/implement`; landing runs the project's verify command (`[project].verify_cmd`) once and one bounded slow-test attempt (`references/landing-and-pr.md`).
6. **Land** — `mark-built` updates landed specs and realized notes on the PR branch; record verification,
   scan secrets, push, then finish the implementation PR at the selected endpoint (`references/landing-and-pr.md`).

## Slots are never left idle

The slot count is `.agents/config.toml`'s `[worktrees] max_concurrent`, enforced by `.agents/scripts/worktree_acquire.py`. **Whenever a slot is free, the lead
fills it in the same turn**, in this order: a ready task, then the review loop's next fix batch;
every declared source and publication prerequisite must
be satisfied, and dependency-limited idle capacity is explained rather than
filled with unrelated work.

## Lifecycle contract

Never infer completion from a clean commit, a parked worktree, PREPARED or a
source checkpoint; the task file owns canonical group state and publication
derives member completion across Claude Code, Codex and Antigravity.

| State | Required fact | Coordinator action | Completion credit |
|---|---|---|---|
| waiting | An exact source pin or verified publication prerequisite is missing | Name every missing prerequisite; run unrelated ready assignments | none |
| ready | Every source and publication prerequisite is satisfied | Record exact start and all input pins before dispatch | none |
| building | Dispatch recorded the exact start and all input pins | Keep one writer and exclusive owned files | none |
| source-prepared | Immutable owned source and exact local outcomes are durable | Pin dependents or park through the manager; verify the complete group | none |
| blocked | A check or structural, provenance or permission invariant refused work | Retain all work; retry only after relevant inputs or authority change | none |
| merged | The complete current candidate has a verified publication | Account every member once, then release safe retained sources | all group members together |

Source prerequisites name exact available UNVERIFIED snapshots in the same
group; publication prerequisites name another group's verified publication;
all prerequisites are conjunctive and imports alone infer neither dependency.

Report an unchanged structural, provenance or permission refusal once with its
owner and recovery action; new wording is not progress and adds no retry cap.

A late missing consumer joins one task's `Owns` (`references/build-loop.md`);
only a change to groups, prerequisites or start pins needs `replan`, which
invalidates the affected pins and receipts. Keep one owner per
file/criterion/test; never silently reset, rebase, discard work or waive coverage.

## Builders run in the background

Parallel builder mode (omitted under `--lean`): lean runs execute slices sequentially in one session and report after each completed slice or stage per `.agents/skills/lean/SKILL.md`.

**Codex only:** follow the canonical active-turn collection procedure in `.agents/references/codex.md`.
**All other hosts retain the following procedure.** Every builder and fixer dispatch is a background dispatch
(`run_in_background: true` in Claude Code, or parallel `swarm(action="add", ...)` / `invoke_subagent` calls in one response in Antigravity), and the lead never holds a turn open on a builder.
Only a turn's final message reaches the owner, so dispatch the wave, close the turn with a `progress-report` update only when its milestone cadence calls for one, and let each completion notification open the next turn.
A turn ends only with builders in flight or the run finished.

## Progress & Usage guard

Use `progress-report` for milestone, meaningful-blocker, owner-decision, and completion updates under `.agents/rules/response-contract.md`, rather than every state-changing turn; keep recording every required state transition (`references/run-state.md`), and apply usage checks only within `references/usage-guard.md`'s host scope, excluding Codex.

## References

- `references/run-start.md`, `references/run-state.md`, `references/build-loop.md`, `references/finding-admission.md`, `references/main-sync.md`, `references/landing-and-pr.md`
- `references/usage-guard.md`, `references/old-spec-handoff.md`

## Hard invariants no run overrides

- **No execution mode waives an invariant.**
- **No dispatch overrides what an agent type runs on.**
- **No dispatch blocks the lead's turn on hosts other than Codex.**
- **One task per builder, one writer per worktree.** The lead writes in a
  task worktree only for the small fixes of `references/build-loop.md`,
  after that task's builder has reported.
- **Consent gates are never overridden.** The `/implement` invocation
  authorizes its own ledger writes (`docs/decision-notes/carried/*.md`) and
  `mark-built` status updates on realized decision notes
  (`.agents/rules/findings-go-in-decision-notes.md`).
- **Worktrees move only through `.agents/scripts/worktree_acquire.py` (durability-gated).**
- **The secret scan is a hard stop.**
- **The main checkout is never committed.**
