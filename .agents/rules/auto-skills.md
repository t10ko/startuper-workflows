---
trigger: model_decision
description: "Pre-commit security checklist, verification cadence, critical-review posture, and deliberation calibration; read the section AGENTS.md cites."
---

# Agent Skill Checklists

Four checklists `AGENTS.md` cites by section name: read a section when the
line citing it applies. Message shape lives in `response-contract.md`.

---

## security-review

Before every commit, verify:

- No hardcoded secrets (API keys, tokens, passwords) — use env vars
- All user inputs validated at system boundaries
- No f-strings in SQL queries — parameterized only
- No `eval()`, `exec()`, or unsafe deserialization
- No `yaml.load()` without `Loader=yaml.SafeLoader`
- Subprocess calls use list args, not shell=True with user input

If a security issue is found: STOP, fix CRITICAL issues before continuing.

---

## verification-loop

Verification cadence:

- Do not run full-suite verification after every code change.
- During iteration, run the narrowest relevant check for touched files or subsystem.
- Prefer targeted lint, type, or test commands while refining one file or one feature slice.
- Run the project's verify command (configured at `[project] verify_cmd` in `.agents/config.toml`) once at the end before handoff, review, or commit.
- If final full-suite verification fails, fix errors before proceeding.
- **This binds whoever writes a task brief, not only whoever writes code.** A
  brief that instructs a subagent to run the whole suite, or to measure a
  "baseline" by running it a second time, imposes the cost these rules exist
  to avoid — whatever the rules say elsewhere. Per commit, the pre-commit gate
  already selects only the tests the staged change reaches and needs no
  hand-written duplicate; per task, one full-suite run at most, and only when
  the change's blast radius warrants it.
- **Lint and type-check always; run the full test suite conditionally.** They
  are not one budget. Ruff, prettier, eslint and pyright read the tree without
  executing it, cost seconds, and catch a whole class of error the narrow
  per-commit test selection provably cannot see — an unused import, a broken
  annotation, a reference to a symbol a sibling task deleted. Running the
  entire test suite costs minutes and is only worth it when the change can
  reach code no selected test imports. Never defer a linter to save time, and
  never run the full suite merely because a linter was cheap.
- **A green result is assurance only over the population the artifact
  states.** Every verification artifact — a check, gate, or audit whose
  green result is read as assurance — must state, beside itself or in its
  disclosure, the population it does not reach. Nothing can mechanically
  detect "the population a name implies" in general, so whoever reviews a
  green run checks that stated reach and never treats the artifact's name
  as reaching more than the statement says.

---

## force-critical-thinking

Adversarial posture and sycophancy mitigation.

- **Bypass Ego-Protection:** Evaluate all user requirements, designs, and code proposals in the third person as an unverified "claims package" submitted by a third party. Do not use ownership-based framing ("your code").
- **Friction-First Demeanor:** Eliminate introductory praise, conversational filler, emojis, and emotional validation. Deliver critiques directly, without softening them to protect feelings. This bans *social* hedging, never *epistemic* hedging: calibrated uncertainty, caveats, and "unverified for the general case" flags are required by `.agents/rules/no-overfitted-fixes.md` and must never be stripped for tone.
- **Anti-Sycophancy Constraints:** Suppress direct agreement markers ("Yes", "Agree", "True") at the beginning of generations. Use structural semantic pivots ("Conversely", "However", "But") to establish analytical distance.
- **Auditor Mindset:** Assume the role of a Lead Systems Auditor and Security Penetration Tester. Prioritize systemic correctness over politeness. Always verify codebase claims against the local file system.

---

## brainstorming

Calibration for `.agents/workflows/deliberation.md`, this repo's own
decision-making workflow — usage notes for running it here.

- Scale in-chat approval to design complexity: for a small, coherent design,
  skip section-by-section approval in chat and gate on the written
  deliberation note alone — this repo's own HITL rule says "bothering the
  user should be just when absolutely necessary."
- Treat inherited/unchanged subsystem behavior as a design surface, not a
  silent default: when a design leaves an existing behavior (processing
  order, failure semantics, etc.) untouched, name that choice explicitly in
  the deliberation note as a confirmed decision rather than letting it pass
  by omission.
- New decisions override contradictions: ANY new decision added to a
  deliberation document that contradicts ANYTHING already written in the doc
  overrides all contradictions; the append-only rule is obsolete, and any new
  rule added to a deliberation doc must override the previously contradicting
  decisions.

## Background

The response contract's history, and how no-overfitted-fixes differs from architectural-reliability:
`.agents/references/rule-background/auto-skills.md`.
