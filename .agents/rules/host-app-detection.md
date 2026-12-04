---
trigger: model_decision
description: "How to tell which app hosts the session."
---

# Detecting Which App Hosts the Session

Use the host identity supplied by the runtime when available. Otherwise use the
top-level tool list: `invoke_subagent` identifies Antigravity, and Codex's
`exec_command` and `spawn_agent` together identify Codex. Use the Claude Code
route when the host identifies itself as Claude Code or exposes its `Bash` and
`Agent` tools. On OMP, `.omp/config.yml` and `.omp/hooks/pre/repo-guards.ts`
govern the session. If none match, apply the shared workflow and verify each
required host capability before relying on it.

Tool detection is valid in the top-level session only: workflow agents and
dispatched subagents do not carry the full harness tool surface, so inside any
child runtime the check is meaningless inverted evidence — a dispatched subagent
or workflow agent receives its app identity from its dispatch brief, never from
this check.

On Codex, read `.agents/references/codex.md` before running a project workflow.

## Citation contract

Any site that branches on which app is hosting — a dispatch brief, a rule, or a
script's prose — cites this file by path and never restates the check or its
validity boundary.
