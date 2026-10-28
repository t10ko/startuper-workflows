---
trigger: glob
globs: "agentic_workflows/github_client.py,agentic_workflows/secret_scan.py,tests/unit/test_github_client.py,.agents/skills/implement/**"
paths:
  - "agentic_workflows/github_client.py"
  - "agentic_workflows/secret_scan.py"
  - "tests/unit/test_github_client.py"
  - ".agents/skills/implement/**"
---

# GitHub Pull-Request CLI Reference (PR Workflow)

This is the single centralized reference for how this project's automated
branch/PR workflow talks to GitHub. Nothing else in this repo should restate
this contract — link back here instead of copying these details into another
prompt, script, or doc.

## Tool

The `gh` CLI (`gh pr …`), driven by `agentic_workflows/github_client.py` —
the one seam. Never shell out to `gh` (or any other forge client) from a
workflow, prompt, or script: the client is the only place `gh` invocation,
argument shaping, and output parsing live. It exposes exactly four
operations:

| Purpose | Function |
| --- | --- |
| Find the open PR for a branch (idempotency check before creating) | `find_open_pull_request(branch)` |
| Create a PR | `create_pull_request(title, body, base, head)` |
| Get a specific PR's state | `get_pull_request_state(pr_id)` |
| Update a PR's description | `update_pull_request_description(pr_id, body)` |

They wrap, in order: `gh pr list --head <branch> --state open --json
number,state,url,title`, `gh pr create --title <title> --body <body> --base
<main> --head <branch>`, `gh pr view <number> --json state`, and `gh pr edit
<number> --body <body>`. The client passes `-R owner/repo` when the caller
supplies one; otherwise `gh` resolves the repository from the checkout's
`origin` remote — so if the remote ever changes, calls follow it and nothing
here needs re-deriving.

The list call already filters to open PRs, but the idempotency check must
still filter the returned entries for `state` exactly `"OPEN"` before treating
"a PR already exists" as true — the same fail-closed shape as every state
read below.

## Auth

No token, no `.env` entry. The human runs `gh auth login` once, ahead of
time; the client spawns `gh` and inherits that authentication — it reads no
token from the environment or from config, stores none, and logs none. Never
commit or print a GitHub token, and never add one to this repo's environment
files — `gh` owns it, exactly as the environment owns any provider keys (see
`AGENTS.md`'s secrets list).

## The `state` field

A pull request's `state` field is **exactly one of these values**:

- `OPEN`
- `CLOSED`
- `MERGED`

Only `OPEN` means "still open, safe to push more commits to." The landing
workflow requires `OPEN` before any continuation push. Any other value —
including a value GitHub introduces in the future that isn't in this list
yet — must be treated as **fail-closed**, i.e. **not open**, and halt the
run. Never write logic that treats "not `MERGED`" or "not `CLOSED`" as
equivalent to "open"; always check for the literal string `"OPEN"` and treat
everything else, known or unknown, as not-open.

## What this workflow must never do

The client only proposes pull requests and reads their state. It must never
gain a subcommand — or any string naming one — that merges, closes, or
reviews a pull request; that action stays a human's call, made in GitHub's
own UI. Adding such an operation is a violation of this contract, not an
extension of it.
*Standalone degradation: upstream enforces this with a pre-commit scanner
(`check_no_github_pr_merge_call.py`); here the code review loop checks the
client's surface directly.*

Correspondingly, the single canonical push form is
`git push -u origin HEAD:<branch>`, and it is the **only** push an agent may
issue — the git-write guard denies every other shape and authorizes this one
only for a branch owned by a still-running run whose pushed commit matches
the round's verified SHAs (see `.agents/rules/block-git-mutations.md`'s push
section).

## Secret hygiene

Before this workflow sends a PR title/description to GitHub (on create *or*
on update), the client scans it for credential-shaped values via
`agentic_workflows.secret_scan.scan_text_for_secrets` and refuses the call,
naming the match's location but never the matched value. Keep every
PR-facing text field behind that scan.
