---
trigger: model_decision
description: "Architecture rules for LLM call sites: context ordering, caching, retries, token budgets, cut-off handling, and conversation management."
---

# LLM Call Architecture

Applies to any change that adds or alters an LLM call site (forward-only;
existing call sites are not audited unprompted).

Definitions (owned here once):
- **LLM call site:** code that builds, sends, retries, or records the usage of
  an LLM request, including the assembly of its context and its retry path.
- **Repeat-call flow:** two or more requests that share a leading part of their
  context (a retry, a tool-loop round, or a later step reusing the same context).
- **Tool loop:** one model choosing its next tool call, round after round.
- **Refused answer:** an answer to a request that a check rejects (shape, IDs,
  or a stated constraint) before the same request is asked again.

## The rules

1. **Fixed context order, earlier entries never changed.** Collect a request's
   context in one fixed order: stable material first (system instructions, tool
   schemas, standing instructions, material unchanged across the flow's calls),
   volatile material last (this call's inputs, newest turns). A conversation
   only grows by appending; never edit, reorder, or remove an earlier turn
   except under a rule 9 budget strategy. Every repeat-call flow declares its
   stable prefix through the project's single prompt-cache seam (when one
   exists) and verifies cache hits where supported.
2. **A refused answer is fixed inside the conversation.** A retry appends one
   short correction turn naming what the check rejected. Never rebuild or
   re-send the request from scratch; keep the refused answer as the model's own
   turn unchanged, and keep correction templates in prompt files. Review or
   repair loops keep a round ledger under
   `.agents/rules/review-loops-remember-and-end.md`.
3. **Each piece of material appears once per request.** Place always-needed
   material once in the stable prefix. Fetch conditionally needed or large
   material on demand via a tool instead of pasting it upfront.
4. **Every call records its tokens per step.** Attribute input, cache-read,
   cache-write, and output tokens to the logical step name through the project's
   single usage/spend recorder rather than ad-hoc counters at call sites.
5. **Loops stop on no progress; LLM versus code is a stated choice.** A tool
   loop's primary guard detects no progress (identical tool call and result
   repeated, identical refusal repeated, or A→B→A oscillation). A fixed count cap
   is only a measured safety net, never the primary guard. Code decides exact,
   closed checks (schema shape, IDs, counts, links, arithmetic); an LLM decides
   open-ended language, meaning, and judgment. State that choice in the spec.
6. **Every call receives everything relevant unless excluded for a stated reason.**
   Inclusion is the default. The call's spec names what the call decides, lists
   its context inventory (stable prefix, per-call input, or fetch tool), and
   justifies each exclusion by one of five reasons: (a) not produced yet when
   the call runs; (b) forbidden by a standing isolation/scope rule; (c) the
   decision cannot depend on it; (d) already provided in another named form;
   (e) provably degrades receiver quality. Size alone is never an exclusion
   reason — large material travels by reference plus a fetch tool (rule 3).
7. **Output and thinking limits are planned, and a cut-off is never read as an answer.**
   Size the output cap for declared answer size plus reasoning allowance and
   fail loudly if the sum exceeds the model's maximum. Treat finish reasons like
   `length` / `max_tokens` or a truncated stream as a cut-off error — never
   parse it as a complete answer and never retry the same cap unchanged.
8. **Every request has a stated token budget and stays inside it.** Check input
   size against the budget and fail loudly with numbers on overrun; never
   silently truncate. Bound tool outputs and shape prompts for how the receiver
   reads them.
9. **A conversation that can outgrow its budget declares its management strategy.**
   Name one explicit strategy in the spec: a structured per-round ledger,
   threshold compaction preserving contract-bearing text verbatim, or clearing
   old tool results while keeping calls. Each rewrites earlier context only at
   its declared boundary, starts a new cached prefix, and logs the event.

## How specs and reviews apply it

- **At design time (`.agents/skills/spec/agents/contract-analyst.md`):** for
  every new or altered LLM call site, verify the spec states rules 1–9; report
  missing items citing the rule number here.
- **At code review (`.agents/specialists/prose-accuracy-reviewer.md`):** check
  rules 1–9 across the touched call site, its context assembly, and its retry
  path, not only changed lines.
