# startuper-workflows

Standalone, project-agnostic, multi-host agentic development workflows: a complete
**spec → build → one review round → verify → guarded PR & landing** system for
coding agents, installable into any repository of any language.

Supports **Claude Code & Claude Desktop**, **Codex**, **Google Antigravity / Gemini CLI**,
and **OMP**. Pull requests and owner-authorized landings run through the GitHub
`gh` CLI. The entire Python runtime (`agentic_workflows/`, hooks, and orchestration
scripts) uses the **Python 3.12+ standard library only** — no virtualenv and no
third-party dependency install required in consumer repositories.

---

## Why

Coding agents are reliable on one bounded task and fragile across a multi-file
feature. This kit provides the orchestration layer and mechanical guardrails:

- **Specs before code** — `/spec` produces a lean, repository-grounded specification
  with scenario-driven acceptance criteria (`Entry:` and `Check:` lines) and a size
  budget that keeps small changes small.
- **Managed worktrees with durability invariants** — `/implement` isolates parallel
  builders in `.agents.worktrees/<name>` leased through a per-run capacity allocator
  (`worktree_acquire.py`). Uncommitted work or unreachable HEAD commits block
  removal and re-sync.
- **Fresh subagents with code packets** — builders and reviewers receive focused
  context packets (`code_packet.py`) instead of bloating one long-lived session.
  A repeat-read hook blocks redundant unchanged file reads across Claude Code,
  Antigravity, and OMP.
- **One whole-diff review round, mechanically capped** — `code-review-fix-loop`
  runs once at the end over the combined diff across six specialized review lenses
  plus an optional duplication pass, fixes findings in file-disjoint batches, runs
  `code-simplifier` once, and records unresolved items in `docs/decision-notes/carried/`.
  A live hook enforces the cap.
- **Guarded pushes and explicit PR landing** — pushes require the single canonical
  form (`git push -u origin HEAD:<branch>`), verified-SHA authorization, and a secret
  scan. Merging happens only through an explicit owner-authorized landing (`/land-pr`
  or `/implement` on an approved spec via `spec_workflow.py land`).
- **One source of truth across hosts** — `.agents/` is canonical; `install.sh`
  projects it to `.claude/`, `.codex/`, and `.omp/`, while Antigravity reads
  `.agents/` directly.

---

## Install

**Prerequisites:** `git`, Python 3.12+, `rg` (ripgrep). For PR creation and landing:
the GitHub `gh` CLI authenticated once via `gh auth login`.

```bash
git clone git@github.com:t10ko/startuper-workflows.git ~/startuper-workflows
cd /path/to/your-project
~/startuper-workflows/install.sh
```

Options:

- `--hosts all|claude,codex,omp` — install projections for all hosts (default) or a
  comma-separated subset. Single-host `--hosts codex` or `--hosts omp` installs still
  run the full shared PreToolUse guard suite automatically.
- `--copy` — vendor `.agents/` as a real copy instead of a symlink (prefer symlink
  mode so `git pull` in `~/startuper-workflows` updates every consumer repo).
- `--force` — back up and replace an existing non-symlink `.agents/` directory.

What `install.sh` creates (idempotent — safe to re-run):

1. `.agents` symlink into the shared checkout (or copy with `--copy`).
2. `.agents.local.toml` with active defaults outside the symlinked `.agents/` tree.
3. **Claude Code / Desktop:** `.claude/commands`, `.claude/skills`, `.claude/rules/`
   (26 rules), `.claude/agents/` (24 agents), `.claude/output-styles/low-cognitive-load.md`,
   and merged hooks/permissions/env in `.claude/settings.json` (backing up any prior file).
4. **Codex:** `.codex/hooks.json`, generated `.codex/config.toml`, and 24 profiles under
   `.codex/agents/*.toml`.
5. **OMP:** `.omp/config.yml`, `.omp/hooks/pre/repo-guards.ts`, `.omp/profiles/*.yml`,
   generated `.omp/settings.json`, and 24 agent links under `.omp/agents/`.
6. **Concurrency sync:** aligns Claude Code, Codex, and OMP concurrency limits to
   `[worktrees] max_concurrent`.

Run `~/startuper-workflows/uninstall.sh` inside the consumer repo to cleanly remove all
projections, generated host files, and hook entries while keeping `.agents.local.toml`
and your own custom settings untouched.

### Consumer-local configuration (`.agents.local.toml`)

Lives at the consumer repository root (git-ignored) so machine- or repo-specific
settings never leak through a shared `.agents` symlink:

```toml
[worktrees]
max_concurrent = 3            # per-run worktree and concurrent subagent cap

[project]
verify_cmd = "make verify"    # full verification command (safe for parallel worktrees)
# quick_check_cmd = "pre-commit run --files"   # optional fast changed-files check
# test_cmd = "pytest -q"                       # optional targeted test runner prefix

# [spike]
# fixture = "path/to/fixture"  # only needed for /technical-spike
```

Every workflow script reads `[project]` commands from `.agents.local.toml` (overlaid
on `.agents/config.toml`) instead of hardcoding Python, Node, Go, or Rust commands.

