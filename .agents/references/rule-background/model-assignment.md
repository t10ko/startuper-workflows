# Which Model Every Subagent Gets — background

The rationale and measurements behind `.agents/rules/model-assignment.md`, kept here so the rule itself stays short. The rule is the owner of what to do; this file explains it.

## Origin

Measurement showed 93% of implementer subagent turns running on the heaviest
model when per-plan tier tables were permitted to override an agent definition's
pinned model, consuming roughly a quarter of a weekly usage limit.

## Against the neighbouring rules

`.agents/rules/single-source-of-truth.md` is why this file is the sole owner:
a model choice stated in a plan and again in an agent definition is two
writable stores of one value, and the drift between them is silent until a
usage bill shows it. The repair is collapsing to one owner rather than keeping
copies in step.

## Why Haiku is excluded (rule 1)

A controlled trial comparing lightweight Haiku scouts against Sonnet scouts
sampled 8 claims from each of 9 Haiku reports and 5 Sonnet reports:

- False claims: 4 of 72 (Haiku), 0 of 40 (Sonnet).
- Usable as-is: 4 of 9 (Haiku), 4 of 5 (Sonnet); none needed redoing.
- Answered only part of the question: 2 of 9 (Haiku), 0 of 5 (Sonnet).
- Cost: ~$0.59 against ~$1.80 per run — 3x, not the 20x list-price gap, because
  runs crossed the long-context pricing tier.

The small per-run saving is dwarfed by a single redo triggered by a false
"only this place" claim.

## Rule history notes

- **Rule 5 (retired):** previously covered legacy ZCode routing; the number is
  preserved so citations of rules 6–10 remain stable.
- **Rule 6 (OMP):** maps definition pins (`sonnet`, `opus`, `inherit`) to OMP
  slots (`task`, `slow`, `default`) filled by `.omp/profiles/<provider>.yml`.
- **Rule 7 (`final-check`):** runs on the provider's strongest model only for
  `Profile: flash` runs.
- **Rule 8 (single lead model):** no step of a run manually switches the lead's
  model mid-run.
- **Rules 9–10 (Codex & Antigravity):** centralize each host's specialist model
  and reasoning-effort projection in one table.
