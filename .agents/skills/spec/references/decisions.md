# Decisions

This reference belongs to steps 3 and 6 of the spec workflow — read it when a choice depends on runtime behavior, when a spike brief returns, or when applying the owner's answers.

## Recording a decision

Every settled choice goes into the one decision list (the template's §5) with its status and who decided:

- `Accepted`, decided by the owner — an answer to one of the owner's questions or to the approval question;
- `Accepted`, decided by the coordinator — a choice the repository's rules, evidence, or patterns settled, and every low-risk default the draft applied; the approval question names each so the owner can override it;
- `Tentative` — the recommended option the draft carries while the owner's round is open, its Status line carrying the question's Level;
- `Open` — a question nothing has answered yet, its Level on the Status line and its recommended option inside the Decision line;
- `Parked` — an open engineering decision with a safe boundary;
- `Implementation discretion` — a deliberate choice left to the builder, recorded so no reader mistakes it for a gap.

For an `Open` Level 3 decision with fewer than two distinct approaches on the table, the risk analyst's report supplies two to four candidates; the decision's Evidence line cites that report by path — the spec never restates the candidates, and the report stays the single home of the rejected options.

## Empirical hand-off (never auto-dispatch)

When a Level 3 decision cannot be settled by analysis because it depends on unknown runtime behavior — accuracy, feasibility, or performance over real data (the "fixed rule versus judgment-based mechanism" example is the archetype) — offer `technical-spike` to the owner as an option in that decision's own question. Never run code and never dispatch a spike automatically: spec is forbidden from running code, and technical-spike never auto-invokes. If the owner declines the spike, the decision **defaults to Parked** as an Open engineering decision with the empirical question recorded verbatim (this does not block `Requirements ready`, but blocks `Engineering-ready` unless deferred with a safe boundary); accept-on-judgment, flagged "unverified — not empirically validated," only when the owner explicitly vouches for a design. Never silently guess a runtime fact. Only the analytically-unresolved surviving candidates are carried into the spike, so no live-call budget goes to approaches already eliminated.

A returned spike brief updates the decision through this verdict → state crosswalk (the brief is the source of truth for what was measured; the decision is the source of truth for what was decided; a passing brief is never itself an accepted decision):

| Spike verdict | Decision status | Next |
|---|---|---|
| Clean winner | Accepted | cite the winning script through the decision's Evidence line; the baseline's agreement interval is the regression reference |
| No winner | Open (if re-scoping) or Parked (if awaiting a boundary) | record the real gap; re-scope or escalate; never force Accepted |
| Ambiguous / split | Tentative → Accepted after the owner picks the axis | the trade-off is one `AskUserQuestion` |
| Indistinguishable | resolved by a non-empirical criterion, or Implementation discretion | revert to cost and simplicity; never force a winner |

## Applying an answer

For every owner answer:

1. Update the decision and its status.
2. Replace invalidated wording.
3. Update requirements, scenarios and their flow tags, other decisions, and appendix parts where the answer reaches.
4. Recheck that every touched requirement still lists each of its distinct scenarios once.

Every step is a targeted edit to the named sections, never a full rewrite. An answer that picks the recommended option only turns its `Tentative` into `Accepted`.
