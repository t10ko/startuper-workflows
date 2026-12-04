# Contributing

## Layout contract

```text
.agents/                  canonical, host-agnostic tree — the install unit
  AGENTS.md               orchestrator doc (root AGENTS.md and CLAUDE.md symlink here)
  workflows/              slash commands (markdown)
  skills/<name>/          SKILL.md + references/ + agents/ (+ agents/openai.yaml)
  specialists/            canonical specialist subagents (17 roles)
  rules/                  rules, projected to .claude/rules/ with language-agnostic paths/globs
  references/             grounding docs and rule backgrounds
  hooks/                  guard-hook entry points (python3, stdlib only)
  scripts/                orchestration & generator CLIs (python3, stdlib only)
  hooks.json              Antigravity hook wiring (routes through host_hook.py)
  config.toml             default tunables (consumers override via .agents.local.toml)
agentic_workflows/        stdlib-only Python 3.12+ runtime (repo-root package)
.claude/                  Claude Code / Claude Desktop symlinks, output styles, settings.json
.codex/                   Codex hooks.json + generated config.toml and agents/*.toml
.omp/                     OMP config.yml, TS pre-hook bridge, profiles, generated roster
tests/                    pytest suite; `make verify` = ruff + pytest + stdlib check
tools/                    repo-maintenance checks (check_stdlib_only.py)
install.sh / uninstall.sh consumer install tooling
```

Rules that keep this repository maintainable and project-agnostic:

1. **`.agents/` is the single source of truth.** Never edit `.claude/rules/…`,
   `.claude/agents/…`, `.omp/agents/…`, or generated `.codex/agents/…` files directly.
   Edit the canonical file in `.agents/` and regenerate host outputs with
   `./install.sh` (or the individual `generate_*.py` scripts).
2. **Runtime stays stdlib-only.** `agentic_workflows/`, `.agents/hooks/`, and
   `.agents/scripts/` must import Python 3.12+ standard library modules and nothing
   else (`python3 tools/check_stdlib_only.py` enforces this in `make verify`).
   External tools (`git`, `rg`, `gh`, optional `jscpd` via `npx`) are invoked as
   subprocesses, never Python package dependencies.
3. **Stay 100% project- and language-agnostic.** Never hardcode repository layouts
   (`src/`, `src-ui/`, `scripts/`), product names, or Python-only build commands into
   universal runtime code, rules, or workflows. Read consumer commands from
   `[project]` in `.agents.local.toml` / `.agents/config.toml` via
   `agentic_workflows.project_config`, and scope universal deferred rules with
   `UNIVERSAL_SOURCE_GLOBS` / `UNIVERSAL_TEST_GLOBS` (pinned in
   `tests/unit/test_claude_rules_payload_budget.py`).
4. **Prose and tests pin each other.** Projection, budget, inventory, and
   generated-block tests (`test_claude_projection.py`, `test_claude_rules_payload_budget.py`,
   `test_multi_host_projections.py`, `test_git_state_scope_block.py`,
   `test_agents_rules_readme_inventory.py`) assert exact sync across hosts. Update
   the pinning test or run the relevant generator in the same change.
5. **Skill frontmatter `description:` ≤ 1024 chars** — strict cross-host skill loaders
   silently drop longer descriptions (`test_skill_frontmatter_portability.py`).
6. **Fail-closed vs fail-open is per-guard and documented.** Safety guards (git
   mutations, git internals, protected-path writes) refuse undecidable inputs; cost
   guards (large file dumps, repeat reads) prefer passing undecidable inputs over
   blocking valid work.

## Adding a workflow, skill, or specialist

1. Add canonical markdown under `.agents/workflows/` (slash command),
   `.agents/skills/<name>/SKILL.md` (skill), or `.agents/specialists/` (specialist).
   Keep skill `description:` concise (≤ 1024 chars) and declare `model:` frontmatter
   on every agent per `.agents/rules/model-assignment.md`.
2. If a skill dispatches private subagents, place them in `.agents/skills/<name>/agents/`
   — `install.sh`, `generate_codex_setup.py`, and `generate_omp_roster.py` project them
   automatically as `<skill>-<agent>`.
3. If you add a slash workflow, add a thin Codex wrapper in `.agents/skills/<name>/`
   (with `agents/openai.yaml`) so Codex exposes the same entry point.
4. Put helper CLIs in `.agents/scripts/` with the stdlib-only self-bootstrap header so
   they work when symlinked into any consumer repository.
5. Re-run `./install.sh` (self-hosted) and verify everything stays fresh:

```bash
make verify
python3 .agents/scripts/generate_codex_setup.py --check
python3 .agents/scripts/generate_omp_roster.py --check
python3 .agents/scripts/sync_claude_subagent_limit.py --check
```

## Design notes worth reading before changing the engine

- `.agents/skills/spec/design-notes.md` records the measured grounding and delegation
  tradeoffs behind `/spec`.
- `agentic_workflows/review_loop_iterations.py` documents the measured history behind
  mechanically capping `code-review-fix-loop` to one whole-diff round.
- `.agents/references/rule-background/` holds the incident history and rationale behind
  each rule so the rule files themselves stay compact.
