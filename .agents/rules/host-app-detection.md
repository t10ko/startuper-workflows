---
trigger: model_decision
description: "How to tell which app (ZCode or Claude Code) hosts the session."
---

# Detecting Which App Hosts the Session

`CreateWorkflow` present in the session's own tool list ⇒ the host is
ZCode; otherwise ⇒ treat the host as Claude Code. Valid in the top-level
session only: workflow agents and dispatched subagents do not carry the
full harness tool surface, so inside any child runtime the check is
meaningless inverted evidence — a dispatched subagent or workflow agent
receives its app identity from its dispatch brief, never from this check.

## Citation contract

Any site that branches on which app is hosting — a dispatch brief, a
rule, a script's prose — cites this file by path and never restates the
check or its validity boundary.
