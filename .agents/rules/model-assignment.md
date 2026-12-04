---
trigger: glob
globs: "**/.agents/specialists/**,**/.agents/skills/implement/**"
paths:
  - "**/.agents/specialists/**"
  - "**/.agents/skills/implement/**"
---

# Which Model Every Subagent Gets

This file is the **only** place in this repository that decides which model a
dispatched subagent runs on, and which model the `/implement` lead runs on for
the whole run (rule 8). No plan, spec, brief, skill, workflow, group, tier
table, escalation ladder, or agent definition may state, raise, lower, or
override a model choice. If another file appears to, that file is wrong and is
fixed by deleting its copy and linking here — never by reconciling the two.
Never introduce a tier, a level, a floor, a ceiling, a class, or any other
name for a model choice; those names are how a second owner gets created.
The derived exceptions are the generated OMP roster (the `.omp/agents/` links
and `.omp/settings.json`, written only by `.agents/scripts/generate_omp_roster.py`)
and the generated Codex roster (`.codex/agents/`, written only by
`.agents/scripts/generate_codex_setup.py`): each translates every definition's pins
(rule 4) for a host that cannot read them — neither chooses.

## The rule

**1. No definition or dispatcher selects Haiku.** Rule 2 preserves the parent's effective settings during inheritance.

**2. `sdd-implementer` inherits the invoking session's effective model and reasoning effort.** This covers builders, fixers and retries. Claude Code uses `model: inherit` without an effort field. Codex omits both profile fields. Antigravity uses native inheritance of both settings or passes the exact model-and-effort variant reported by the parent. If the available route cannot preserve both, use a verified alternate or keep an authorized direct repair in the lead. Other implementation roles use Sonnet unless rule 7 names them.

An implementation role is any subagent whose output changes project source —
product source files, `tests/`, scripts, a prompt file, a config file, or any
other file that is part of the product rather than a description of it.
`sdd-implementer` and `code-simplifier` are implementation roles today.

**3. An investigation role runs Sonnet by default, and may run Opus when the
dispatcher states a concrete reason in the dispatch prompt — except the review
roles whose own definitions pin Opus: `silent-failure-hunter` and
`security-reviewer`. That list is the definition-pinned exception class this
rule owns; it changes here and in the definitions in the same diff, never in
one store alone.**

An investigation role is any subagent whose only output is findings — a report,
a review, a plan, a scenario set, a diagnosis — written to its own notes file
and to nothing else. Scouts, analysts, critics, reviewers, debuggers, and
`Explore` agents are investigation roles. `final-check` also pins Opus but is
an implementation role under rule 7, not part of this exception class.

