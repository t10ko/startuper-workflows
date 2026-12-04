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

# Provider Schema Transport Fidelity

Recorded 2026-07-28, at the user's explicit request, after the same class of
failure was root-caused in this repository for the fourth time.

## The rule

**A JSON Schema this repo constructs is not the schema the model receives.**
Never assume a schema feature survives the trip to a provider. Before relying
on any schema construct to enforce a rule on model output, verify against that
provider's own documented schema subset — and verify it for the *specific model*
in the configured chain, because support differs by model generation.

If a construct is not verified to survive transport, the rule it was meant to
enforce **does not exist**, no matter how correct the Pydantic model is. Either
state the rule in prose the model actually reads, or fail loudly at the
conversion boundary. Silently converting a constraint away is the failure this
rule exists to stop.

## How to apply

- Before using a schema construct to enforce a rule on model output, check the
  provider's supported-attribute list for the configured model, and check
  whether the construct carries usage constraints of its own (mutual exclusion,
  nesting depth, size).
- When a converter drops a construct, that must produce a loud, attributable
  signal. A converter that silently discards a declared constraint is the
  defect, not the model's non-compliance.
- Never charge an agent's repair budget for violating a constraint that
  provably never reached it.
- Record the verification date and the model generation alongside any claim
  about provider schema support. These change; a claim without a date is not
  evidence.

## Background

Read before relying on a schema construct with a provider: which layers rewrite
a schema, the verified Gemini findings, what is still unmeasured, and sources —
`.agents/references/rule-background/provider-schema-transport-fidelity.md`.
