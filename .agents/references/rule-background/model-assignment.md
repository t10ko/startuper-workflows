# Which Model Every Subagent Gets — background

The incident, rationale, and detail behind `.agents/rules/model-assignment.md`, moved here so the rule itself stays short. The rule is the owner of what to do; this file explains it.

## Origin

Recorded 2026-09-12 at the user's direction, after measurement showed 93% of
implementer subagent turns ran on the deepest tier, costing roughly a quarter
of a week's usage limit, because a plan's per-group tier table was permitted
to raise the implementer above the model its own definition pinned.

## Against the neighbouring rules

`.agents/rules/single-source-of-truth.md` is why this file is the sole owner:
a model choice stated in a plan and again in an agent definition is two
writable stores of one value, and the drift between them is silent until a
usage bill shows it. Its ban on keeping the copies in step is why the repair
is collapsing to one owner rather than synchronizing them.

## The cheapest-tier trial

From 2026-10-10 `plan-scout` and `diff-scout` ran the cheapest tier; it ended
2026-10-15 at the user's direction, both back on the standard-capability
model. `plan-scout` ran 9 times; `diff-scout` was never dispatched. A blind
check sampled 8 claims from each of the 9 cheapest-tier reports and 5
standard-capability `plan-scout` reports (2026-10-05):

- False claims: 4 of 72 (cheapest tier), 0 of 40 (standard capability).
- Usable as-is: 4 of 9 (cheapest tier), 4 of 5 (standard capability); none
  needed redoing.
- Answered only part of the question: 2 of 9 (cheapest tier), 0 of 5
  (standard capability).

A gap this size arises by chance about one time in six at this sample size.
The saving per run was smaller than one redo a false "only this place" claim
can cause, which decided it.
