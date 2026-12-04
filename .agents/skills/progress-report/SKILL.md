---
name: progress-report
description: Use whenever accessible for milestone, blocker, owner-decision, or completion updates, including outside `/implement`. Never create a turn solely to report. Sole owner of the Aligned Horizontal Timeline Progress Bar and its exact fill arithmetic (round(P/100 x 20) of 20); invoke before drawing any progress bar.
---

# progress-report

Use the communication cadence and required update content in
`.agents/rules/response-contract.md` for every report, including work outside
`/implement`. This skill alone owns the build-run progress bar's layout and
exact character math; `/implement` invokes it rather than copying the format.

## When to invoke

Invoke for updates admitted by the communication contract, rather than for
every task or run state change; combine routine activity into the next overall
milestone report and surface blockers or owner decisions when discovered.
In a recorded build run, every builder handback is a milestone: the turn that
harvests it ends with the report.
Never create a turn solely to report or poll, and never draw a bar from memory.
On Codex, follow `.agents/references/codex.md` for active-turn collection.

Without a canonical build-run record (`tasks.md`), single-session `/lean` and
`/implement --lean` runs use the **Single-Session Lean Layout** below after each
completed coding slice and closing stage (`1..S` as each TDD slice turns green,
`S+1` when review repairs and finding/speed delta gates finish, `S+2` when
closing verification passes before secret scan and push, and `S+3` = `100%` at
the selected endpoint). The default endpoint requires full `/land-pr` closeout.
Under `--no-land`, confirm the verified implementation PR is open and complete
the publication handoff. For a queued child this completes the child's build
only. Keep `S+2` while landing is pending, including after merge if main sync
or another required closeout step remains. Never emit a `0%` pre-work report.
Ad-hoc work outside `/implement` and `/lean` uses the contract's concise update
with no invented counts or bar, and periodic updates required by a
higher-priority host instruction use that one-sentence format without a bar.

For a recorded build run, use the layout below at reportable milestones and
completion, with observed evidence for each status: implemented means source
changes exist, tested names the checks run and their outcomes, merged means
integration is confirmed, reviewed means the review finished with its remaining
findings disclosed, and published names the destination and confirms delivery.
A verified group publication is an internal integration record, not evidence
that a pull request or release was published externally.

## Source of truth

Every number in the bar derives from the canonical state in
`docs/runs/build-runs/<run-slug>/tasks.md` (`/implement`'s
`references/run-state.md`), projected at the moment of drawing by one command;
never read stale table result suffixes, infer completion from a checkpoint or
count rows by hand:

```bash
python3 .agents/scripts/implement_run.py status --run <run-slug> --json
```

All assignments stay in the denominator: waiting, ready, building,
source-prepared, blocked and derived merged; only a group's verified
publication derives merged/passing credit for all its members together.
The bar counts tasks whose source is written (source-prepared plus merged) and
states the merged count beside it. Written source is no completion or
acceptance credit; never drop blocked assignments from the total.

Use the command's projected task/acceptance/finding counts and names;
`waiting` includes ready assignments waiting for capacity, and disclose
source-prepared members beside waiting work without counting them as building.
Keep manual ACs separate from runnable checks, and name every missing
prerequisite when no work is ready; the existing arithmetic below is unchanged.

When the task file's `Specs:` header line maps more than one alias, the
`Acceptance` line also breaks the command's projected `passing/total` down per
spec in alias order; a run with one alias shows no breakdown.

Single-session `/lean` and `/implement --lean` runs have no `tasks.md`; instead
of formatting bars from memory, render each completed slice or stage block with
one standalone unchained command (writes nothing under `docs/runs/`, refuses
`--done 0`, and derives runnable/manual `AC` counts from `--spec` when given):

```bash
python3 .agents/scripts/implement_run.py --root <worktree> lean-progress --done <k> --total <S+3> --checks-passing <p> --spec <spec-path> --findings <f> --phase <phase> --finished "<summary>" --next "<next>"
```

(In standalone `/lean` without `--spec`, pass `--checks-total <M>` and optional
`--manual-acs <n>` instead of `--spec`. For either mode's final report, run
from actual main with the saved counts as described in the lean skill.)

## Placement

- **Turn-ending background dispatches** (parallel `/implement` builders and fixers, or reviewer waves of a parallel build on **Claude Code** and **Antigravity**): emit the milestone block as the **last block of the turn's final message** when closing the turn to wait for completion notifications — never between routine tool calls inside a wave, and never in a tool-free turn created solely to report.
- **Single-session lean milestones.** After the standalone renderer returns, deliver its exact stdout to the active conversation before the next stage's first tool call. On Codex send a separate `commentary` message. On Claude Code the post-tool hook hands you a one-line summary and ready widget code: before the next stage's first tool call, write the line as visible text and show the block with Claude Desktop's `show_widget` tool, which the hook names in full. Claude Desktop rewrites multi-line text written mid-turn into prose and shows neither tool output nor hook messages; the widget keeps the full block on Desktop, and the line is what a phone on Remote Control sees. Without that tool, write the block in a `text` fence instead. On Antigravity, use a visible nonblocking message when the host exposes one. Otherwise call the native one-shot `schedule` tool with a short `DurationSeconds`, a `Prompt` naming the next real action and `TimerCondition: never`, then finish the turn with the exact block. The scheduled action resumes in the same conversation. If that tool is unavailable, deliver at the next genuine background wake and identify the host limitation. OMP sends the block with its next tool call. At a genuine background wait, include the block once before yielding. Tool logs alone do not deliver a milestone. Save the renderer inputs before checkout release. Deliver the completion block once in the final response after the selected endpoint.

