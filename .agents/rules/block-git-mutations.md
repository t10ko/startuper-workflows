---
trigger: model_decision
description: "The git commands the repo's guard blocks, and where each is allowed; read before running a destructive or repository-state git command."
---

# Block Git Mutations

Mirror `.agents/hooks/block_git_mutations.py` behavior in passive rule form.
This is a deny-list: most git commands are allowed; a specific set of
destructive/irreversible patterns is blocked.

## A command the guard cannot parse is refused, not allowed

The guard tokenizes each command before inspecting it, so a command whose
quoting cannot be resolved — a quote opened and never closed, or a trailing
backslash — is refused, not allowed, and is never evaluated against any
pattern in this file. The refusal says exactly that: no git rule was
consulted and no blocked pattern is named. The command's text is
deliberately not echoed back, because it is arbitrary shell text that can
carry a credential and the caller already knows what it ran. When a command
is refused this way and invokes no git operation, write its body to a file
with the file-writing tool and run that file instead of embedding it inline.

## Agent-owned worktrees: a third relaxation tier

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

Two location-based relaxations already exist below: the main checkout (the
base rules), and any linked worktree, which relaxes `--no-verify` only (via
`_acts_on_a_linked_worktree` — see its own section further down). `git commit`
is judged by the checked-out branch instead, not by the kind of checkout — see
its section. A third, narrower tier sits on top of those: an
**agent-owned worktree** is a direct child of
`<main checkout>/.agents.worktrees/`. Inside one, exactly the subcommands
the block above classifies as worktree-local are fully unblocked regardless
of flags; every subcommand it classifies repository-wide or unverified keeps
exactly the behavior documented in the sections below, in this tier too.
Alongside them, `git worktree remove --force` and `git branch -D` relax as
well, each gated on its own *target* (the `<path>` operand, or every
branch-name operand) rather than on where the command runs from. `branch -D`
genuinely runs from anywhere, since a branch name is never a filesystem path;
`worktree remove --force`'s `<path>` operand needs a base to resolve
against when written relatively, and an absolute path or `-C <dir>` (but
not `--git-dir`/`--work-tree`) supplies one — see its own bullet under
"Blocked patterns" below for the worked example and mechanics. Outside an
agent-owned worktree the whole tier drops away: nothing here changes what
happens in the main checkout or in a non-agent-owned linked worktree.

The worktree-local check (the members the block above classifies
worktree-local) resolves
`-C`/`--git-dir`/`--work-tree` the same way `git commit`'s branch check
already does (see that section below): authorization follows the
*effective* checkout location, not the literal `cwd`, in both directions.
`git -C .agents.worktrees/x reset --hard` run from the main checkout is
authorized; `git -C <main-checkout> reset --hard` run with the session's own
`cwd` inside an agent-owned worktree is still blocked, because the effective
location it resolves to is the main checkout, not the worktree — the same
bypass `git commit`'s `-C` handling already closes, applied to this tier.

`--no-verify` and `git commit` are untouched by this tier: `--no-verify` keeps
its existing, broader "any linked worktree" predicate and `git commit` keeps
its branch predicate. Do not conflate the predicates — an agent-owned worktree
is strictly narrower than "any linked worktree."

