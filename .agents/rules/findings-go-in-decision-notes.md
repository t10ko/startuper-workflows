---
trigger: glob
globs: "**/docs/decision-notes/**,**/.agents/scripts/carried_findings.py"
paths:
  - "**/docs/decision-notes/**"
  - "**/.agents/scripts/carried_findings.py"
---

# A Noticed-But-Unfixed Finding Goes In A Decision Note

## The rule

**A problem you notice and do not fix is recorded in a decision note under
`docs/decision-notes/`, and nowhere else.** Never in a code comment or
docstring, a plan, a run-state record under `docs/runs/`, a commit message,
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

## How to write it

Each finding is its own note,
`docs/decision-notes/carried/<note-id>.md`, in the ledger format
(`agentic_workflows/carried_findings/ledger.py`'s `render_note`): front matter naming
its `kind` (`defect`, or a `decision` awaiting the owner) and the files it
lives in, then a `# title` and these parts:

- **What is wrong**, actionable by a reader without your context.
- **Where** — file and line, or the contract or requirement it belongs to.
- **Severity** — what breaks, and whether today or only after some future change.
- **Why it was not fixed here** — scope, cost, or a decision that is not yours.
- **Who picks it up** — the next `/implement`, `/spec`, or `/lean` run touching the same folder (`.agents/skills/implement/references/finding-admission.md` §5).

Write and delete notes only through the ledger's command,
`python3 .agents/scripts/carried_findings.py add|remove`, which renders the
format above; list the notes near a set of files with its `near` command.

State it as measured, not suspected; whoever fixes or refuses it deletes its note.

## Consent

Writing under `docs/decision-notes/` needs the user's approval
(`.agents/workflows/deliberation.md`, `.agents/rules/consent-empty-answer.md`).

Without approval, **say the finding in your reply** and keep it out of the code.

A `/implement` run's invocation authorizes its own ledger writes: one note per
finding the run or its review loop carried, and the deletion of each
picked-up note it fixed or refused — plus `mark-built` status updates (`status`
and `built_decisions`) on realized decision notes. A `/spec` or `/lean`
invocation likewise authorizes one note per real finding it carries outside
scope, and deleting each picked-up note it fixed or proved already resolved or
not real. No separate per-note consent ask is needed for those — the invocation
pays for them alone.

## Background

When this rule was recorded, and why a comment, a plan, or a run-state file is the wrong place:
`.agents/references/rule-background/findings-go-in-decision-notes.md`.
