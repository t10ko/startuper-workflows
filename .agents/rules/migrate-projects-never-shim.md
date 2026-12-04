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

# Migrate Every Stored Record, Never Shim

When stored data can be migrated cleanly (unless a project's own compatibility
contract requires supporting older formats), old data is migrated, never
accommodated by permanent read-time shims.

## The rule

No stored data holds anything the current code would not write. A change
that would leave old data behind (a field or file renamed, moved, retyped,
removed, or newly required) ships, in the same diff, a tested migration
that converts every existing record, and bumps the record's
`schema_version` where it has one. Code reads only the current shape.

Stored data is everything a project persists: data files under its data
folders, the project's own git history, and its rows in any local database.

## Banned

- Reading a field, file, or setting under its old name.
- Renaming, converting, or dropping old keys while loading.
- Loosening a model (an optional field, a default, ignored extra keys) so old
  files still load.
- Any "if old format" or "if version N" branch.
- A one-time repair left in a startup or open path.
- Telling the user to recreate the data instead of migrating it.

Existing instances are debt, never precedent; record the debt per
`.agents/rules/findings-go-in-decision-notes.md`.

## The one allowed check

A generic `schema_version` check. On a mismatch it stops and says what to run;
it never reads, converts, or regenerates the old data.

## Lifecycle

1. The migration ships with its test: old-shape input becomes the current
   shape, and a second run changes nothing.
2. At the end of the work, ask the user once, naming what it clears and that
   code without this change cannot open migrated data. Then run it
   yourself, with the application stopped, on the main checkout's data and
   local databases, never a worktree's copy: back up what it changes to a
   location outside the data folders, dry run, real run, then prove every
   record loads under the current code.
3. Once every record is migrated, delete the migration and its test.

## When a value cannot be converted

Clear only that part and send the data back to the step that produces it.
Only if even that cannot work, ask the user and give the reason. Never decide
"impossible" alone; cost or effort is never impossibility.
