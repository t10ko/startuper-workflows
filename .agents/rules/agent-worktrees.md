---
trigger: glob
globs: "**/.agents/skills/implement/**,**/.agents/skills/code-review-fix-loop/**,**/.agents/scripts/worktree_acquire.py,**/agentic_workflows/worktree_capacity.py,**/agentic_workflows/worktree_sweep.py,**/agentic_workflows/git_write_guard.py,**/agentic_workflows/git_state_scope.py,**/.agents/hooks/block_git_mutations.py,**/.agents/config.toml"
paths:
  - "**/.agents/skills/implement/**"
  - "**/.agents/skills/code-review-fix-loop/**"
  - "**/.agents/scripts/worktree_acquire.py"
  - "**/agentic_workflows/worktree_capacity.py"
  - "**/agentic_workflows/worktree_sweep.py"
  - "**/agentic_workflows/git_write_guard.py"
  - "**/agentic_workflows/git_state_scope.py"
  - "**/.agents/hooks/block_git_mutations.py"
  - "**/.agents/config.toml"
---

# Agent-Owned Worktrees

Why this file exists and how it loads: `.agents/references/rule-background/agent-worktrees.md`.

## The agent-owned root

A path is an **agent-owned worktree** iff, resolved to an absolute
normalized path, its parent is exactly `<main checkout>/.agents.worktrees`.
Direct children only — `.agents.worktrees/x/y` does not qualify. Neither does
`.claude/worktrees/`: that directory belongs to the Claude Code harness's own
worktree tool, is never created through a Bash `git` command this guard can
see, and is not adopted as a second root — granting it the same powers would
hand force-removal over directories this repo does not manage.

## Nothing serializes two actors in one worktree

The ownership above is a permission to work in isolation, not
exclusivity. This limit is stated here — in the worktree rule file an
actor reads before touching any tree — because this is where the
acting party has to meet it. Nothing in the guard, the hooks, or this
repository's tooling serializes a reviewer, or any second actor,
against an implementer holding uncommitted work in the same worktree.
While both write that tree they destroy each other's state silently:
no lock, no warning, no denial from either direction.

The loss mode has no undo. Destroyed uncommitted work leaves no
git-native record: the reflog tracks commit pointers — where HEAD and
branch refs have moved — and never held the uncommitted content, so
once the work is overwritten or discarded there is nothing to walk
back to. Do not treat the reflog as a safety net here; it can offer
nothing for content that was never committed. Unstaged work — content
never added to the index — truly leaves nothing. Once-staged work is
the one nuance: discarding it may leave an unlisted, unattributed
object that only the forensic `git fsck --unreachable` finds, and only
until gc prunes it — never a listed, attributed, recoverable record.
The only identity that
survives a collision is one captured before it — a stash hash recorded
at save time, as `block-git-mutations.md`'s stash section prescribes — and
only for work that was stashed.

For builds, the single-writer limit is stated and deliberately not enforced. No serialization mechanism is required or attempted by this change for build checkouts. Prevention is by convention, with one writer per worktree. Spec sessions share one managed worktree and cumulative PR per outer session, including nested and sequential authors. The coordinator assigns disjoint tracked and ignored paths before dispatch and alone operates Git. Worktree acquisition and the shared Git metadata are the only setup writes outside that checkout. Every document, packet, report and scratch file stays inside it.

## Three git topics `block-git-mutations.md` owns

That file holds the full mechanics; this file keeps only what an agent in a
worktree does about each.

- **The `cwd` snapshot:** the guard judges the shell's directory as it is
  before a command runs, moved only by a plain `cd <dir> &&` ahead of the
  command in that same call. Prefix `cd .agents.worktrees/<name> && <command>`
  (OMP: pass `cwd`); see `block-git-mutations.md`'s `cwd` section.
- **The shared stash stack:** save with `python3 .agents/scripts/agent_stash.py save`, name an
  entry by its hash and never its position, and drop only your own entry; see
  `block-git-mutations.md`'s stash section.
- **The commit gate's set-aside:** stage everything a commit must carry before
  committing, because a commit killed by a tool timeout while the gate holds
  the unstaged edits aside discards them.
  See the set-aside section of `block-git-mutations.md`.

## A clean tree does not prove clean bytecode — clear `__pycache__`

Reverting a Python module to its earlier content can leave a stale `.pyc` in
`__pycache__` that outlives the revert, and then `git status`, `git diff`,
and a source read all agree the tree is clean while the interpreter still
executes the reverted-away code. Python's importlib validates a cached `.pyc`
against the source's mtime in whole seconds and its byte size, so a revert
that restores a same-length source within the same whole-second mtime the
mutated file was last imported under passes the check, and every later run
imports the mutated bytecode. The signal, when it surfaces, is a wall of
failures in files the change never touched, which reads as a broken branch
rather than as stale bytecode. Deleting a source outright is not the hazard
here: Python refuses an orphaned `__pycache__` entry whose source is gone
(`ModuleNotFoundError`).

