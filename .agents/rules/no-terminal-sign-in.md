---
trigger: glob
globs: "**/.agents/skills/**,**/.agents/workflows/**,**/.agents/hooks/**,**/.agents/scripts/orchestrate.py,**/agentic_workflows/usage_guard.py"
paths:
  - "**/.agents/skills/**"
  - "**/.agents/workflows/**"
  - "**/.agents/hooks/**"
  - "**/.agents/scripts/orchestrate.py"
  - "**/agentic_workflows/usage_guard.py"
---

# No Workflow Needs a Terminal CLI Sign-In

## The rule

No workflow, skill, command, hook, or script of this harness may require a
terminal CLI tool (such as the `claude` command) to be installed, signed in, or
authenticated on the same account as a desktop host. Usage limits and account
identity come only from the host's own native tools: on Claude Desktop,
`get_usage` for limits and the session tools for account identity. A background
job that runs without a model turn only keeps time and reopens the host
conversation, which then reads usage itself.

## How to apply

- **Before adding a usage, account, or wake step,** name the host tool that
  supplies its facts. When only a terminal CLI tool could supply them, do not
  add the step; reopen the conversation and read them with the host tool.
- **A test stand-in for such a step** imitates the host tool's own answer,
  never a terminal CLI reading.
- **A step found that requires a terminal sign-in** is removed in the change
  that finds it.
