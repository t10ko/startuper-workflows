---
trigger: glob
globs: "**/*.py,**/*.ts,**/*.tsx,**/*.js,**/*.jsx,**/*.go,**/*.rs,**/*.java,**/*.kt,**/*.rb,**/*.swift,**/*.c,**/*.cpp,**/*.cs"
paths:
  - "**/*.py"
  - "**/*.ts"
  - "**/*.tsx"
  - "**/*.js"
  - "**/*.jsx"
  - "**/*.go"
  - "**/*.rs"
  - "**/*.java"
  - "**/*.kt"
  - "**/*.rb"
  - "**/*.swift"
  - "**/*.c"
  - "**/*.cpp"
  - "**/*.cs"
---

# Root Cause Before Guardrails

## The rule

Don't propose a guardrail (validation check, guard clause, defensive check)
as "the fix" for confirmed buggy behavior without first identifying and
fixing the root behavioral cause. A check that only catches the symptom
after the fact is not a fix — it is a defensive patch layered on top of an
unfixed problem.

## How to apply

Before recommending a guardrail or validation check as a fix, explicitly
investigate the upstream cause of the bad behavior first — missing context
passed to a model, an ambiguous prompt or instruction, missing information
at generation time, a structural design gap. Fix that if it's fixable. Only
recommend a guardrail as an additional safety net afterward, and say
explicitly that it's a safety net rather than the fix, plus why it's still
warranted even after the root cause is addressed. Related:
`.agents/rules/no-overfitted-fixes.md` (fix generality) and
`.agents/rules/architectural-reliability.md` (root-cause-oriented design) —
this rule is specifically about sequencing: root-cause investigation and
fix must come before, not alongside or instead of, a guardrail proposal.

## Background

The session that produced this rule and why it was needed:
`.agents/references/rule-background/root-cause-before-guardrails.md`.