No cheap detection exists — the stale entry's cached mtime and size match
the reverted source (that is why it loads), so it is indistinguishable from
a valid one without recompiling every module, which defeats the cache. The
check an agent CAN run is the clear, and the time to run it is after any
revert of a source file — `git restore`/`git checkout`, a mutation-restore,
`git stash apply` — and before trusting a green run that depends on the
reverted file:

```bash
find . -name '__pycache__' -type d -prune -exec rm -rf {} +
```

## `git worktree add` is denied in every shape; creation is script-only; the per-run cap is config-owned

The guard denies every raw `git worktree add`, whatever its `<path>` operand
and whether or not it names an agent-owned location: an unledgerized
worktree is state no other run can attribute, and one created outside
`.agents.worktrees/` also loses every permission this file grants. Never
create, re-sync, or remove an agent worktree with a hand-issued `git
worktree add`, `git worktree remove`, or branch-reset command. The one legal
route for agents is
`.agents/scripts/worktree_acquire.py` (`acquire`/`status`/`release`, run via
`python3 .agents/scripts/worktree_acquire.py ...`; `acquire` and `release`
require `--run <branch>` naming the calling run), which leases each
worktree to exactly one run, refuses to remove or re-sync a worktree whose
uncommitted work is not committed to its holder's branch, and releases a
slot only to the run that owns the lease — never discarding work. No
lease renews or times out on its own; a holder is reclaimed only by the stale
sweep below, or freed by the owning run's explicit, durability-gated release
(a resumed run reclaims its own stale holders via status → release →
acquire). A hand-issued command bypasses the lease ledger and the durability
refusal, and is prohibited for that reason, not merely discouraged.

The cap those commands enforce is **N: the maximum number of agent
worktrees leased to one run under `.agents.worktrees/` at any moment**
(other runs' worktrees — live, dead, or lease-less — never count against
your run and are never touched by it, except by expiry below; the run's
single integration worktree is exempt).
N is owned where `.agents/AGENTS.md`'s Agent Orchestration section says
(`.agents/config.toml`, `[worktrees] max_concurrent`), read by the
acquire script through `agentic_workflows.worktree_capacity` — this file
deliberately restates no number, because a second store is how caps rot. The
hook counts no worktree: it denies every raw `git worktree add`. Claude Code
also enforces N as each session's limit on running subagents through
`CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS` in `.claude/settings.json`, a
projection `tests/unit/test_claude_projection.py` holds equal to N. A
dispatch refused with `Concurrent subagent limit reached` is sent again after
the next completion notice, never dropped. Agents never change N.

Removal itself is **automatic, never a human gate**: a worktree is
released by the script the moment its holder's work has merged (or, for a
run's integration worktree, once the run's pull request is open). The
durability invariant above gates it: commit-or-merge is verified before removal
*and* before a reuse that re-syncs the tree to another tip, and the remove
path refuses otherwise.

## Stale worktrees expire — the only exception to never touching another run's worktree

Every `acquire` and `status` call, from any run, first sweeps the agent
worktrees under the capacity lock, before counting slots. A worktree is
**stale** when its last activity is older than the staleness limit
(`STALE_AFTER` in `agentic_workflows/worktree_sweep.py`): the newest of its
lease's acquire time, its `logs/HEAD` change time, the change time of each
modified or untracked non-ignored file, and its tip's commit date
(gitignored files never count; the sweep takes no git optional locks, so it
never resets that clock). A **clean** stale worktree (no modified or
untracked non-ignored file, HEAD held by a branch) — any run's, lease-less,
or an integration worktree — is removed (plain removal, never forced) and
its lease dropped; its branch is kept, and the removal is logged and printed
(`acquire` on stderr, `status` on stdout) with the tree's path, age, and
branch. Removal also deletes the tree's gitignored files (for example
`verify/` and `logs/`). A stale one that is not clean, is locked, stopped
mid-rebase, merge, cherry-pick or bisect, or whose removal or git read git
refuses keeps its lease, is logged, and `status` lists it with its age, path,
and the `release` command that disposes of it without loss; `release` accepts
a lease-less worktree under the same durability gates, refusing one that holds
uncommitted work.

## What's unrestricted inside — scoped to the session's own `cwd`

<!-- BEGIN GENERATED: git-state-scope -->
<!-- Rendered from agentic_workflows/git_state_scope.py by .agents/scripts/render_git_state_scope_block.py; regenerate with `python3 .agents/scripts/render_git_state_scope_block.py --apply` — never hand-edit this block. tests/unit/test_git_state_scope_block.py fails on any drift from the declaration. -->

