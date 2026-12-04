# The critic wave

This reference belongs to step 5 of the spec workflow — read it when dispatching the critics or acting on their findings.

The critics audit the written specification once, in one wave, while the owner answers the questions. Nothing triggers an audit on a count of decisions, and no second wave runs by default.

## Who runs

| Size class | Critics, dispatched together |
|---|---|
| Small | one `spec-adversarial-critic`: the quality audit and the readiness simulation over the whole specification |
| Medium | up to three `spec-adversarial-critic` agents, one lens each: (1) document quality across the whole specification; (2) readiness as the implementer and the tester; (3) readiness as the consumer — UI, API, or operator — when the change has one |

The quality lens and the implementer-and-tester lens read the whole specification; cross-section consistency is the quality lens's assignment. The consumer lens reads only the shared spine (§1, §2, §4, §5) and the appendix parts its consumer touches (A, D, E, G), located with `rg -n '^#{2,3} '` against the specification path.

Each critic reads its part of the specification, the grounding artifact, and the history packet (`tmp/spec-packets/<spec-slug>-history.md`) — before reading any grounding artifact body it follows `.agents/references/grounding-freshness.md` — and reads source only to verify a claim the specification makes, to settle a contradiction against the grounding record, or to cover a surface the research never reached. Each writes `docs/specs/audits/<spec-slug>-critic-<lens>.md` within the report size `SKILL.md` §2 sets, which its brief names, and returns its bounded card.

## What the quality lens checks

Completeness; clarity and one canonical term per concept; consistency across requirements, matrices, flow tags, design decisions, and acceptance criteria; testability and measurability; authorization completeness; data-semantic completeness; failure, partial-failure, and concurrency coverage; compatibility and migration coverage; scenario coverage — every requirement lists each distinct scenario once, no value variant written as its own scenario, and no scenario aimed at a file rather than a behavior; literal-compliance loopholes; implementation detail that is not an external constraint; the **Foundation check** block in `## 3`; **Related design records** — every path-overlapping unbuilt design in `tmp/spec-packets/<spec-slug>-history.md` (and any title-list unbuilt design named as same-subject in the Foundation check block, excluding the source note in note mode) has a matching `### D-<nnn> — Related design \`<path>\`` record in `## 5. Decisions` whose `- **Decision:**` is `build on`, `amend D<n>, D<m>`, or `not build on: <non-empty reason>`, and a missing record or `not build on:` without a reason is a `Blocker` finding naming the design (a design seen only in the title list needs no record); and the size budget.

Every quality finding names its affected IDs or sections, its consequence, and a severity: `Blocker`, `Important`, or `Polish`.

## What a readiness lens asks

> Assume you must implement and verify this task without inventing product behavior or high-cost design. What questions are still unanswered?

Every returned gap is classified as a `Requirement gap` (Level 1), `Contract/data gap` (Level 2), `Material design gap` (Level 3), `Implementation discretion` (Level 4), or `Not a real gap` (already answered or irrelevant), and names the affected section, why the answer matters, the consequence of guessing, and a recommended default when the evidence supports one.

## Acting on the findings

The coordinator:

1. deduplicates the findings across critics;
2. verifies each one independently against the specification and the repository, rejecting unsupported speculation — a critic's question never becomes an owner question automatically;
3. fixes every evidence-backed finding with a targeted edit to the named section;
4. decides any finding that needs a choice, logged for override at approval (`questioning-protocol.md`, "Who answers").

## Readiness policy

- An open Requirement gap, Contract/data gap, or authorization blocker blocks `Requirements ready`.
- In adaptive or `--design` mode, an open high-impact Material design gap blocks `Engineering-ready`.
- In `--requirements-only` mode, material design gaps are carried as `Open (Level 3)` decisions in the decision list and block nothing.
- Implementation discretion never blocks readiness.

## When one more check runs

Only when an answer or a fix changed scope, permissions, state or data semantics, or a contract materially: re-dispatch the single specialist that owns the changed sections, once, on those sections only. A newly in-scope surface was never researched, so that specialist reads it from source.