---

## Core Workflows & Quickstart

### 1. Harden a spec (`/spec`)

```text
/spec fix the flaky checkout retry logic
```

Fans out read-only discovery, contract, risk, and adversarial-critic subagents to
produce `docs/specs/<date>-<slug>.md` with explicit `Entry:` and `Check:` acceptance
criteria.

### 2. Build it (`/implement`, `/implement --lean`, or `/lean`)

- **Parallel worktree build (approved specs):**
  ```text
  /implement docs/specs/<date>-<slug>.md
  ```
  Admits up to 3 approved specs, cuts a dependency-ordered task plan, dispatches fresh
  `sdd-implementer` subagents across leased worktrees (up to `max_concurrent`), verifies
  and publishes complete groups onto the integration branch, runs one whole-diff
  `code-review-fix-loop`, verifies, secret-scans, opens a PR, and (unless `--no-land`)
  lands the verified PR.
- **Single-session spec build:**
  ```text
  /implement --lean docs/specs/<date>-<slug>.md
  ```
  Runs the same TDD, verification, review, and PR ceremony inside one session without
  spawning parallel builders.
- **Bounded standalone task (no spec needed):**
  ```text
  /lean add --json output flag to status command
  ```
  Runs a bounded task end-to-end in one session with TDD, one review round, verification,
  and PR creation.

### 3. Land a verified PR (`/land-pr`)

```text
/land-pr 42
```

Runs `python3 .agents/scripts/spec_workflow.py land` to squash-merge an exact verified
commit SHA, fast-forward `main`, retire the merged remote branch safely, clean up
worktrees and `agent/` stashes, check carried findings and decision notes, and close
out any one-off data migrations shipped by the PR.

### 4. Queue multiple runs (`/orchestrate`)

Queues multiple `/spec` / `/implement` / `/lean` workflows in Claude Desktop with
dependency ordering and quota-aware scheduling via `.agents/scripts/orchestrate.py`.

### 5. Standalone commands & skills

| Command / Skill | Purpose |
| --- | --- |
| `/code-review-fix-loop` | One whole-diff multi-lens review round + file-disjoint fix batches + `code-simplifier` |
| `/technical-spike` | Throwaway, real-data feasibility or A/B comparison scripts under `verify/` |
| `/architect` | Proposal or conformance architecture pass (also projected as a dispatchable agent) |
| `/deliberation` | Structured design deliberation producing a decision note under `docs/decision-notes/` |
| `/root-cause-analysis` | Evidence-first root-cause investigation before proposing fixes |
| `/extract-issues` | Mine logs or transcripts for actionable defects |
| `/commit-message` | Canonical commit message authoring |
| `/retro` | Consent-gated end-of-session reflection into rules, decision notes, or `MEMORIES.md` |
| `/context-audit` | Read-only audit of rules, skills, workflows, hooks, and multi-host projections |
| `critical-thinking` | Adversarial review posture for high-risk proposals or systemic bugs |
| `memory` | Explicit-consent management of `MEMORIES.md` (never auto-records) |
| `progress-report` | Canonical horizontal timeline progress bar (`round(P/100 × 20)` fill math) |
| `/explain`, `/just-answer`, `/chat` | Direct explanation, single-answer lookup, and casual conversation modes |

---

## Multi-Host Compatibility

| Capability | Claude Code / Desktop | Codex | Antigravity / Gemini CLI | OMP |
| --- | --- | --- | --- | --- |
| Canonical rules & workflows | `.claude/` symlinks to `.agents/` | `.agents/skills/` + thin wrappers | Reads `.agents/` directly | Reads `.agents/` + `.omp/` |
| Typed subagent roster (24 agents) | `.claude/agents/*.md` | `.codex/agents/*.toml` | Dispatched via `.agents/specialists/` | `.omp/agents/*.md` + `.omp/settings.json` |
| PreToolUse safety & cost guards | Native `.claude/settings.json` | `.codex/hooks.json` → `host_hook.py` | `.agents/hooks.json` → `host_hook.py` | `.omp/hooks/pre/repo-guards.ts` → `host_hook.py` |
| Repeat-read guard | Native hook | — (no read hook) | Via `host_hook.py` transcript scan | Via `host_hook.py` session scan |
| Response contract & lean progress | `UserPromptSubmit` + `PostToolUse` | `SessionStart` / `UserPromptSubmit` | `AGENTS.md` + rules | `.omp/config.yml` + rules |
| Concurrency cap sync | `CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS` | `max_concurrent_threads_per_session` | Reads `.agents/config.toml` | `task.maxConcurrent` in `.omp/config.yml` |

Every non-Claude host translates its native tool events through
`agentic_workflows/host_hook_bridge/` (`python3 .agents/scripts/host_hook.py`) into the
exact same PreToolUse guards that Claude Code runs — one guard implementation, four hosts.

---

## Architecture

