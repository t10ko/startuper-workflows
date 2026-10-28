# Always-Active Skills — background

The incident, rationale, and detail behind `.agents/rules/auto-skills.md`, moved here so the rule itself stays short. The rule is the owner of what to do; this file explains it.

## response-contract

- This section deliberately states no rules of its own. It replaces the former `brief-chat` and `conversational` sections, which contradicted each other on reply length and mandated the process narration the contract now forbids.

## no-overfitted-fixes

- Distinct from `architectural-reliability`'s anti-speculation stance, not in tension with it:
  that rule blocks building for merely-hypothetical future needs; this rule blocks under-building
  for variation that is already certain (e.g. "this pipeline ingests arbitrary user documents" is a stated
  fact today, not a hypothetical).