The full rule — the exact root-directory test, the honest "guardrail, not a
security boundary" framing, and its known gaps — lives in
`.agents/rules/agent-worktrees.md`. Unlike this file, that one **is**
projected into `.claude/rules/` and auto-loaded into every session (this
file is deliberately excluded — see `.agents/rules/README.md`'s "Claude Code
projection" section): a new *permission* only changes behavior if an agent
actually reads it, unlike a prohibition a live hook enforces regardless.

## The guard judges the `cwd` before the command, moved only by a plain `cd <dir> &&`

Every location-based relaxation in this file — `--no-verify` from a linked
worktree, `git commit` off `main`, and the whole agent-owned-worktree tier
above — is keyed on one directory: the shell's working directory *before* the
command runs, exactly as `PreToolUse` reports it, moved only by the `cd` forms
below. The guard reads the `cd` segments that come before the git command in
the same call (`_guaranteed_cwd` in `agentic_workflows/git_write_guard.py`):

- **Followed:** a plain two-word `cd <dir>` joined to the next segment by `&&`
  (or first in the call). A relative `<dir>` resolves against the reported
  `cwd`, an absolute one replaces it, and several such `cd`s apply in order.
- **Ignored:** a `cd` joined by `||`. It runs only after the previous command
  failed, so the shell stayed where it was.
- **Directory unknown:** a `cd` joined by `;`, `|`, `&` or a parenthesis, and
  every other `cd` spelling (`builtin cd`, `cd -L x`, a bare `cd`). Its effect
  cannot be read from the command, so the git command is judged with no known
  directory: no location-based relaxation applies, and a command that needs
  one is blocked.

The guard sees nothing else of the shell. A `cd` made in an earlier tool call
counts only when the session's working directory persists between the calls.

Three ways aim a command at a worktree. Prefer the first — it does not depend
on `cd` handling or on any shell state persisting between tool calls:

```bash
git -C .agents.worktrees/my-group reset --hard        # recommended: works
                                                        # regardless of cwd
```

```bash
cd .agents.worktrees/my-group && git reset --hard     # allowed: the guard
                                                        # follows this `cd` and
                                                        # judges the command there
```

```bash
cd .agents.worktrees/my-group   # one call
git reset --hard                # a separate, later call — now the reported
                                 # cwd really is the worktree
```

The third form only works when the session's actual working directory
persists between the two calls.

**`-C` is proven for `--no-verify` too, settled, not a work in progress.**
`--no-verify` and `git commit` resolve the effective checkout location through
one function — the same `-C`/`--git-dir`/`--work-tree` resolution `git commit`'s
own check has always used (see that section below) — so the two cannot
disagree about which checkout a command acts on, though each then asks its own
question of it (linked worktree, or checked-out branch). Measured directly
against the guard:

```bash
git -C <linked worktree> commit --no-verify -m "wip: checkpoint"  # cwd = main checkout -> allowed
git -C <main checkout>   commit --no-verify -m "wip: checkpoint"  # cwd = worktree      -> blocked
```

The second line is the one that matters: aiming `-C` at the main checkout
while your session's own `cwd` happens to be inside a worktree does **not**
slip `--no-verify` through — the effective location it resolves to is the
main checkout, and the block still applies there. `-C <worktree-path>` is
the recommended idiom for every location-based check in this file,
`--no-verify` included.

## `-C`, `--git-dir`, and `--work-tree` resolve identically — what differs is what they name

All three options are resolved by the same code path — there is no
per-flag exception. What differs is what *kind* of path each
option names, and which working tree ends up owning it once the guard
walks up from there looking for the nearest `.git` entry:

| What the option names | Result |
| --- | --- |
| A work tree — `-C <worktree>`, `--work-tree=<worktree>` | Lands inside it — the relaxation applies |
| A git directory — `--git-dir=<main>/.git/worktrees/<name>` | Walks up to the main checkout — fails closed |
| A worktree's own `.git` file — `--git-dir=<worktree>/.git` | Lands inside that worktree — the relaxation applies |

The middle row is correct behavior, not a limitation to work around:
pointing `--git-dir` at the internal administrative directory a linked
worktree's metadata lives under (inside the main checkout's own
`.git/worktrees/`) walks back up into the main checkout — the same result
as never giving the flag at all, because that administrative directory is
not itself a working tree. To reach a worktree, name the worktree itself —
with `-C`, `--work-tree`, or `--git-dir=<worktree>/.git` (its own `.git`
file, not the main checkout's internal copy of its metadata) — not the
metadata directory backing it.

This table explains resolution of the *checkout location* used by
`--no-verify`, `git commit`'s branch check, and the relaxed-subcommand tier above. A
`worktree remove --force` `<path>` *operand* is a related but separate
concern — see the worked example under "Blocked patterns" below for how
`-C` interacts with that operand specifically, and the important "anywhere
inside the repository, not anywhere" qualifier that applies to both. A raw
`worktree add` has no operand rule: it is denied whatever its `<path>`.

## Always blocked, regardless of flags

- `git send-pack` (the plumbing command underneath `push`; writes refs/objects
  to a remote — stays fully blocked with no exception, unlike `push` itself,
  see "`git push`: blocked except the one canonical branch/PR-workflow form"
  below)
- `git config`, unconditionally, including read-only forms like `--get`/
  `--list`/`--global` — see "`git config` is fully blocked, both via Bash
  and via direct file edits" below.
- `git commit-tree`, `git hash-object`, `git mktree`, and `git update-ref`
  (the plumbing commands that write objects or move refs directly) are
  denied in every tier, an agent-owned worktree included: together they
  land a commit and repoint a branch without the `git commit` block ever
  running — see the `git commit` section below.

`git checkout` (ref switch, path-based discard, `-b` create+switch, detached
HEAD), `git switch`, and `git update-index` were on this list too until the
agent-owned-worktree tier above began carving out the subcommands the
generated block there classifies as worktree-local. `git bisect` stays on this
list in every tier since its scope is unverified — the block's unverified
entries are relaxed nowhere. Outside an agent-owned worktree everything on this
list remains blocked. `send-pack` and `config` are not the only subcommands
with no location-based exception — `reflog expire`/`delete`,
`gc --aggressive`/`--prune`, and blocked `remote` writes (below) have none
either; they simply belong to a different section because each is a flag-gated
*pattern* rather than a subcommand blocked in full regardless of flags.

## Blocked patterns (subcommand otherwise allowed)

Every pattern below still applies exactly as written in the main checkout
and in a non-agent-owned linked worktree. Inside an agent-owned worktree, a
pattern whose subcommand the generated block in "Agent-owned worktrees: a
third relaxation tier" above classifies as worktree-local is fully
unblocked regardless of the flag conditions described here; every other
subcommand below stays blocked there exactly as written. `branch -D` and
`worktree remove --force` relax too, but by a different mechanism — see
their own bullets below.

- `git reset --hard` (bare `reset`, `reset <path>`, `reset --soft`/`--mixed`
  stay allowed)
- Force-flag family: `git branch -D` / `--delete --force`, `git tag -f`/
  `--force`, `git restore` on a path (see below), `git submodule ... --force`,
  `git worktree remove --force`/`-f`
  - Exceptions: `git add -f` and `git rebase -f`/`--force-rebase` stay allowed.
  - `git branch -D` is additionally allowed when every branch-name operand
    starts with `sdd/`, `plan/` or `agent/` — the build workflow's two
    prefixes and the agent-session prefix — regardless of where the command runs from. A mixed
    invocation naming even one other branch is still blocked.
  - `git worktree remove --force`/`-f` is additionally allowed when its
    `<path>` operand resolves to an agent-owned worktree (parent exactly
    `<main checkout>/.agents.worktrees`) — the *resolved* target decides,
    not raw location, but a relative operand needs a base to resolve
    against first:

    ```bash
    git worktree remove --force .agents.worktrees/agentwt                        # cwd = main checkout     -> allowed
    git worktree remove --force .agents.worktrees/agentwt                        # cwd = an agent worktree -> blocked
    git -C <main checkout> worktree remove --force .agents.worktrees/agentwt     # any cwd inside the repo -> allowed
    ```

    A bare relative operand resolves against the session's own `cwd`, so
    the same string is authorized from one `cwd` and blocked from another.
    `-C <dir>` moves that resolution base — a relative operand then
    resolves against `<dir>` instead of the session's actual `cwd` — and
    works for `worktree remove --force` too, the
    same as it does for `--no-verify`/`commit`/the relaxed-subcommand
    tier. `--git-dir` and `--work-tree` do **not** move this base, since
    neither changes git's working directory: a relative operand alongside
    either of those still resolves against wherever the session actually
    is. An absolute path needs no base at all and always resolves the same.

    **Both an absolute path and `-C <dir>` plus a path relative to `<dir>`
    work from anywhere *inside the repository* — not literally anywhere.**
    `-C` moves the base a relative path resolves against, but it does not
    move the anchor that decides which checkout is "the main checkout" for
    the ownership test itself: that anchor always follows the session's own
    actual working directory, walked back to its own main checkout, never
    the `-C` value. This is deliberate — otherwise a command could aim the
    ownership test at some other repository's `.agents.worktrees` entirely
    — but the consequence is that a shell sitting outside this repository
    can never establish which checkout is "the" main one, so every worktree
    command fails closed there regardless of how the path is written.
- `git tag -d`/`--delete` need no force flag and carry the same
  every-tier denial as `git tag -f`/`--force` in the force-flag family
  above: one tag name is shared by every worktree, and deleting it
  removes that name for all of them at once. Creating and listing tags
  stays allowed, and capital `-F` is a message-file flag, not a force
  flag.
- `git clean` — UNLESS `-n`/`--dry-run` is present
- `git restore <path>` — UNLESS `--staged`/`-S` is present (staged-only
  unstage is safe)
- `git stash drop` / `git stash clear` — and, in every tier, every stash
  take-back that does not name its target's commit hash: `git stash pop`
  in every spelling, plus `git stash apply`/`git stash branch` given a
  stack position (`stash@{n}`, `refs/stash`, bare `stash`) or no stash
  operand. Staying allowed: the add-only forms (`git stash push`/
  `create`/`store`), the read-only ones (`list`/`show`), and take-backs
  that name an explicit commit hash — `git stash apply <hash>`,
  `git stash branch <name> <hash>`. See "The shared stash stack" below
  for where that hash comes from, race-free.
- `git reflog expire` / `git reflog delete` (every other reflog action stays
  allowed) — never relaxes, even inside an agent-owned worktree: the reflog
  is shared with the main checkout.
- `git gc --aggressive` or `git gc --prune=...` (bare `gc`/`gc --auto` stays
  allowed) — never relaxes, for the same shared-state reason.

## The shared stash stack: additive only for agents — capture the hash at save time

The stack is one list shared by every worktree of this repository. The
commands that touch it without destroying anything are the additive ones —
`git stash push`, `git stash create`, `git stash store` — plus the
read-only `git stash list`/`git stash show`. Everything that takes an
entry back off the stack is denied in every tier unless it names that
entry's explicit commit hash: `git stash pop` in every spelling, `git
stash apply`/`git stash branch` given a stack position (`stash@{n}`,
`refs/stash`, bare `stash`) or no stash operand, and `git stash drop`/
`git stash clear` outright. The one way an agent shrinks the stack is
`python3 .agents/scripts/agent_stash.py drop <commit>`: git drops only by
position, never by hash, so the script finds the entry by its commit hash,
refuses any entry whose message does not start `agent/`, and drops it by the
position it holds at that moment. Save such an entry with
`python3 .agents/scripts/agent_stash.py save --tag <tag>`, which stores it as
`agent/<tag>` and prints its hash. Every other entry is pruned by a human.

The hash a permitted take-back names has to come from somewhere, and the
only race-free place to get it is the save itself. `git stash create` is
the one stash command that prints the hash, and it modifies nothing — not
the stack, not the working tree; `git stash store` then puts exactly that
commit onto the stack. Run them as one step and keep the hash where a
later session can find it:

```bash
HASH=$(git stash create "wip: describe the work")    # prints the hash; saves nothing
git stash store -m "wip: describe the work" "$HASH"  # adds that exact commit to the stack
```

`git stash push` saves too, but prints no hash — an agent that saves with
`push` alone has no identity to recover with, and a stash whose hash was
never captured is unrecoverable through the permitted path. Positions are
worthless as names on this stack: another worktree's save between this
agent's save and any later `git stash list` renumbers every entry, so
`stash@{0}` may already be someone else's work — but a hash names an
immutable commit no renumbering can redirect. Recovery by identity, `git
stash apply <hash>` or `git stash branch <name> <hash>`, removes nothing
from the stack, so the entry stays for whoever else needs it.

## The commit gate's set-aside: unstaged edits live in a machine-wide cache while hooks run

Every `git commit` hands the working tree to pre-commit first (when configured),
and pre-commit clears unstaged changes for the hooks' duration: it writes
the unstaged diff (`git diff-index --binary`, working tree against the
index) to `~/.cache/pre-commit/patch<ts>-<pid>` (or `$PRE_COMMIT_HOME`
when set), reverts the working tree to the index (`git checkout -- .`),
and re-applies the patch (`git apply`) when the hooks finish. Staged
work survives the whole round trip — the index is both what hooks see
and what the commit carries. A commit killed by a tool timeout
mid-set-aside discards unstaged edits: it never reaches that restore,
and `git status` afterwards reports the file unmodified, while the
only surviving copy of the lost work is the patch file.

No marker exists beyond the cache itself. pre-commit's stash notices
go only to the killed process's own output, `pre-commit.log` is written
only on a caught exception — a SIGTERM/SIGKILL kill is never caught —
and patch files are never deleted, so the cache holds restored and
unrestored entries and the presence of a patch file is not evidence of
a loss. The cache is machine-wide, shared by every repository on this
machine, and its entries carry no repository, branch, or worktree
attribution — an epoch timestamp and a PID — so a recovering agent
cannot reliably identify its own entry: recovery is not merely awkward
but potentially wrong (applying another repository's patch is a real
outcome) and is not prescribed as safe. Before any manual application,
a human must check the entry's timestamps against when the loss
happened and the patch content against the lost file's expected diff.
The convention that avoids the loss entirely: stage everything a
commit is meant to carry before issuing the commit. Loss-mode twin:
`.agents/rules/agent-worktrees.md`'s killed-commit section.

## `--no-verify` and `-n`: blocked in the main checkout, allowed in linked worktrees only for intermediate checkpoints

- From the main checkout's working directory, `--no-verify` anywhere in a
  git invocation (and `-n` on `git commit`) is blocked unconditionally,
  regardless of subcommand.
- `SKIP=...` / `PRE_COMMIT_ALLOW_NO_CONFIG=...` and `git -c core.hooksPath=...`
  on `git commit` are blocked in every checkout, including linked worktrees.
- From a linked git worktree, `git commit` with `--no-verify` or `-n` is
  allowed **only** for intermediate checkpoint commits whose `-m`/`--message`
  subject starts with `wip:`, `test(red):`, or `worktree-acquire:`. Any final
  commit message (such as `feat:`, `fix:`, `refactor:`, `test:`) or an
  `--amend --no-verify` without a checkpoint `-m` subject is blocked, because
  a subagent's final commit must run without `--no-verify` and pass the
  commit gate. Both `.agents/scripts/implement_run.py merge` and `git push` on a
  session branch refuse a branch whose `HEAD` commit is still a checkpoint.
  It does not relax any *other* blocked pattern — e.g. `git checkout
  --no-verify` is still blocked because `checkout` is always blocked, and
  `git reset --hard --no-verify` is still blocked because of `--hard`.
- Detection is not a hardcoded path check. The hook resolves the *effective*
  checkout location — the session's `cwd`, or the location named by a
  `-C`/`--git-dir`/`--work-tree` override when the invocation carries one,
  the same resolution `git commit`'s check below uses — and walks up from
  there to the nearest `.git` entry: a linked worktree's `.git` is a *file*
  whose `gitdir:` line points at `<repo>/.git/worktrees/<name>`, while the
  main checkout's `.git` is a real directory. If that location is missing,
  unreadable, or not inside any git worktree, the guard fails closed and
  blocks `--no-verify` as before.
- The effective location is the `cwd` as it stands before the command runs,
  moved only by a plain `cd <dir> &&` ahead of the command in the same call —
  see "The guard judges the `cwd` before the command, moved only by a plain
  `cd <dir> &&`" above for the exact mechanics and the reliable `-C` form,
  proven for this check too.

## `git commit` on `main`: always blocked

- `git commit` (plain or `--amend`) is blocked for every agent-issued
  invocation whose checkout has the `main` branch checked out, regardless of
  any run-state file and of whether that checkout is the main checkout or a
  linked worktree. Changes reach main through a PR. The owner may also
  authorize the guarded landing workflow under `.agents/rules/github-pr-cli.md`.
- On any other branch, `git commit` is permitted in the main checkout and in
  every linked worktree alike — per-task commits inside an isolated worktree
  (e.g. a build group's sandbox) and commits on a feature branch in
  the main checkout are both exactly what this rule leaves open. A detached
  HEAD moves no branch, so a commit on one is not blocked either.
- The branch is read straight off disk, never by running `git`: the `HEAD`
  file of the checkout's git dir (a linked worktree's lives under
  `<main>/.git/worktrees/<name>/`, named by its `.git` pointer file). Only the
  exact branch `main` is blocked; `main-fix` or `feature/main` are not.
- The effective checkout location this rule evaluates is not raw `cwd`
  alone: if the invocation's top-level options include `-C <path>`,
  `--git-dir=<path>`/`--git-dir <path>`, or
  `--work-tree=<path>`/`--work-tree <path>`, that path (resolved against
  `cwd` if relative) is used instead, so `git -C <checkout-on-main> commit`
  run with `cwd` set to a feature worktree is still blocked, and
  `git -C <checkout-off-main> commit` run from a checkout that is on `main` is
  not.
- If `cwd` is missing, or the checkout's `HEAD` can't be read at all (no
  `.git` entry, a missing or non-UTF-8 `HEAD`, a pointer naming no git dir),
  the guard fails closed and blocks the commit — same fail-closed posture as
  the `--no-verify` rule above.
- `--no-verify` is a separate rule with its own, narrower predicate: it stays
  blocked in the main checkout whatever branch that is on, so `git commit
  --no-verify` on a feature branch there is still refused.
- The branch is read when the guard runs, not when the command does: a
  `git switch main` (or `checkout`) earlier in the same command line, run
  where those are allowed (an agent-owned worktree), is not seen by the
  segment after it. The push chain still refuses to push to `main`.
- This rule cannot detect or "authorize" a human typing `git commit`
  directly in their own terminal — that command never passes through
  the agent tool layer and is never seen by this hook at all; "only a human
  commits on `main`" is the outcome this rule produces, not a capability it
  exercises.
- Not closed by this rule (an accepted limitation of this hook's design): a
  pre-defined shell/git alias resolving to `commit` (e.g. `git config alias.ci commit`
  then `git ci`). Every other blocked subcommand in this file (e.g. `git branch -D`)
  is equally alias-bypassable. The plumbing route out of this rule,
  by contrast, is closed: `commit-tree`, `hash-object`, `mktree`, and
  `update-ref` — the plumbing commands that write objects or move refs
  directly — are denied in every tier (see "Always blocked, regardless of
  flags" above), so landing a commit object and repointing a branch
  without ever invoking the literal `commit` subcommand no longer works.
  The porcelain history-movers (`merge`, `rebase`, `cherry-pick`,
  `revert`, `am`) stay allowed deliberately — the line is drawn at direct
  plumbing writes, not at every command that moves a ref.

## `git push`: blocked except the one canonical branch/PR-workflow form

- `git push` is no longer blocked outright. Exactly one push shape can be
  authorized — `git push -u origin HEAD:<branch>`, the form the branch/PR
  workflow issues from its integration worktree. Every other push shape is
  still denied by shape alone: bare `git push`, `git push origin <branch>`
  (missing `-u`), `--all`, `--mirror`, delete refspecs (`origin :<branch>`),
  non-`HEAD` sources (`origin feature:branch`), and any force flag
  (`--force`/`--force-with-lease`, which lengthens the arg list past the
  exact three-token canonical shape).
- `git send-pack` — the plumbing command underneath `push` — stays blocked
  unconditionally; there is no plumbing-push exception.
- A merged PR's remote branch can be retired by the guarded landing client
  under `.agents/rules/github-pr-cli.md`. This gives the shell no new push form.
- Even for the canonical shape, a push is authorized only when the facts of
  one chain hold. Any failure denies with a specific reason (never a generic
  "denied"), and every step fails closed when a required fact cannot be
  established. Who owns the branch picks the chain: a branch in a namespace
  the build workflow owns (`plan/`, `sdd/` — `AGENT_BRANCH_PREFIXES`, the
  same two the `git branch -D` carve-out names) takes the **run chain**,
  items 1–3 below; every other branch takes the **session chain** after
  them.
  1. **Not the default branch** (both chains). `HEAD:main` is always denied —
     the workflow never pushes straight to `main`.
  2. **Branch owned by a run that is still running.** The push branch must
     have a per-run state record in the _main_ checkout at
     `docs/runs/plan-runs/<branch>.md` whose `Branch:` field matches
     exactly and whose `Run status:` field is still `InProgress`. The record
     always lives in the main working tree, so a push issued from inside the
     linked integration worktree resolves back to the main checkout (parsing
     the worktree's `.git` `gitdir:` line, the same `.git`-entry walk the
     `--no-verify`/`git commit` rules use) to find it. A missing file, an
     unparsable record, or a mismatched `Branch:` field denies.
  2a. **The run has not been closed.** A record outlives its run: a `Finished`
     transition leaves the branch and both SHAs standing, so every other fact
     here keeps holding. `Run status: Finished` denies with its own reason.
     What may land after a human closes a run is that human's decision, and
     re-opening the run (or starting a new one) is how it is made — not a
     leftover record.
  3. **Commit matches the round's verified SHAs.** The commit `HEAD` actually
     points at — resolved with `git rev-parse HEAD` in the pushing worktree —
     must equal _both_ the record's verify-status SHA and its
     secret-scan-clean SHA. This blocks pushing any commit other than the exact
     one this round verified and secret-scanned.
- **The session chain: any branch no run owns.** A session that made its own
  branch and worktree owns no plan-run record, so the run chain refused every
  one of its pushes. This chain reads its two facts from git at push time
  instead of trusting a record, and names no agent, vendor or branch prefix:
  1. **The branch is the one checked out here.** `HEAD:<branch>` must name the
     branch `git rev-parse --abbrev-ref HEAD` reports at the effective
     location, so a push can never alias HEAD onto another name. A detached
     HEAD denies. Git itself allows one checkout per branch, so this is also
     the ownership fact: nobody else can be standing on it.
  2. **No outgoing commit adds a credential-shaped value.** The guard scans
     every commit's patch in `origin/main..HEAD` (`git log -p`) with
     `scan_diff_for_secrets` — not the net diff over main, because a push
     publishes history and a credential added in one commit and removed in the
     next is still on the remote. The denial names the type, file and commit,
     never the value. If `origin/main` or the log cannot be read, or the patch
     passes 50,000 lines (a time budget so the hook's timeout never decides),
     the push is denied rather than waved through unscanned — `git fetch`
     repairs a stale `origin/main`.
  3. **HEAD is not a checkpoint commit.** If the `HEAD` commit subject starts
     with a checkpoint prefix (`wip:`, `test(red):`, `worktree-acquire:`), the
     push is denied until finalized.
  What it deliberately does not require is a record or verified SHAs: the
  pre-commit gate already ran on each commit, CI runs the project's verify
  command on the pull request, and the reviewed PR lands under
  `.agents/rules/github-pr-cli.md`. The chain enforces what a review cannot
  undo — a published credential — and what destroys someone else's work:
  `main`, aliasing, and a run's namespace. Stated limit: the scan's base is
  the local `origin/main` ref, so a route that rewrites that ref outside this
  tool layer's view blinds it — a guardrail against mistakes, not a boundary
  against an agent running arbitrary Bash.
- Detection is not a hardcoded path check. If `cwd` is missing, the main
  checkout can't be resolved, or the pushed commit can't be resolved (git not
  on PATH, `rev-parse` error/timeout/non-zero exit), the guard fails closed and
  denies.
- Same alias bypass caveat as `git commit` above: this is enforced on
  the literal `push` subcommand seen through the host's tool layer, not on a
  human's own terminal or a pre-defined alias.

## `git config` is fully blocked, both via Bash and via direct file edits

- `git config` is blocked unconditionally via the `Bash` tool, for every
  form — write (`git config core.bare true`) and read (`git config --get
  user.name`, `--list`, `--global ...`) alike. There is no read-only
  carve-out; this is stricter than every other subcommand in this file.
- The file-edit route is enforced by a second, independent `PreToolUse`
  hook, `.agents/hooks/block_git_internals_edit.py` (matcher:
  `Edit|Write|NotebookEdit`). It refuses any file-edit tool call whose
  target lies in one of two protected path classes: **git's administrative
  area** — any path at or below a `.git` entry, including `.git/config`,
  `.git/hooks/*`, `HEAD`, `refs`, and a linked worktree's own `.git`
  pointer file, which is a *file* named `.git` and reachable by no
  filename rule, which is why the guard is a path class — and **the
  plan-run authorization records** the push gate reads (everything at or
  below `docs/runs/plan-runs/`), plus the per-user git configuration
  git reads for every repository on the host (`~/.gitconfig` and the
  `git/` directory under the user's config home — `git config --global` is
  denied on the Bash route, so leaving those writable here would reopen the
  bypass from outside the repository). This closes the bypass where an
  agent edits `.git/config` directly with the `Edit`/`Write` tool instead
  of running `git config` in a shell, which the Bash-only
  `block_git_mutations.py` hook can never see. Logic lives in
  `agentic_workflows/git_internals_edit_guard.py`, tested in
  `tests/unit/test_git_internals_edit_guard.py`.
- **The hooks directory is shared by every worktree, and nothing about the
  directory itself says so.** `.git/config` sets `core.hooksPath` to an
  absolute path into the main checkout's `.git/hooks`, so every linked
  worktree resolves its hooks from that one directory, and one successful
  write into it disables the commit gate for all of them at once — not
  only the worktree the write was issued from. That consequence is
  invisible to a reader of the directory, which is why the rule files
  state it and both surfaces refuse the path class instead of trusting a
  writer to recognize shared state.
- The Bash route to those same two classes is closed for the shapes a
  command names in its own operands, by a companion `PreToolUse` hook,
  `.agents/hooks/block_protected_path_write.py` (matcher: `Bash`):
  redirects (`>` and `>>`), heredocs, `tee`, `sed -i`, `cp`/`mv`/`dd
  of=`/`install` destinations, `ln`, and the delete/permission shapes
  (`rm`, `truncate`, `touch`, `chmod`) are refused when their operand
  lands in a protected class, and a recognized write whose target cannot
  be read (a variable, a command substitution, a glob) is refused
  fail-closed. **What stays open on the Bash route, stated open:** an
  interpreter writing through its own runtime — `python -c`, a script runner,
  a `bash -c`/`eval` body (a redirect inside such a body is one of these
  spellings, not an exception to it), `patch`, `rsync`, `tar` — is
  invisible to an operand recognizer, and that is the same route the
  orchestration's own legitimate record writes travel. Every closure in
  this section names its surface: a refusal on the file-edit route never
  covers the Bash route, and no claim in this file may read as if it did.
  Logic lives in `agentic_workflows/protected_path_write_guard.py` and
  `agentic_workflows/shell_write_targets.py`, tested in
  `tests/unit/test_protected_path_write_guard.py`.
- Neither hook can stop a human editing `.git/config` directly in their own
  editor/terminal, or another local process (a GUI git client, etc.)
  writing to it outside of the host's tool layer — same class of limitation
  as the alias bypass noted under `git commit` above.

## Left unchanged

- `git remote` keeps its existing allow-list behavior (read-only actions like
  `get-url`/`show`/`-v` allowed, `remote add`/`remove`/`set-url` blocked).

## Everything else is allowed by default

`add`, `commit` (blocked while `main` is checked out — see
"`git commit` on `main`: always blocked" above; allowed on any other
branch), `branch` (create/rename/safe `-d` delete),
`merge`, `rebase`, `pull` (including `--rebase`), `fetch`,
`stash push`/`create`/`store` and `stash apply`/`stash branch` by hash
(every positional take-back is denied — see the stash section above),
`tag` (create/list allowed — `-f`/`--force` and `-d`/`--delete` are denied
in every tier; capital `-F` stays allowed), `rm`, `mv`,
`cherry-pick`, `revert`, `am`, `submodule` (non-force), `init`, `clone`,
`worktree prune`/`lock`/`unlock`/`move`/`remove` (non-force),
`sparse-checkout`, `notes`, `format-patch`, `fetch-pack`, and read-only
inspection (`status`, `diff`, `log`, `show`, `blame`, `grep`, etc.).

A raw `git worktree add` is denied in every shape, whatever its `<path>`
operand, including a path under `<main checkout>/.agents.worktrees`: create a
worktree only with `.agents/scripts/worktree_acquire.py` (`agent-worktrees.md`). This
is the one entry that moved out of this "allowed by default" list rather
than into it.

- If a command mixes an allowed and a blocked git segment, treat the whole
  command as blocked and remove the blocked step.
- If the user explicitly asks for a blocked git operation, stop and ask for
  confirmation or approval instead of executing it silently.

## Automated loop scope

This block is a real `PreToolUse` hook (`.agents/hooks/block_git_mutations.py`)
that runs in Claude Code, Codex, and OMP through their configured hook layers;
dispatched subagents and workflow agents may be unguarded in child runtimes
that do not inherit host hooks. Any automated loop gets only the relaxations
written above for its `cwd`; one that must commit on `main`, or push in a shape
this file blocks, needs a human. Full rule and known gaps:
`.agents/rules/agent-worktrees.md`.
