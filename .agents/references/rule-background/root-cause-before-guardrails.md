# Root Cause Before Guardrails — background

The incident, rationale, and detail behind `.agents/rules/root-cause-before-guardrails.md`, moved here so the rule itself stays short. The rule is the owner of what to do; this file explains it.

## Origin

Recorded 2026-07-22 from a live session.

## Why

**Why:** In a debugging session, a guardrail was proposed (block a known-bad
empty state before commit, reject vacuous declared facts) for a
multi-stage generation-pipeline bug without first asking why the underlying
agent/model behavior produced the bad state. The user pushed back with a
clean test: if fixing the root behavior wouldn't still need a guardrail,
then fixing the behavior IS the fix — guardrails are only for cases where
the bad state can still occur despite a correct root fix (e.g., inherently
unpredictable LLM output, untrusted input).
