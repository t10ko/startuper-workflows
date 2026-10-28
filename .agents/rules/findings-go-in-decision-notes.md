---
trigger: glob
globs: "**/docs/decision-notes/**"
paths:
  - "**/docs/decision-notes/**"
---

# A Noticed-But-Unfixed Finding Goes In A Decision Note

## The rule

**A problem you notice and do not fix is recorded in a decision note under
`docs/decision-notes/`, and nowhere else.** Never in a code comment or
docstring, a plan, a run-state record, a commit message,
or a chat summary only the current session can see.

## What counts

Anything wrong, missing, unowned or unproven that you did not repair in the
change at hand: a defect outside scope; a gap no task owns; a guard that cannot
fire or is blind to a class of failure; a value with two owners nothing
collapses; a spec or plan claim measurement contradicted; a rule enforced but
never delivered to the producer held to it.

**The test:** if the problem were fixed, would the note be deleted rather than
edited? Then it is a finding.

## What is not a finding

Ordinary code prose stays where it is — a comment explaining **why** code is
shaped as it is, a measurement supporting a design choice, a correct and closed
deliberate exclusion, or a stated limit of what a check covers. A boundary says
what the code does; a finding says what is wrong somewhere else.

## Why not a comment, a plan, or a run-state file

A comment reaches whoever opens that file for some other reason. It is
invisible to anyone asking "what is still open?", it carries no severity and no
owner, nothing marks it resolved when someone fixes it, and it dies silently
when the file is refactored away.

A plan and a run-state record are both scoped to one piece of work and stop
being read the moment it lands. A plan states what will be done; a finding
states what is wrong. Mixing them hands the plan's readers a backlog they did
not ask for, and loses it when the plan finishes.

## How to write it

Each finding is its own note, `docs/decision-notes/carried/<note-id>.md`:
front matter naming its `kind` (`defect`, or a `decision` awaiting the owner)
and the files it lives in, then a `# title` and these parts:

- **What is wrong**, actionable by a reader without your context.
- **Where** — file and line, or the contract or requirement it belongs to.
- **Severity** — what breaks, and whether today or only after some future change.
- **Why it was not fixed here** — scope, cost, or a decision that is not yours.
- **Who picks it up** — the next `/implement` run, or the next `/spec`,
  whose work changes a file in the same folder
  (`.agents/skills/implement/references/finding-admission.md` §5).

Write and delete notes only through the ledger's command,
`python3 .agents/scripts/carried_findings.py add|remove`, which renders the
format above; list the notes near a set of files with its `near` command.
*Standalone degradation: upstream enforces this with
`scripts/carried_findings.py`; this repo has no such script yet — write and
delete the note files directly in the format above and grep
`docs/decision-notes/` to list them.*

State it as measured, not suspected. A finding that says "unverified" is worth
more than one that overstates. Whoever fixes or refuses it deletes its note.

## Consent

Writing under `docs/decision-notes/` needs the user's approval, exactly as
`.agents/workflows/deliberation.md` requires. Ask with `AskUserQuestion` and
wait for a clear yes. An empty or auto-resolved answer is not that yes
(`.agents/rules/consent-empty-answer.md`).

If approval is not available in the moment, **say the finding in your reply to
the user** and keep it out of the code. A finding stated in chat and lost beats
one buried in a comment and mistaken for coverage.

A `/implement` run's invocation authorizes its own ledger writes: one note per
finding the run or its review loop carried, and the deletion of each
picked-up note it fixed or refused. A `/spec` invocation likewise authorizes
one note per real finding its research surfaced outside what the spec takes
on, and the deletion of each picked-up note its research proves already fixed
or not real. No separate per-note consent ask is needed for those — the
invocation pays for exactly them and nothing beyond.

`.agents/open-gaps.md` is a separate, narrower gate — see
`.agents/rules/memory-consent.md`. It carries a finding the project has decided
to live with; the ledger here is where one starts.

## Background

When this rule was recorded, and why a comment, a plan, or a run-state file is the wrong place:
`.agents/references/rule-background/findings-go-in-decision-notes.md`.
