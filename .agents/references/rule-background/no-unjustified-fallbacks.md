# No Unjustified Fallbacks — background

The incident, rationale, and detail behind `.agents/rules/no-unjustified-fallbacks.md`, moved here so the rule itself stays short. The rule is the owner of what to do; this file explains it.

## Why, in the project's own terms

This is an MVP / Alpha. Seeing real problems as they arise is worth more
than surviving them quietly. A bug that surfaces gets fixed; a bug absorbed
by a fallback stays in the system, and the fallback makes it look handled.

That is the deeper harm: an unjustified fallback is not merely dead weight,
it is **concealment**. It converts a signal into silence, at the exact
moment the signal was most useful.

Two consequences follow, and both were observed in the triggering case:

- **The alternate branch is often unreachable**, so it is untested code that
  documents a contract the system does not actually have.
- **When it is reachable, it degrades instead of stopping.** Falling back to
  a "close enough" input produces a plausible wrong result, which is harder
  to detect than a crash and can travel a long way downstream before anyone
  notices.

## The triggering case

A `prepared_input or raw_input`-shaped fallback in a scope-resolution path.
Three findings, each independently sufficient:

- **Unreachable.** An upstream stage writes the prepared artifact for every
  input, unconditionally and ungated by language, and the loader raises
  when the artifact is absent. By the time the pipeline runs, the list is
  always populated.
- **Contradicted elsewhere.** Two other consumers treat the same empty state
  as an error, raising on the missing prepared input. The scope path alone
  disagrees, silently.
- **Degrades if it ever fires.** The prepared input is the processed,
  control-plane form of the content. Falling back to raw source feeds
  unprepared text to downstream LLM reasoning stages — a silent quality
  regression in boundary judgment, with no error and no log.

The honest shape is a required input: if the prepared input is absent, that
is a defect upstream and the run should say so.

## Related rules

- `.agents/rules/root-cause-before-guardrails.md` — a guardrail must not
  substitute for fixing the root behavior. This rule is the adjacent case: a
  fallback must not substitute for establishing the contract.
- `.agents/rules/architectural-reliability.md` — "Can any failure be
  eliminated by construction?" A required input that is always present by
  construction needs no fallback.
- The project's MVP contracts — "No backward compatibility, shims, or
  dual-paths. Fail fast on bad input."
