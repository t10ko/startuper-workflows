# Sizing Agent Work — background

Measured evidence behind `.agents/rules/sizing-agent-work.md`, kept here so the rule stays within the rules payload budget. The rule owns what to do.

## Why one implementer never carries a second item (rule 3.1)

When an implementer is reused across multiple items instead of executing one
bounded item and returning, accumulated context depth causes turns to balloon
(observed doubling from ~545 to ~1,077 turns in a single agent) before anything
catches the drift.

## Why deleted lines count under `claude` (rule 3.2)

Large cleanup items that delete thousands of lines still require reading,
dependency verification, and import repair. Two observed cleanup items forecast
at 1,700 and 1,000 lines landed 7,584 and 9,146 changed lines (mostly deletions)
and ran alone for 245 minutes.

## What a bigger item pays once (rule 3.2)

Observed measurements across multi-builder runs:

| Paid once per item | Measured |
|---|---|
| Start-up before the first edit | ~$1.55 per builder, ~23% of a builder's cost |
| Shared reading | 33–39% of builders' first-time reading was a file another builder of the same run had already read; one file was read by 11 builders |
| Lead overhead | 14 briefs came to 160K characters of lead-written text in one run |
| Quota burn | runs of 42–54 builders peaked at $251–545 per 5 hours, runs of 12–24 at $90–136 |

## Where the 3.5 `claude` fix-batch band came from

The `claude` band came from 300 builders measured against the lines their own commits
changed — a fixed start-up of about 1.6 units plus about 6 units per 1,000
changed lines, so the start-up alone equals about 265 lines of work:

| Changed lines | Builders | Cost per 100 lines |
|---|---|---|
| up to 150 | 148 | 2.0 – 6.1 |
| 151–500 | 100 | 0.95 – 1.43 |
| 501–800 | 20 | 0.83 |
| 801–1,200 | 14 | 0.68 |
| 1,201–2,000 | 11 | 0.89, the worst quarter twice the median |

## Key sizing observations

- **Re-reading dominates cost:** across 53,622 measured turns, 98.29% of billed
  tokens were re-reading context already seen, with a 415:1 read-to-write ratio.
- **Route per item, not per run:** all-or-nothing run-level tiering mis-routes
  mostly prose/config runs into the heaviest tier just because two small source
  files were touched.
- **Relocations belong in shell commands:** one measured case put 125,625 bytes
  (~31,400 tokens) of pure verbatim retyping into a plan.
- **Forecast lines beat file count:** rank correlation with cost was 0.72 for
  forecast lines against 0.54 for file count.
- **Unbounded work explodes turns:** the three most expensive observed agents
  (1,893, 1,757, and 1,002 turns) were each handed work without a closed finish
  condition, and two worked from lists that grew mid-task.
- **Round trips bloat coordinator context:** un-capped dispatch briefs plus full
  returned reports averaged 4,140 tokens permanently added to the coordinator's
  context per dispatch (31.5% of a long session).
