# Working in Codex

Use `.agents/rules/host-app-detection.md` to select the host route. The root
`AGENTS.md`, its cited rules, and the canonical workflow and role files apply
in every checkout.

## Set up a checkout

1. Install the project's pinned runtime and tool dependencies (Python, Node, or
   whatever the repository declares). Repo-managed build worktrees created by
   `python3 .agents/scripts/worktree_acquire.py` inherit the repository setup
   and may need their own environment sync when a lockfile changes.
2. Open the checkout as a trusted Codex project. Review its hook definitions
   in Codex's hook controls, or use `/hooks` in the CLI, then start a fresh chat.
   Repeat the review when Codex marks a definition as changed.
3. Use the skill picker or an explicit skill mention such as `$spec`. The
   shared skills live in `.agents/skills/`, including entry points for the
   standalone workflows in `.agents/workflows/`.

For a broad inventory or symbol lookup, configure any project MCP servers
needed in your local Codex MCP settings, or use targeted `rg` searches when an
MCP server is unavailable. Leave actual credential files to the local
environment rather than reading or printing secrets.

## Translate workflow steps

| Workflow step | Codex action |
| --- | --- |
| Invoke a skill | Select it in the picker or use `$name` and follow its trigger and approval conditions. |
| Dispatch a specialist | Choose ownership under `AGENTS.md`'s Agent Orchestration section first; for delegated work, spawn the exact named profile in `.codex/agents/` with host identity, checkout, allowed paths and required handback, letting the profile choose its model. Pass `fork_turns="none"` on every spawn: the brief and its packet carry what the agent needs, while the default `all` copies the lead's whole conversation into the agent and makes every one of its steps re-read it. |
| Start a wave and collect results | Follow the canonical active-turn collection procedure below. |
| Ask the owner | The coordinator uses the native question tool when available or asks in chat and waits for an explicit answer. Consent is separate from permission to execute a tool. |
| Read, search, or edit | Use bounded shell reads, `rg`, and the native patch tool. The brief's read-only or report-only scope still applies because Codex agents inherit the lead's sandbox permissions. |

The Codex project hook routes Bash, native patch edits, and named spawns to the
existing policy runner. Use sandbox and account controls for secret access and
for paths the host handles outside those tool events. Treat the hook as a
tool guard whose coverage needs checking on each host upgrade.

## Active-turn collection

This is the sole Codex collection procedure; shared skills point here
instead of defining another version, and other hosts retain their own route.
Do not send a final response after spawning a builder or fixer.
For `/implement`, keep the lead turn active until the full `/land-pr` workflow
completes or `--no-land` leaves the verified PR open. The same endpoints apply
to `/implement --lean` and standalone `/lean`. An explicit owner pause or a
hard stop requiring owner action can interrupt either route.
For a standalone review, collect every agent and finish at that review's
completed-report boundary; creating a pull request is not part of that task.
Choose direct work or delegation under `AGENTS.md`'s Agent Orchestration
section, dispatch ready independent work within the shared cap, and do
independent lead work.
When only agent work remains, use `collaboration.wait_agent` with a timeout
of at most 60 seconds, inspect every wake, and repeat while agents are running.
A timeout is a continuation point, never a stop or evidence of completion, and
a wake with no handback or message is handled under **Act only on changed
facts** in `.agents/skills/implement/references/build-loop.md`.
Use `progress-report` for the milestone cadence and update content owned by
`.agents/rules/response-contract.md`; if a higher-priority host instruction
requires periodic commentary, use that contract's one-sentence exception.
For each handback, apply the Lifecycle contract in
`.agents/skills/implement/SKILL.md`: PREPARED retains exact source/outcome pins
without completion credit; pin dependents, park through the manager when
capacity is needed, or publish a complete passing group before safe cleanup.
Preserve pins and edits through pause/resume and reconcile publication intent
against the actual Git reference before accounting or releasing source.
Start ready delegated work in every free slot; all source and publication
prerequisites must be satisfied, and unchanged refusals need changed relevant
inputs or authority before retry.
After the last build merges, continue through main sync, the one review
round, repairs, closing verification, secret scan, push, PR creation and the
saved landing choice.
Do not rely on an agent's completion notification to start another lead turn.

## Build readiness

The repo's worktree manager owns `$implement` branches and leases. Use a
checkout where the host can grant the manager the narrowly scoped writes it
needs for Git metadata and `.agents.worktrees/`. Desktop-managed worktrees
have their own checkout and cleanup lifecycle.

Admit and run approved Codex builds using the worktree manager and the
normal build workflow. Codex is exempt from the usage guard under
`.agents/skills/implement/references/usage-guard.md`'s host scope.

## Maintain the setup

Run `python3 .agents/scripts/generate_codex_setup.py` after changing a
canonical specialist profile or the shared cap. Run
`python3 .agents/scripts/generate_codex_setup.py --check` to verify the
committed configuration and agent roster.
