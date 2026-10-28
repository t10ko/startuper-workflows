# No Unjustified Killswitches or Feature Flags — background

The incident, rationale, and detail behind `.agents/rules/no-unjustified-killswitches.md`, moved here so the rule itself stays short. The rule is the owner of what to do; this file explains it.

## Origin

Recorded 2026-09-09 at the user's explicit request, after removing a
speculative feature flag that guarded active core behavior without an
operational deployment requirement.

## Why, in the project's own terms

This codebase follows strict MVP contracts: no backward compatibility,
shims, or dual-paths; replace contracts immediately across producers,
consumers, and tests in the exact same diff; fail fast on bad input.

Speculative killswitches and flags introduce significant hidden costs:
- **Dead dual-paths**: Every toggle creates two branching execution paths across the application and tests. The disabled path is either completely untested or tests mock/dead behavior that will never run in production.
- **Contract dilution**: Wrapping a required invariant or core pipeline stage in a toggle obscures what the system's actual contract is, encouraging callers and tests to bypass errors rather than resolving them.
- **Configuration rot**: Toggles accumulate in the project's configuration files and config modules, bloating configuration, increasing cognitive parse time (>15s rule), and leaving obsolete flags long after the feature is stable.

Default behavior must run directly and unconditionally. If a new architectural feature or mechanical gate is accepted, it replaces the old contract outright.

## Related rules

- The project's MVP contracts — "No backward compatibility, shims, or dual-paths. Fail fast on bad input."
- `.agents/rules/no-unjustified-fallbacks.md` — a fallback must not substitute for establishing what the contract actually is.
- `.agents/rules/architectural-reliability.md` — Prefer simplicity; minimize states and transitions; eliminate failure by construction.