**4. Role definitions supply model selection.** Dispatch uses native role settings, except when rule 2 requires passing the observed parent variant to Antigravity.
`final-check` (rule 7) is the one implementation
role whose definition pins `model: opus`, and its dispatch passes no `model`
argument either. For an investigation role, a dispatch may pass
`model: opus` only under rule 3. A role with no definition here (Claude
Code's own general-purpose helper) and a definition with no `model:` line run
on `CLAUDE_CODE_SUBAGENT_MODEL` in `.claude/settings.json`, which carries rule
3's default. Claude Code's built-in `Explore` ignores that setting, so
`.agents/specialists/explore.md` replaces it under the same name.

**5. Retired.**

**6. On OMP a definition's `model:` selects a model slot, and the run
OMP provider profile chosen at launch fills the slot.** OMP reads no `.claude/agents` file and refuses a `model` argument
on a dispatch, so each `.omp/agents/` entry is a link to its definition and
`.agents/scripts/generate_omp_roster.py` writes `.omp/settings.json`, which maps
every agent whose definition pins `model: sonnet` to the `task` slot and
`model: opus` to the `slow` slot and `model: inherit` to the run's `default` slot. On OMP that map outranks the definition's
`model:` line. The OMP provider profiles under
`.omp/profiles/` are the only files that name an OMP model, and one is
loaded per run with `omp --config .omp/profiles/<provider>.yml`. No OMP
provider profile names Haiku (rule 1), and `.omp/config.yml` names no slot
model.

**7. The `final-check` agent of a run whose task file says `Profile: flash`
runs on the provider's strongest model.** Exactly one agent, defined in `.agents/specialists/final-check.md` with
`model: opus`, dispatched at landing after the closing verification, never in
a run whose task file says `Profile: claude`
(`.agents/skills/implement/references/landing-and-pr.md`). It fixes gaps, so
its explicit selection is owned here. On OMP it runs on the `slow` slot of the
run's OMP provider profile; on Antigravity it runs via `swarm(action="add")`
under rule 10, falling back to the lead running the check itself only when
`swarm` is unavailable.

**8. The lead of a run runs on one model from start to finish, and no step of
any run switches it by hand.** The lead's model is the host's
configured one: on OMP the `default` role of the profile launched with
`omp --config .omp/profiles/<provider>.yml`; on Antigravity the model the
owner launched the session with; on Claude Code the model the
session runs, unchanged by this rule. Run start records it
(`.agents/skills/implement/references/run-start.md`). The `/implement` skill
files name no model and point here.

**9. Codex projects each canonical specialist's model and reasoning effort into
`.codex/agents/` via `.agents/scripts/generate_codex_setup.py`.** The script reads the mapping below (failing on any
missing, duplicate, or `haiku`-pinned role); dispatches use the registered
profile with model unset, and the lead keeps its session model under rule 8:

- `gpt-6.2-sol` (`medium`): `Explore`, `plan-scout`, `diff-scout`, `web-researcher`, `document-writer`, `spec-discovery-scout`, `technical-spike-scenario-scout`.
- `gpt-6.2-sol` (`xhigh`): `code-simplifier`, `tdd-guide`, `technical-spike-candidate-runner`, `code-reviewer`, `typing-contract-reviewer`, `prose-accuracy-reviewer`, `pr-test-analyzer`, `dimension-reviewer`, `spec-contract-analyst`, `spec-risk-analyst`.
- `gpt-6.2-astra` (`xhigh`): `architect`, `spec-adversarial-critic`, `incident-debugger`, `security-reviewer`, `silent-failure-hunter`, `final-check`.

**10. On Antigravity, `swarm(action="add")` pins each specialist except the inheriting builder to its
assigned Gemini 4 model below; `invoke_subagent` (when `swarm` is
unavailable) maps `sonnet` to `'flash'` and investigation-only `opus` to
`'inherit'`.**

- `gemini-4-hydrogen-high`: `Explore`, `plan-scout`, `diff-scout`, `web-researcher`, `document-writer`, `spec-discovery-scout`, `technical-spike-scenario-scout` (and any undefined search role).
- `gemini-4-hydrogen-xhigh`: `code-simplifier`, `tdd-guide`, `technical-spike-candidate-runner`.
- `gemini-4-neon-high`: `code-reviewer`, `typing-contract-reviewer`, `prose-accuracy-reviewer`, `pr-test-analyzer`, `dimension-reviewer`, `spec-contract-analyst`, `spec-risk-analyst`.
- `gemini-4-neon-xhigh`: `architect`, `spec-adversarial-critic`, `incident-debugger`, `final-check`.
- `gemini-4-carbon-high`: `security-reviewer`, `silent-failure-hunter`.

## Claude Desktop orchestration sessions

The queue reads these assignments. The lean row covers both lean entry points. A child's specialists follow their usual role rules.

| Command | Family | Effort |
|---|---|---|
| implement | sonnet | high |
| lean | sonnet | xhigh |
| spec | opus | xhigh |

## Why builders inherit

The lead's effective settings determine how its builder executes the same work.

## Background

When and why this rule was recorded, and how it sits beside its neighbouring rules:
`.agents/references/rule-background/model-assignment.md`.
