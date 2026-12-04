---
trigger: glob
globs: ".agents/skills/implement/**,.agents/skills/land-pr/**,.agents/skills/lean/**,.agents/workflows/**,agentic_workflows/github_client.py,agentic_workflows/secret_scan.py"
paths:
  - ".agents/skills/implement/**"
  - ".agents/skills/land-pr/**"
  - ".agents/skills/lean/**"
  - ".agents/workflows/**"
  - "agentic_workflows/github_client.py"
  - "agentic_workflows/secret_scan.py"
---

# GitHub Pull-Request CLI Reference (PR Workflow)

This is the single centralized reference for how this project's automated
branch/PR workflow talks to GitHub. Nothing else in this repo should restate
this contract — link back here instead of copying these details into another
prompt, script, or doc.

## Tool

The `gh` CLI (`gh pr …` and `gh api …`), driven by
`agentic_workflows/github_client.py` — the one seam. Never shell out to `gh`
(or any other forge client) directly from a workflow prompt or ad-hoc script:
the client is the only place `gh` invocation, argument shaping, and output
parsing live.

The client derives `owner/repo` from the checkout's `origin` remote URL path
(supporting both standard GitHub URLs and custom SSH host aliases such as
`git@github.com-<alias>:<owner>/<repo>.git` that `gh` cannot resolve on its
own) and passes `-R owner/repo` to `gh pr`. Its `gh api` queries identify the
repository in the endpoint or query variables. Remote branch cleanup pins the
API host to `github.com` and the write to the verified repository ID.

## Auth

No token, no `.env` entry. `gh` authenticates from its own credential store
(`gh auth status` shows the account); the client inherits it. Never commit,
print or add a GitHub token to this repo's environment files.

## Pull request commands

| Purpose | Command |
| --- | --- |
| List/query PRs for a branch (idempotency check before creating) | `gh pr list --head <branch> --state open --json url,state` |
| Create a PR | `gh pr create --base main --head <branch> --title <title> --body <description>` |
| Update a PR's description | `gh pr edit <number> --body <description>` |
| Get a specific PR's state | `gh pr view <number> --json state` |

The list command already filters to open PRs, but the idempotency check must
still filter the returned entries for `state` exactly `"OPEN"` before treating
"a PR already exists" as true — the same fail-closed shape as every state
read below.

## The `state` field

A pull request's `state` is `OPEN`, `CLOSED` or `MERGED`. Only the literal
string `"OPEN"` means open (safe to push more commits to); any other value,
known or a future one, is **fail-closed**: not open. Never treat "not `MERGED`"
or "not `CLOSED`" as open.

## What this workflow must never do

The owner authorizes an exact merge through `/land-pr`, through `/implement` on
a sealed spec, or through an approved orchestration dependency. Only the
landing client (`agentic_workflows/github_client.py` via
`.agents/scripts/spec_workflow.py land`) may request a squash merge,
conditioned on the verified head and subject to repository protections. All
other callers propose or inspect. The client never closes or reviews a PR.

That landing also authorizes retiring the merged PR's own `agent/`, `plan/` or
`sdd/` branch after `main` syncs. The landing client verifies the origin
repository, branch protection, default branch and open PR use. It can delete
only that full branch in that GitHub repository at the merged PR's original
head. A completed or uncertain deletion is reconciled on retry so a restored
branch survives. The shell hook blocks `git push` deletion forms. Report remote
cleanup separately from the merge.

## Secret hygiene

Before this workflow sends a PR title/description to GitHub (on create *or*
on update), it must be scanned for credential-shaped values via
`agentic_workflows.secret_scan.scan_text_for_secrets`. See that module's own
docstrings for the scanning mechanism; the client-side enforcement point is
documented in `agentic_workflows/github_client.py` (`GithubSecretScanError`).
