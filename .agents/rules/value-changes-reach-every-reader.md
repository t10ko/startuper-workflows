---
trigger: model_decision
description: "When a change adds, removes, renames or narrows a set of values: list everything that uses them and prove they arrive."
---

# A Change To A Set Of Values Reaches Every Reader

A **set of values** is a stored list, the legal values of a field, or a range
that code outside its writer lists, picks from, cuts, or checks against. A value
the owner approved counts as a set of one. Every reader of a set gets all of it.
A reader that gets only part has that part and its reason written in the spec.

This rule owns one thing: following a changed set to its readers and proving it
arrives. Finding a fact's owner and its other writers stays with
`.agents/rules/single-source-of-truth.md`.

## What counts as a change

Adding, removing, renaming, moving, narrowing, or merging members of a set;
changing their meaning or allowed range; changing how much of a set a reader
gets.

## What is not covered

A change no code outside the writer can see, such as renaming a private
constant, and a single value the owner never approved.

## What each stage does

- **Spec:** appendix part H of `.agents/skills/spec/references/spec-template.md`
  lists each changed set, every reader, how much each reader gets, the scenario
  that proves it, and one runnable search that found the readers. The
  document-quality critic reruns that search.
- **Build:** the proving scenario's test shows, through the entry point a caller
  uses, that the set reaches every listed reader, or for a removal that no
  former reader still expects it. A reader another scenario already proves cites
  that scenario.
- **Code review:** the `code-reviewer` lens reports a `HIGH` finding citing this
  rule when a diff changes a set with no part H row or no such test. Adding the
  row or the test passes it; a diff with no spec needs only the test.

## Why

A stored list or enum can silently be read only in part by a downstream consumer
(for instance taking only the first entry of a multi-value configuration) while
every unit test passes. Tracing every reader and proving arrival closes that gap.
