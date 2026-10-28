---
trigger: glob
globs: "**/.agents/skills/implement/**,**/.agents/skills/code-review-fix-loop/**"
paths:
  - "**/.agents/skills/implement/**"
  - "**/.agents/skills/code-review-fix-loop/**"
---

# Review Loops Remember Their Past and End on Purpose

Recorded 2026-10-25 at the owner's request, after review-loop redos swung
back and forth: a round that saw only the last finding fixed it and
brought back a problem an earlier round had solved.

## The rule

Every automatic review or repair loop — a judge or check asking for a new
idea or plan, a repair pass, any self-review that retries — obeys both
halves below. A code review of a diff that adds or changes such a loop
checks both, and a loop missing either is a blocking finding.

### 1. Each round sees the earlier rounds, without bloat

- Each new round receives a **round ledger**: one short entry per finding from
  every earlier round, saying the round that raised it, what the fix changed,
  and its status (open, fixed in round N, or reopened).
- The ledger covers at least the last three rounds, and all rounds whenever it
  fits the loop's stated context budget; it never carries earlier rounds' full
  outputs, drafts or prompts.
- The reviewer is told to check every finding marked fixed against the new
  attempt, and a fix that reopens one is itself a finding.
- Human feedback on the same work joins the same ledger.

### 2. Each loop's end is decided before it starts

- An automatic loop has a cap, and at the cap it does one of two named things:
  fail loudly with the open findings, or accept the last attempt and carry its
  open findings forward.
- A loop that accepts the last attempt skips reviewing that attempt, because a
  review whose verdict cannot change the outcome is spent for nothing.
- Human review rounds (the owner approving a build, a spec, or a plan) have
  no cap; only automatic inner loops do.

## How to apply

1. Name the loop's cap and its end (fail or accept-last) in the code beside the
   cap, and test the end through the loop's entry point.
2. Build the ledger from the stored findings, not by replaying transcripts, so
   its size grows by one line per finding, not by one output per round.
3. Give the ledger to the next builder (so it does not undo a fix) and to the
   reviewer (so it checks the fixes held).
