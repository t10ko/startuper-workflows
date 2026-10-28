---
trigger: model_decision
description: "What a consent gate does when its question gets an empty or auto-resolved answer."
---

# An Empty Answer Is Never a Decision

an empty or auto-resolved AskUserQuestion answer is never a decision.

Never treat an empty, cancelled, or auto-resolved `AskUserQuestion` result
as consent, approval, or any other choice: the gate asked, nobody
answered, and no gated write may happen. Ask the same question once more;
a second empty or auto-resolved answer ends the asking — take the
no-approval path the gate already defines (for findings gates: state the
finding in the chat reply and keep it out of the code, per
`.agents/rules/findings-go-in-decision-notes.md`), never a write on an
unanswered gate.

## Citation contract

Every consent gate cites this file by path and quotes at most the
fragment "empty or auto-resolved"; the sentence above appears verbatim
exactly once repo-wide, here, and no gate restates it as normative text.