```text
         /spec <idea>                         ── repository-grounded specification
               │
     approved spec (docs/specs/)
               │
     /implement  (or /implement --lean / /lean)
               │
    ┌──────────┼──────────┐
    │ wt 1     │ wt 2     │ ...               ≤ N managed worktrees (.agents.worktrees/)
    │ builder  │ builder  │                   fresh sdd-implementer + code packet per task
    └────┬─────┴────┬─────┘
         └────┬─────┘
     candidate verification & rolling merge   (integration worktree)
              │
     code-review-fix-loop (1 round)           6 specialist lenses + optional jscpd scan
     + file-disjoint fix batches              + code-simplifier (once)
     + carried findings ledger                (docs/decision-notes/carried/)
              │
     [project].verify_cmd + secret scan
              │
     git push -u origin HEAD:<branch>  ──►  GitHub PR (gh)
              │
     /land-pr (owner-authorized squash merge, main sync, branch & stash cleanup)
```

---

## What's Inside

| Layer | Path | Contents |
| --- | --- | --- |
| Workflows | `.agents/workflows/` | 9 slash workflows (`architect`, `chat`, `commit-message`, `deliberation`, `explain`, `extract-issues`, `just-answer`, `orchestrate`, `root-cause-analysis`) |
| Skills | `.agents/skills/` | 11 core skills (`spec`, `implement`, `lean`, `land-pr`, `code-review-fix-loop`, `technical-spike`, `critical-thinking`, `progress-report`, `memory`, `retro`, `context-audit`) + 8 Codex workflow wrappers |
| Specialists | `.agents/specialists/` | 17 specialists (`code-reviewer`, `code-simplifier`, `diff-scout`, `dimension-reviewer`, `document-writer`, `explore`, `final-check`, `incident-debugger`, `plan-scout`, `pr-test-analyzer`, `prose-accuracy-reviewer`, `sdd-implementer`, `security-reviewer`, `silent-failure-hunter`, `tdd-guide`, `typing-contract-reviewer`, `web-researcher`) |
| Skill agents | `.agents/skills/*/agents/` | 6 skill-private subagents (`spec-*` ×4, `technical-spike-*` ×2) |
| Rules & references | `.agents/rules/`, `.agents/references/` | 36 rules (26 Claude-projected with language-agnostic `paths:` / Antigravity `globs:`) + background & grounding docs |
| Guard hooks | `.agents/hooks/` | 10 stdlib-only hooks (git mutations, git internals edits, protected-path Bash writes, repeat reads, large file dumps, bare `grep`, agent memory writes, review-loop cap, lean progress delivery, read-only handback contract) |
| Scripts | `.agents/scripts/` | 21 stdlib-only CLIs (`implement_run.py`, `worktree_acquire.py`, `code_packet.py`, `spec_workflow.py`, `carried_findings.py`, `orchestrate.py`, `usage_guard.py`, `host_hook.py`, host roster generators, scanners) |
| Python runtime | `agentic_workflows/` | Stdlib-only Python 3.12+ package backing every hook and script |
| Host projections | `.claude/`, `.codex/`, `.omp/` | Committed projections and bridges (self-hosted and installed into consumers) |
| Tests | `tests/` | Unit & contract test suite pinning guards, runtime modules, skill portability, and multi-host projections |

---

## Safety Posture

- **Guarded git mutations:** `.agents/hooks/block_git_mutations.py` enforces the single
  canonical push form (`git push -u origin HEAD:<branch>`), blocks raw `git worktree add`,
  forbids `--no-verify` outside explicit linked-worktree checkpoints (`wip:`, `test(red):`,
  `worktree-acquire:`), and blocks pushing unverified checkpoint commits or unverified SHAs.
- **Explicit owner-authorized landing:** Only `spec_workflow.py land` (invoked via
  `/land-pr` or an approved `/implement` run) may request a squash merge, pinned to an
  exact verified commit SHA and subject to GitHub branch protections. Remote branch
  cleanup verifies repo identity, branch protection, and open PRs before deleting.
- **Protected state classes:** Both file-edit (`block_git_internals_edit.py`) and Bash
  (`block_protected_path_write.py`) hooks refuse direct edits to `.git/**`, global git
  config, and plan-run authorization records.
- **Fail-closed for safety, fail-open for cost:** Safety guards refuse undecidable inputs;
  cost guards (`block_large_file_dump.py`, `block_repeat_read.py`) prefer passing an
  undecidable call over blocking valid work.
- **Consent-gated memory & secret hygiene:** `block_memory_write.py` blocks silent
  auto-memory writes outside repo-tracked files, and `secret_scan` scans PR text and
  diffs before anything reaches GitHub.

---

## Development & Verification

```bash
make verify                                                 # ruff + pytest + stdlib-only check
python3 .agents/scripts/generate_codex_setup.py --check     # verify Codex profiles are fresh
python3 .agents/scripts/generate_omp_roster.py --check      # verify OMP roster is fresh
python3 .agents/scripts/sync_claude_subagent_limit.py --check
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for the layout contract, how projections and
tests pin one another, and how to add new rules, specialists, or workflows.

## License

[MIT](LICENSE)
