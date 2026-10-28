# No Hardcoded Pattern Names in Prompts — background

The incident, rationale, and detail behind `.agents/rules/no-hardcoded-pattern-names-in-prompts.md`, moved here so the rule itself stays short. The rule is the owner of what to do; this file explains it.

## Origin

Recorded 2026-07-14 from a live session.

## Why

**Why:** This was said explicitly early in a design session ("your
suggestion regarding how to choose a structural boundary, including
mentioning titles explicitly, isn't good, it's an overfitting, there can be
many more such cases") and had to be repeated a second time
later in the same session when a prompt draft reintroduced
hardcoded language naming "a heading, a section title, a caption line, or
an unexplained table/list" directly. Naming specific structural types in a
prompt is the exact same overfitting failure as hardcoding them in code —
every future pattern that isn't named (a subheading, an epigraph block, a
footnote, a numbered step) stays uncovered, and the prompt looks fixed
while the underlying blind spot persists.