## Required Layout Format

**Recorded parallel `/implement` run (`tasks.md`):**

```text
Tasks written : [█████████████░░░░░░░]  67% (2/3 written, 1/3 merged)
Acceptance    : 13/19 checks passing • a: 8/10 • b: 5/9
Manual ACs    : 3 (no check; verified by the owner, never counted above)
Building      : T-03 (parallel, within the slot limit)
Waiting       : none
Open findings : 2, held for the review's one fix wave
Phase         : build
Finished      : T-01 merged; T-02 written, not yet tested with its group; review pending
Blockers      : none
Next milestone: remaining tasks implemented, tested, and merged
```

The `a: 8/10 • b: 5/9` breakdown appears only for a run of two or three
specs; a one-spec run reads `Acceptance    : 13/19 checks passing`.

**Single-Session Lean Layout (`/lean` and `/implement --lean`, no `tasks.md`):**

`Steps done` tracks the `S + 3` post-Lock-In steps described above, printed by `implement_run.py lean-progress`:

```text
Steps done    : [████░░░░░░░░░░░░░░░░]  20% (1/5 steps done)
Acceptance    : 1/2 checks passing
Manual ACs    : 1 (no check; verified by the owner, never counted above)
Open findings : 2, held for the review's one fix wave
Phase         : build
Finished      : REQ-001 (AC-001) RED-to-GREEN passing
Blockers      : none
Next milestone: REQ-002 (AC-002) implementation slice
```

## Layout Rules & Exact Character Math

1. **Whole-Run Representation Invariant**: The progress display MUST always represent every acceptance criterion the run's specs state, manual ones included. Never emit a partial subset: recorded task-pool runs always include waiting tasks and open findings, and Single-Session Lean Layout runs (no task pool) always include `Acceptance`, `Open findings`, and — whenever `Manual ACs > 0` — `Manual ACs`.
2. **No per-task lane**: building tasks share one flat, slot-limited pool — there is no concurrency lane or track to nest them under; `Building` above lists every task the pool is currently running, in parallel, up to the slot limit.
3. **Fixed Bar Width Rule**: The progress bar (`Tasks written` or `Steps done`) MUST use a fixed total width of exactly **20 characters** inside `[...]`.
4. **Exact Character Calculation Invariant**: The visual fill MUST strictly match the stated percentage $P\%$:
   - $\text{filled\_count} = \text{round}\left(\frac{P}{100} \times 20\right)$ blocks of `█`
   - $\text{empty\_count} = 20 - \text{filled\_count}$ blocks of `░`
   - **Never guess character counts.** $32\%$ on a 20-slot bar is $6$ `█` and $14$ `░` (`[██████░░░░░░░░░░░░░░] 32%`), NEVER $19$ `█` ($61\%$)!
5. **Reference Conversion Table**:
   - $0\%$: `[░░░░░░░░░░░░░░░░░░░░]   0%` (0 filled, 20 empty)
   - $13\%$: `[███░░░░░░░░░░░░░░░░░]  13%` (3 filled, 17 empty)
   - $23\%$: `[█████░░░░░░░░░░░░░░░]  23%` (5 filled, 15 empty)
   - $27\%$: `[█████░░░░░░░░░░░░░░░]  27%` (5 filled, 15 empty)
   - $33\%$: `[███████░░░░░░░░░░░░░]  33%` (7 filled, 13 empty)
   - $35\%$: `[███████░░░░░░░░░░░░░]  35%` (7 filled, 13 empty)
   - $40\%$: `[████████░░░░░░░░░░░░]  40%` (8 filled, 12 empty)
   - $50\%$: `[██████████░░░░░░░░░░]  50%` (10 filled, 10 empty)
   - $60\%$: `[████████████░░░░░░░░]  60%` (12 filled, 8 empty)
   - $100\%$: `[████████████████████] 100%` (20 filled, 0 empty)
6. **Label Indentation**: Pad every label so the values after the colons start at the exact same horizontal column, the opening `[` of the bar included.
7. **Tasks Written / Steps Done Progress Line**: For recorded task-pool runs, $\text{Progress \%} = \text{round}\left(\frac{\text{written}}{\text{tasks}} \times 100\right)$, where written is the status command's `source-prepared` plus `merged` — never acceptance counts or building tasks; $0\%$ while the task list is empty, and $100\%$ means every assignment's source is written, never overall completion. For single-session `/lean` and `/implement --lean` runs, `Steps done` computes $\text{Progress \%} = \text{round}\left(\frac{\text{done}}{S + 3} \times 100\right)$ via `implement_run.py lean-progress` (`--done >= 1`; never emit a `0%` pre-work banner). Disclose pending verification, review, findings, manual criteria, and external publication separately.
8. **Acceptance Line**: `passing/total` from projected group publication evidence, then one `<alias>: passing/total` per spec when the run has two or three aliases. A run with pending manual criteria still reports them on the `Manual ACs` line, never inside the counts.
9. **Milestone Summary**: `Phase`, `Finished`, `Blockers`, and `Next milestone` supply the communication contract's required content; distinguish implemented, tested, merged, reviewed, and published with evidence, naming missing evidence rather than inferring one status from another.

## Single ownership

This skill is the only place the bar's layout and arithmetic live. `/implement`,
`/lean`, and `code-review-fix-loop` point here and invoke `progress-report`;
none of them copies the layout, the rules, or the conversion table into its own
files — a copy drifts the first time one is edited, and a compacted session
cannot tell which copy it remembered.
