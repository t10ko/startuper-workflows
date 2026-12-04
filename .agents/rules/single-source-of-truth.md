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

# One Value, One Owner

## The rule

**A value with one meaning has exactly one owner.** Every other place that needs
it reads from that owner or derives from it. Two writable stores of one meaning
is a defect the moment it is written — not once they actually diverge.

## Violations

- One value on two objects, both writable, read by different consumers.
- A value written to a new location for one layer's convenience while the old
  one keeps its writers.
- A derived value cached beside its input with nothing forcing recomputation.
- Two defaults for one setting applied at different layers.

Not a violation: a **projection** — derived, written in one direction from one
owner, never independently written. If a reader must reason about which
location is fresher, it is not a projection. A projection is never stored
inside a record that carries its own revision, version or freshness check —
writing it moves that record's revision, so it is a copy; compute it on read
instead.

## How to apply

Before adding any field or attribute carrying a value the system already holds:

1. Name the authoritative owner.
2. Search out every existing reader — do not assume the call sites you know are
   all of them — and confirm each reaches that owner.
3. If a second store is genuinely required, make it a projection.
4. If no single owner can be named, that is the design problem to solve first.
   Never proceed by adding the second store and planning to keep them in step.

When many call sites read the value, prefer one accessor over each site reaching
into the owner independently.

## Ownership gate

Applied to a change that adds or changes a writer of a fact, to the spec that
plans one, and to each LLM call that stores output. Terms:

- **Fact:** one meaning a reader outside its writer relies on. A **value** is
  one stored or stated instance of a fact.
- **Step:** one LLM call or one code stage that produces stored output.
- **Writer:** anything that stores a value of a fact, or sets one (a number, a
  range edge or a choice) in a prompt, a field description or stored text
  without reading it from the owner.
- **Overlap:** two steps can each set a value of one fact, as a quantity, a
  range edge or a choice among named options.
- **Domain:** a group of facts about one subject. A **slice** is one fact within
  one domain.
- **Edge:** a step reading, or validating against, a slice.
- **Feedback path:** a handler that writes a user's edit to the owner's stored
  value. It is not an edge and not a second writer.
- **Falsification test:** change one value or sentence of the fact; any other
  stored value or sentence now false or stale means a second writer.
- **Duplication criterion:** repeated logic that stores or sets no value of
  the fact, or a projection this rule allows, is no second writer.

1. **Consolidate.** A change adding or changing a writer names the owner and
   every other writer a search finds, and retires each other writer, with its
   stored-data migration, in the same change. A second writer of a fact the
   change leaves untouched is reported per
   `.agents/rules/findings-go-in-decision-notes.md`. A change adding or
   altering a feedback path verifies it: a test through that path, or a cited
   trace showing every reader of the fact reads the edited value or one
   recomputed from it.
2. **Separate LLM calls.** Each call writes only its own slice and receives
   earlier slices read-only. Two calls with overlapping outputs fail the gate.
3. **Owned slices.** A domain splits across steps or stores only into
   single-owner slices, joined by a read-time projection, and only when the
   spec or code states all of:
   1. the architectural reason for the split;
   2. a strict boundary in schemas and prompts: each writer's output DTO has no
      field that can hold another slice and rejects extras, each prompt names
      its own slice, receives the others read-only and sets no value of
      them, and a validator or test fails when a writer emits another slice (a
      code-only writer names the fields it writes and meets the DTO and
      validator clauses);
   3. one deterministic resolver on read: one function every reader calls,
      same stored slices giving the same result with no LLM call, clock or
      random value, no reader recombining slices, and its result stored in
      neither slice;
   4. one-direction edges: every edge reads a slice of an earlier step in the
      declared run order, with no backward edge (an edge to a slice of a later
      step), and every feedback path the change adds or alters is verified as
      in part 1. This condition binds the edges and feedback paths the change
      adds or alters.

Other instruction files cite a part or condition by number and never reword
when it passes or fails.

## Background

When this rule was recorded, why drift is silent, and how it sits beside its neighbouring rules:
`.agents/references/rule-background/single-source-of-truth.md`.