What each `git` subcommand touches, declared once in code. The classification
covers subcommands only — never flags or operand shapes — and a subcommand with
no entry below is decided by the guard's other lists.

- worktree-local — state that exists once per working tree; relaxed inside an
  agent-owned worktree, and nothing else is: checkout, clean, reset, restore,
  switch, update-index
- repository-wide — one instance shared by every worktree of this repository,
  so one worktree's command can destroy another worktree's: stash, tag
- unverified — scope not established in either direction; relaxed nowhere, so
  every tier decides each member by the guard's other lists alone: bisect,
  submodule
- host-wide — shared by every repository on this machine, so no repository-
  scoped rule can contain it: pre-commit patch cache (~/.cache/pre-
  commit/patch<ts>-<pid>)

The guard's agent-owned-worktree relaxation is derived from this declaration,
never re-stated: it is exactly the worktree-local members above.
<!-- END GENERATED: git-state-scope -->

Once a session's working directory resolves inside an agent-owned worktree,
exactly the subcommands the block above classifies as worktree-local — and
nothing else — are permitted regardless of flags; every subcommand it
classifies repository-wide or unverified gets no relaxation from this tier,
and what then happens to each is decided by the guard's other lists, not by
the classification alone — `git bisect` is blocked in every tier because its
scope was never verified, while `git submodule` is denied only on its force
forms, each documented in `.agents/rules/block-git-mutations.md`. The block
is rendered from
`agentic_workflows/git_state_scope.py`, and
`tests/unit/test_git_state_scope_block.py` fails on any drift, so this file
never restates the classification in prose.

Everything already allowed anywhere (`add` for an agent-owned target,
`commit`, `merge`, `rebase`, non-force `worktree remove`, and so on) is
unaffected by any of this.

## Force-removal and force-delete — gated by target, not by where you stand

`git worktree remove --force`/`-f` and `git branch -D`/`--delete --force`
are **not** scoped to the session's `cwd` like the list above. Each is
authorized by its own *target* — the `<path>` operand for removal, every
branch-name operand for deletion:

- `git branch -D <name>` is authorized as long as every named branch starts
  `sdd/`, `plan/` or `agent/`, the prefixes agents give every branch they
  create (`plan/` or `sdd/` for the build workflow, `agent/<slug>` for any
  other session). A squash-merged branch never counts as merged, so `-d`
  refuses it, and force-deleting any other branch destroys someone else's
  work. A branch name is never a filesystem path, so this runs from anywhere,
  unaffected by `cwd`.
- `git worktree remove --force <path>` is authorized as long as `<path>`
  *resolves* to an agent-owned worktree. A bare relative operand resolves
  against the session's own `cwd`, so the identical string is authorized from
  one `cwd` and blocked from another: write **an absolute path**, or **`-C
  <dir>` plus a path relative to `<dir>`** (`--git-dir`/`--work-tree` do not
  move the base). Both forms work from anywhere **inside this repository**,
  never from a shell outside it. Mechanics:
  `.agents/rules/block-git-mutations.md`'s "Blocked patterns" section.

## Still blocked everywhere, including inside an agent-owned worktree

`send-pack`, `config`, `remote` writes, `gc --aggressive`/`gc --prune=...`,
and `reflog expire`/`reflog delete` stay blocked no matter where the
session's working directory is. A worktree shares `.git/config`, the object
store, and the reflog with the main checkout — none of that is scoped to
one working tree, so "no limits inside the worktree" cannot cover it.
Widening this list to match the relaxed one above would let an agent
working in an isolated sandbox still corrupt shared repo state.

The sharing runs deeper than the command surface, and its sharpest
instance is invisible from the directory itself: `.git/config` sets
`core.hooksPath` to an absolute path into the main checkout's `.git/hooks`,
so **every worktree resolves its hooks from that one shared directory**,
and one write there disables the commit gate for all of them at once — not
only the worktree the write was issued from. The defense is a path-class
refusal on both tool surfaces: the file-edit route
refuses every path at or below a `.git` entry (a worktree's own pointer
file included) plus the plan-run authorization records, and the Bash route
refuses the write shapes a command names in its own operands.
`block-git-mutations.md`'s `git config` section carries the full
two-surface statement, residual included.

`push` is not on this list: it keeps its own authorization chains, which the
agent-owned-worktree tier neither relaxes nor tightens (`block-git-mutations.md`'s
push section). `--no-verify` keeps its broader any-linked-worktree predicate and
`git commit` its `main`-checkout predicate (their sections there). Do not
conflate the predicates: "agent-owned worktree" is strictly narrower than "any
linked worktree."

## Known gaps

Path-based ownership is a guardrail against mistakes and against the
enumerated git commands above. It is **not** a security boundary against an
agent that can run arbitrary Bash. The known routes around it are listed in
`.agents/references/rule-background/agent-worktrees.md`.
