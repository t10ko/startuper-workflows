# One Value, One Owner — background

The incident, rationale, and detail behind `.agents/rules/single-source-of-truth.md`, moved here so the rule itself stays short. The rule is the owner of what to do; this file explains it.

## Origin

Recorded 2026-08-11 at the user's direction, after a review found one semantic
value in two writable stores.

## Why

Drift is silent by construction: both copies are individually valid, so nothing
inspecting either alone can catch it, and the failure surfaces far from its
cause, in whatever computed from the stale one.

## Against the neighbouring rules

`architectural-reliability.md` items 4 and 6 ask a design to define its own
source of truth — satisfiable while still adding a second store for a value
that already had an owner elsewhere. The repair is collapsing to one owner,
never synchronizing the copies: synchronization is the shim the
no-dual-paths contract prohibits.
