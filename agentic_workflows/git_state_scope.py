"""The shared-state classification of git subcommands, declared exactly once.

What a git operation touches is a fact about repositories and machines, so it
is declared here — a leaf with no package imports of its own — and every
consumer derives from it. `git_write_guard` derives its agent-owned-worktree
relaxation from `WORKTREE_LOCAL_SUBCOMMANDS`; it never re-states the set.

The declaration classifies subcommands only — never flags or operand shapes:
whether `clean -n` differs from `clean -fdx`, `tag -f` from `tag -d`, or
`checkout <branch>` from `checkout <commit> -- <paths>` is the guard's own
checkers' business, and a member's category is the same for every flag form.
A subcommand with no entry here (e.g. `push`) is decided by the guard's other
lists, not by scope. The one operand-shape fact that lives here despite that
boundary is the stash take-back's: identity-versus-position is a fact about the
shared stack itself, not about any one working tree, so the guard's stash
checker and message path delegate to `stash_take_back_names_a_position` and
`scope_denial_for` rather than restating either.

Three categories, not two, because at least one hazard is shared beyond any
one repository:

- `WORKTREE_LOCAL` — state that exists once per working tree. Only these are
  relaxed inside an agent-owned worktree.
- `REPOSITORY_WIDE` — one instance shared by EVERY worktree of the
  repository: the stash stack, the tag namespace.
- `HOST_WIDE` — shared by every repository on this machine, so no
  repository-scoped rule can contain it (see `HOST_WIDE_HAZARDS`).

`UNVERIFIED` is a fourth, honest state for members whose scope has not been
established in either direction. They are relaxed nowhere.
"""

from __future__ import annotations

import re
from enum import StrEnum


class GitStateScope(StrEnum):
    """The closed set of shared-state categories a git operation can touch."""

    WORKTREE_LOCAL = "worktree-local"
    REPOSITORY_WIDE = "repository-wide"
    HOST_WIDE = "host-wide"
    UNVERIFIED = "unverified"


# The classification itself. The comment on every member states the measured
# basis for its category and must stay true of it.
GIT_STATE_SCOPE: dict[str, GitStateScope] = {
    # One HEAD, one index, and one set of working files per working tree;
    # none of these reaches past the invoking checkout.
    "checkout": GitStateScope.WORKTREE_LOCAL,
    "clean": GitStateScope.WORKTREE_LOCAL,
    "reset": GitStateScope.WORKTREE_LOCAL,
    "restore": GitStateScope.WORKTREE_LOCAL,
    "switch": GitStateScope.WORKTREE_LOCAL,
    "update-index": GitStateScope.WORKTREE_LOCAL,
    # One stash stack (refs/stash) per repository — `drop`/`clear` destroy
    # entries every worktree saved onto it.
    "stash": GitStateScope.REPOSITORY_WIDE,
    # One tag namespace (refs/tags/) per repository — `tag -f`/`-d` re-point
    # or delete a name every worktree resolves identically.
    "tag": GitStateScope.REPOSITORY_WIDE,
    # refs/bisect/* was not verified to be per-worktree, so its scope stays
    # unstated rather than assumed; bisect stays blocked in every tier until
    # verified worktree-local.
    "bisect": GitStateScope.UNVERIFIED,
    # Submodule metadata and shared gitdir layout are unverified across
    # worktrees, so force forms stay blocked in every tier.
    "submodule": GitStateScope.UNVERIFIED,
}

# The relaxation-relevant view of the declaration: exactly the members a
# linked agent-owned worktree may run freely, because their state ends at the
# working tree's own edge. Derived, never re-stated.
WORKTREE_LOCAL_SUBCOMMANDS: frozenset[str] = frozenset(
    subcommand
    for subcommand, scope in GIT_STATE_SCOPE.items()
    if scope is GitStateScope.WORKTREE_LOCAL
)

# Hazards shared across every repository on this machine. No git subcommand
# names them, so they have no members in GIT_STATE_SCOPE.
HOST_WIDE_HAZARDS: tuple[str, ...] = (
    "pre-commit patch cache (~/.cache/pre-commit/patch<ts>-<pid>)",
)

STASH_STACK_DENIAL = (
    "Blocked: the stash stack is one list shared by every worktree in this "
    "repository — `git stash drop`/`git stash clear` can destroy work another "
    "worktree saved onto it. Drop an entry you saved with "
    "`python3 .agents/scripts/agent_stash.py drop <commit>`, which removes only "
    "an `agent/`-tagged entry by its commit hash; anything else is pruned by a "
    "human (see .agents/rules/block-git-mutations.md)."
)
TAG_NAMESPACE_DENIAL = (
    "Blocked: a tag is one name in a namespace shared by every worktree in "
    "this repository — `git tag -f`/`git tag -d` re-point or delete a name "
    "other worktrees and builds may rely on (see "
    ".agents/rules/block-git-mutations.md)."
)
UNVERIFIED_CLASSIFICATION_DENIAL = (
    "Blocked: this subcommand's scope was never verified in either direction "
    "(UNVERIFIED in agentic_workflows/git_state_scope.py), so it earns no "
    "worktree relaxation and this denial stands in every tier until its scope "
    "is verified worktree-local (see .agents/rules/block-git-mutations.md)."
)
SCOPE_DENIALS: dict[str, str] = {
    "stash": STASH_STACK_DENIAL,
    "tag": TAG_NAMESPACE_DENIAL,
    "bisect": UNVERIFIED_CLASSIFICATION_DENIAL,
    "submodule": UNVERIFIED_CLASSIFICATION_DENIAL,
}

# The stash subcommands that take an entry back OFF the shared stack.
STASH_TAKE_BACK_ACTIONS = frozenset({"apply", "branch", "pop"})

# The one operand spelling that names a stash COMMIT itself (identity,
# race-free) rather than a position on the shared stack.
STASH_COMMIT_HASH = re.compile(r"[0-9a-fA-F]{7,64}")


def stash_take_back_names_a_position(args: list[str]) -> bool:
    """True when a stash invocation takes an entry back off the shared stack
    without naming that entry's commit hash."""
    if not args or args[0] not in STASH_TAKE_BACK_ACTIONS:
        return False
    if args[0] == "pop":
        return True
    operands = [token for token in args[1:] if not token.startswith("-")]
    if args[0] == "branch" and operands:
        operands = operands[1:]
    return not (operands and STASH_COMMIT_HASH.fullmatch(operands[0]))


STASH_TAKE_BACK_DENIAL = (
    "Blocked: taking an entry back off a shared stack is allowed only when "
    "the command names that entry's commit hash (identity), never by position "
    "— the stash stack is one list shared by every worktree in this "
    "repository, and a positional take-back (`git stash pop`, `git stash "
    "apply` without a hash operand, `git stash branch` given a stack "
    "reference) consumes whatever was saved there most recently, whoever "
    "saved it. Name the stash commit instead — `git stash apply <commit>` or "
    "`git stash branch <name> <commit>` removes nothing from the stack, "
    "while `git stash pop` cannot accept a hash at all — with the hash "
    "captured race-free when the stash is created (see "
    ".agents/rules/block-git-mutations.md)."
)


def scope_denial_for(subcommand: str, args: list[str]) -> str | None:
    """The denial a dangerous declared member is refused with."""
    if subcommand != "stash":
        return SCOPE_DENIALS.get(subcommand)
    if stash_take_back_names_a_position(args):
        return STASH_TAKE_BACK_DENIAL
    if bool(args) and args[0] in {"clear", "drop"}:
        return STASH_STACK_DENIAL
    return None
