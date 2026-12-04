---
trigger: model_decision
description: "When a limit or check may refuse or stop work: what it must name, and how it must fail."
---

# A Check Must Earn Its Stop

## The rule

Any limit or check that can refuse work, on AI output, owner input, or generated
data, must meet all four:

- **It names what breaks.** If nothing breaks without it, it is guidance, never
  a check.
- **It can be passed.** It holds for everything the producer can see, for every
  supported input and language, and beside every other rule on the same thing.
- **It leaves a way forward.** A refusal gives the real reason and a chance to
  correct it. A check on a program error or broken data ends in a named failure
  the owner can act on or retry.
- **Exact work belongs to code.** A model chooses; code copies, cuts, and counts.

## How it is checked

The code review loop's `code-reviewer` lens checks every limit or check a diff
adds or tightens against this rule.
