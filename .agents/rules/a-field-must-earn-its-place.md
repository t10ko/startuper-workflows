---
trigger: glob
globs: "**/*.py,**/*.ts,**/*.tsx,**/*.js,**/*.jsx,**/*.go,**/*.rs,**/*.java,**/*.kt,**/*.rb,**/*.swift,**/*.c,**/*.cpp,**/*.cs,**/.agents/skills/spec/**"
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
  - "**/.agents/skills/spec/**"
---

# A Field Must Earn Its Place

A field is any named value in a model, a schema, a stored file, a setting, or a
model's answer, and any value of a closed set such as a label or an enum member.

## The rule

**Add a field only when a reader in the same change uses it.** A use is code, a
prompt, or a screen that reads the field and does something different because of
its value. A field nothing uses is never added; one found is removed in the
change that finds it, with its stored-data migration.

## Before adding a field, answer four questions

1. **Who reads it?** Name the file and function, prompt, or screen. "Later",
   "for context", "for debugging", or "might help the model" names no reader.
2. **What does the reader do differently because of it?** Each value must lead
   the reader somewhere another value does not. Storing it, logging it, showing
   it to a person who does nothing with it, or giving it back to the model that
   wrote it is not a use.
3. **Does another field already hold it?** Then read that field instead
   (`.agents/rules/single-source-of-truth.md`).
4. **Does the reader land in the same change?** A field waiting for a future
   reader stays out until that reader is written.

A field with any question unanswered is not added. No reviewer, spec, or plan
may accept "it does no harm": an unused field costs a model's attention, a
check's upkeep, and every reader's guess at what it is for.

## The one exception: owner-approved audit records

A field explicitly requested and documented by the owner as a forensic audit
record read after a failed run may stay. Only the owner adds one; an agent never
adds one unasked and never proposes one to dodge this rule.

## How it is checked

- Code review reports a new field with no reader as a HIGH finding.
- An allowlist entry, a schema test, or a validator that only checks a field's
  shape is not a reader.

## Background

Where the rule came from and a worked example:
`.agents/references/rule-background/a-field-must-earn-its-place.md`.
