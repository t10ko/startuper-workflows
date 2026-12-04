---
trigger: manual
---

# Rules

## Structure

Every rule is one top-level Markdown file in this folder. List the folder to see
them; each file's frontmatter says when it loads. `response-contract.md` shapes
every message to the user.

## What loads, and when

Root `AGENTS.md` is the always-loaded core. Antigravity also loads
`response-contract.md` on every turn through its native `always_on` trigger
because the writing rule applies to every user-facing message. Other rules load
when cited or matched. Each declares an Antigravity `trigger:` — `glob` with a
`globs:` string listing the exact same patterns as its Claude Code `paths:` key,
`model_decision` with a `description:` for a file read only when a line cites
it, or `manual` for this index. Antigravity truncates a rule file past 24,000
bytes, so `AGENTS.md` and every `glob` / `always_on` rule stay under that cap.

## Claude Code projection

Every file in this directory is read directly by Antigravity and Gemini CLI.
Claude Code projects this directory into `.claude/rules/` as one relative
symlink per file instead of a single directory symlink, so it can control what
auto-loads via two independent mechanisms:

**Exclusion — no symlink at all.** Which files are excluded is defined in
exactly one place, and it is not this file: the `CLAUDE_RULES_EXCLUDED`
constant in `tests/unit/test_claude_projection.py`. Read the set there. This
section deliberately does not restate member names (`single-source-of-truth.md`).
A file earns exclusion when a live `PreToolUse` hook under `.agents/hooks/`
enforces it regardless, when its essential line already lives in `AGENTS.md` and
cites the file on demand, when a `UserPromptSubmit` hook already injects it, or
when it is this index.

**Deferral — projected, carrying a `paths:` frontmatter key.** Claude Code loads
such a file only once it reads a matching path. Which rules are scoped this way
and behind which globs is defined in exactly one place: the
`EXPECTED_DEFERRED_RULE_GLOBS` constant in
`tests/unit/test_claude_rules_payload_budget.py`. Read the set there. Deferral
is safe when a rule can only be broken by editing files its own globs match, or
when its essential line already lives in `AGENTS.md`.

Two costs of deferral:
- A `paths:` glob that matches no real file defers the rule forever and silently.
- Broad globs like `**/*.py` defer the rule only for agents that never open a
  matching source file.

## Rules vs Skills

- **Rules** define standards, conventions, and checklists that apply broadly.
- **Skills** (`skills/` directory) provide deep, actionable procedures for
  specific workflows.

Rules tell an agent _what_ to obey; skills tell an agent _how_ to run a workflow.
