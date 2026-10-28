---
trigger: glob
globs: "agentic_workflows/**"
paths:
  - "agentic_workflows/**"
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

## Background

When this rule was recorded, why drift is silent, and how it sits beside its neighbouring rules:
`.agents/references/rule-background/single-source-of-truth.md`.
