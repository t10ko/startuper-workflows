---
name: progress-report
description: Use whenever an executing `/implement` run reports progress to the owner — once per turn that changes task or run state; never a turn created solely to report. Sole owner of the Aligned Horizontal Timeline Progress Bar and its exact fill arithmetic (round(P/100 x 20) of 20); invoke before drawing any progress bar.
---

# progress-report

The single owner of the build-run progress report: the Aligned Horizontal
Timeline Progress Bar, its layout, and its exact character math. `/implement`
invokes this skill to report progress; it never restates the layout or the
arithmetic in its own files.

## When to invoke

**Once per turn that changes task or run state — and never in a turn
created solely to report.** A builder dispatched into a slot, a merge
landing, a finding admitted or closed, a phase change, a task entering or
leaving `blocked` — each is a state change, and the turn that makes one closes with a bar; a turn that
only reads state emits none. Invoke the skill rather than drawing a bar from
memory: a bar guessed from memory is how a 32% bar comes out 19 blocks full,
and a context-compacted session has no memory of this format at all — the
invocation is what re-loads it.

**Never create a turn solely to report or poll.** The bar rides a turn that
already changed state, at zero extra orchestrator turns; a report-only turn
is billed the full depth of the accumulated context
(`.agents/rules/sizing-agent-work.md`) and does no work of its own. A turn
with no state change to show draws no bar — the bar's numbers would not
have moved, because nothing completed.

**The floor this does not lower:** a state transition still reports
immediately, in the turn that transitions it — a blocked task, a failed
merge, or a halt the owner must act on is never held back to a later turn.
The run's closing turn still emits the final 100% report.

## Source of truth

Every number in the bar comes from one place: the run's task file,
`docs/runs/build-runs/<run-slug>/tasks.md` (`/implement`'s
`references/run-state.md`), counted at the moment of drawing — never from
memory and never by counting rows by hand. One command prints every count
without loading the file into context — the first counts task and finding
rows, the second the acceptance results on the task rows:

```bash
rg -o '\| (waiting|ready|building|merged|blocked|open|fixed|refused|carried) \|( [^|]+ \|)?$' -r '$1' docs/runs/build-runs/<run-slug>/tasks.md | sort | uniq -c
rg -o 'AC-[0-9]+[a-z]? (pass|fail|not run|manual)' -r '$1' docs/runs/build-runs/<run-slug>/tasks.md | sort | uniq -c
```

`merged` is the `merged` count and `tasks` is the `waiting` + `ready` +
`building` + `merged` + `blocked` counts; `passing` is the `pass` count,
`total` is `pass` + `fail` + `not run` (the criteria with a runnable
check), and `manual` is the `manual` count; `building` is the `building`
count, `waiting` is `waiting` + `ready`, and `open` is the `open` count.
The task names beside `Building` and `Waiting` come from
`rg -n '\| (building|waiting|ready) \|$'` over the same file. The bar's
percentage is `merged` over `tasks`, and the rest ride beside it.

When the task file's `Specs:` header line maps more than one alias, the
`Acceptance` line also breaks `passing/total` down per spec: repeat the
second command with `<alias>:AC-` in place of `AC-` for each alias, in
alias order. A run with one alias shows no breakdown.

## Placement

Emit the bar as the **last block of the turn's final message** — never
between tool calls. Harnesses differ in what they render mid-turn; the
closing message is the one channel every harness shows.

## Required Layout Format

```text
Overall Build : [███████░░░░░░░░░░░░░]  33% (1/3 tasks merged)
Acceptance    : 13/19 checks passing • a: 8/10 • b: 5/9
Manual ACs    : 3 (no check; verified by the owner, never counted above)
Building      : T-02, T-03 (parallel, within the slot limit)
Waiting       : none
Open findings : 2, held for the review's one fix wave
Status        : build phase • 1/3 tasks • 13/19 checks • 2 building • 0 waiting • 2 open
```

The `a: 8/10 • b: 5/9` breakdown appears only for a run of two or three
specs; a one-spec run reads `Acceptance    : 13/19 checks passing`.

## Layout Rules & Exact Character Math

1. **Whole-Run Representation Invariant**: The progress display MUST always represent every acceptance criterion the run's specs state, manual ones included. Never emit a partial subset or omit waiting tasks or open findings.
2. **No per-task lane**: building tasks share one flat, slot-limited pool — there is no concurrency lane or track to nest them under; `Building` above lists every task the pool is currently running, in parallel, up to the slot limit.
3. **Fixed Bar Width Rule**: The progress bar (`Overall Build`) MUST use a fixed total width of exactly **20 characters** inside `[...]`.
4. **Exact Character Calculation Invariant**: The visual fill MUST strictly match the stated percentage $P\%$:
   - $\text{filled\_count} = \text{round}\left(\frac{P}{100} \times 20\right)$ blocks of `█`
   - $\text{empty\_count} = 20 - \text{filled\_count}$ blocks of `░`
   - **Never guess character counts.** $32\%$ on a 20-slot bar is $6$ `█` and $14$ `░` (`[██████░░░░░░░░░░░░░░] 32%`), NEVER $19$ `█` ($61\%$)!
5. **Reference Conversion Table**:
   - $0\%$: `[░░░░░░░░░░░░░░░░░░░]   0%` (0 filled, 20 empty)
   - $13\%$: `[███░░░░░░░░░░░░░░░░░]  13%` (3 filled, 17 empty)
   - $23\%$: `[█████░░░░░░░░░░░░░░░]  23%` (5 filled, 15 empty)
   - $27\%$: `[█████░░░░░░░░░░░░░░░]  27\%` (5 filled, 15 empty)
   - $33\%$: `[███████░░░░░░░░░░░░░]  33%` (7 filled, 13 empty)
   - $35\%$: `[███████░░░░░░░░░░░░░]  35\%` (7 filled, 13 empty)
   - $40\%$: `[████████░░░░░░░░░░░░]  40\%` (8 filled, 12 empty)
   - $50\%$: `[██████████░░░░░░░░░░]  50\%` (10 filled, 10 empty)
   - $60\%$: `[████████████░░░░░░░░]  60\%` (12 filled, 8 empty)
   - $100\%$: `[████████████████████] 100\%` (20 filled, 0 empty)
6. **Label Indentation**: Pad every label so the values after the colons start at the exact same horizontal column, the opening `[` of the bar included.
7. **Overall Build Progress Line**: $\text{Progress \%} = \text{round}\left(\frac{\text{merged}}{\text{tasks}} \times 100\right)$ from the status column of the task file's task rows — never acceptance counts, never in-flight credit for a `building` task; $0\%$ while the task list is empty. $100\%$ means every task is merged.
8. **Acceptance Line**: `passing/total` from the acceptance results on the task rows, then one `<alias>: passing/total` per spec when the run has two or three aliases. A run with pending manual criteria still reports them on the `Manual ACs` line, never inside the counts.
9. **Status Summary**: Single concise line showing the run's phase, tasks merged, checks passing, tasks building, tasks waiting, and findings open — the same counts the task file gives.

## Single ownership

This skill is the only place the bar's layout and arithmetic live. `/implement`
points here and invokes `progress-report`; it never copies the layout, the
rules, or the conversion table into its own references — a copy drifts the
first time one of the two is edited, and a compacted session cannot tell
which copy it remembered.
