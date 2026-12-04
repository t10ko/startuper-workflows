# A Field Must Earn Its Place — background

The rationale and worked example behind `.agents/rules/a-field-must-earn-its-place.md`, kept here so the rule itself stays short. The rule owns what to do; this file explains why.

## Where the rule came from

Fields tend to accumulate "just in case" during schema design — extra enums,
diagnostic tags, or metadata that no caller branches on and no user reads.
Every unused field still costs tokens, prompts, validation rules, and
maintenance on every run. Add a field only when a concrete reader or decision
needs it.

## Worked example: audit classification labels

Suppose an automated review step asks a model to file each finding under one of
twelve fine-grained category labels. Eight of those labels route the item to
the exact same retry action with no difference in handler, message, or follow-up.
They fail question 2 ("what changes when its value changes?") and should be
removed. Two more labels route to the same specialist reviewer and should merge
into one. Keep only the distinct labels that each send the result down a
different path.
