# Deliver a Closed Domain to Whoever Must Produce It — background

The incident, rationale, and detail behind `.agents/rules/deliver-closed-domains-to-producers.md`, moved here so the rule itself stays short. The rule is the owner of what to do; this file explains it.

## Against the neighbouring rules

`root-cause-before-guardrails.md` explains why the fix is delivery rather than
a better error message: the check is not the bug. `no-unjustified-fallbacks.md`
covers the swallowing half — a fallback that hides a contract violation reports
nothing and ships something wrong.
