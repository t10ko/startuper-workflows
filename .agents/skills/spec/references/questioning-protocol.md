# Questioning protocol

This reference belongs to the spec workflow's questioning framework — read it when a choice needs classifying, before opening `AskUserQuestion`, or before a decision workshop.

## Four levels of questions

Classify every discovered choice before deciding who answers it.

### Level 1 — Behavioral requirement

Examples:

- Who may perform the action?
- What happens when the resource is expired?
- Is history retained or overwritten?
- What does the user observe after partial failure?

These MUST be resolved or explicitly left open. They belong in the specification.

### Level 2 — Data or external contract

Examples:

- Identity, ownership, cardinality, uniqueness, lifecycle, retention, and consistency semantics.
- Request/response fields, event meaning, error categories, idempotency behavior, and compatibility promises.

These MUST be resolved when relevant. They also belong in the specification.

### Level 3 — Engineering design decision

Examples:

- Separate relational table versus JSON/embedded representation.
- Transaction boundary or outbox strategy.
- Synchronous versus asynchronous integration.
- Index strategy derived from required access patterns.
- Fixed pattern, threshold, or rule versus a judgment-based mechanism that generalizes across the system's known input diversity.
- Configuration or feature-flag strategy for rollout and reversibility.
- Caching strategy, including staleness tolerance, invalidation trigger, and key scope.
- Asynchronous or background-job execution model, including spawn semantics, buffering or chunking, and detached-versus-awaited behavior.
- Cost or rate-limit budget strategy for a paid or throttled dependency.

Resolve these in adaptive or `--design` mode only when the choice is materially coupled to correctness, security, data lifecycle, compatibility, scale, migration, or operations. In `--requirements-only` mode, record them as `Open (Level 3)` decisions in the decision list instead.

### Level 4 — Local implementation discretion

Examples:

- Function names.
- Private helper structure.
- Exact source files.
- Small refactors.
- Equivalent library calls.

Never ask about these and never let them block specification readiness.

When uncertain between levels, ask: **Would two implementations that choose differently still satisfy the same observable contract and important engineering constraints?** If yes, it is probably Level 4. If not, it belongs earlier.

## Who answers

- **The coordinator** decides every choice, at any level, that the repository's rules, evidence, or established patterns settle, and logs it as a coordinator decision the owner can override at approval.
- **The owner** answers only what nothing in the repository settles: a new behavior, a UX choice, an asset, an architecture direction, a scope split, or a budget overrun.
- **Nobody** is asked about Level 4.

An owner question is a decision the draft carries as `Open` or `Tentative`, its Level on the decision's Status line; the answer turns it `Accepted` with `Decided by: owner`.

## Asking the owner

There is no cap on how many questions the owner is asked: every choice nothing in the repository settles is asked, and no choice the coordinator can settle is asked. Owner directive, 2026-10-07: the former four-question cap, which handed every lower-ranked owner decision to the coordinator, is removed.

Ask in batches of up to four — the most one `AskUserQuestion` call holds — sending the calls back-to-back, most consequential decision first.

- Save the specification before opening the first call.
- Never repeat the questions in chat prose, and keep any prose before the call under 120 words.
- **Zero-ID Question Header**: use a concise, descriptive domain header. Never include internal tracking IDs (`D-xxx`, `REQ-xxx`, `AC-xxx`, `F-xxx`, or `Q-xxx`) in question headers, question text, or selectable options.
- **Unified Plain-Language Context Block**: frame each question with a single plain-language paragraph (2-3 sentences) answering what the component is, why it matters, and the current situation, without unexplained jargon.
- **Symmetric Outcome-Based Options**: format every option as `[Action] — [Operational Impact/Tradeoff]`, two to four genuinely distinct options.
- Put the best-supported option first and mark it `(Recommended)`; it is the option the draft already carries as `Tentative`.
- Preserve the custom/Other answer path, and use `multiSelect: false` unless options are truly independent.
- An answer that comes back empty or auto-resolved decides nothing (`.agents/rules/consent-empty-answer.md`): ask that batch once more; after a second, those items stay open, are listed in the completion report, and hold the specification below `Engineering-ready` when one is a Level 1 or 2 blocker.
- If the tool is unavailable, say so once and ask all the questions together in one plain-text message.

A choice that surfaces later — from a critic or from an answer — gets the same test: the coordinator decides it and names it at the approval question for override when the repository settles it; otherwise it goes to the owner in one more batch.

## Decision workshop (`--workshop` only)

Entered only when the owner asks — the `--workshop` flag, or the owner saying `workshop` or `go deep` — for a decision that is consequential, hard to reverse, data- or security-sensitive, or carries real tradeoffs.

On first entry, state the in-workshop commands (`panel`, `challenge`, `compare A and B`, `recommend`, `accept`, `park`, `normal mode`) and the exit commands (`finish spec`, `done`, `stop`) once.

For one active decision:

1. Record its internal tracking ID (e.g. `D-003`) in the specification, never in the question.
2. State the decision and why it matters in plain language.
3. Identify the decision criteria.
4. Compare two to four credible options.
5. Surface the strongest benefits, costs, failure modes, hidden assumptions, reversibility, and second-order effects.
6. Give a recommendation and confidence when supportable.
7. Ask one `AskUserQuestion` that advances the decision, with symmetric outcome-based options.
8. Stay on the same decision until it is accepted, parked, or sufficiently understood, distinguishing `Open`, `Tentative`, `Accepted`, and `Parked`.

After four exchanges on one decision, give a compact recap:

```markdown
Established: ...
Still uncertain: ...
Current leaning: ...
```

The owner may say:

- `panel` — run a three-lens decision panel through `spec-risk-analyst`: user and business outcome; correctness, security, privacy, and abuse resistance; compatibility, reversibility, data integrity, operations, and long-term complexity;
- `challenge` — present the strongest case against the current leaning;
- `compare A and B` — deepen only that comparison;
- `recommend` — make the best-supported recommendation and ask for acceptance;
- `accept` — finalize the current decision;
- `park` — record it unresolved and move on;
- `normal mode` — return to the batched questions for whatever remains.
