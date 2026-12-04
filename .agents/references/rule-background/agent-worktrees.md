# Agent-Owned Worktrees — background

The known gaps behind `.agents/rules/agent-worktrees.md`, moved here so the rule itself stays short. The rule is the owner of what to do; this file lists the routes its guard does not close.

## Known gaps

Path-based ownership is a guardrail against mistakes and against the
enumerated git commands in the rule. It is **not** a security boundary against an
agent that can run arbitrary Bash:

- `bash -c "git worktree remove -f /anything"` is invisible to this guard:
  `strip_shell_wrappers` does not strip `bash`/`sh`, and the quoted body is a
  single token. This gap predates this change; letting forced removal
  through for agent-owned paths makes it more valuable to an attacker who
  can already run arbitrary Bash, not newly unsafe.
- **The ownership anchor is no longer rewritable through the tool layer —
  closed per surface, with one stated residual.** A worktree's `.git`
  pointer file is an ordinary writable file, and rewriting its `gitdir:`
  line re-points the root every ownership decision is anchored on; this
  entry recorded that as an open gap. The write is now refused on **both**
  surfaces where the route can be decided, each closure naming its
  surface. The **file-edit** route (`block_git_internals_edit.py`) refuses
  every path at or below a `.git` entry — the pointer file is a *file*
  named `.git`, reachable by no filename rule, so the guard is a path
  class, and the class is not anchored to this repository, so a wholly
  fabricated directory with its own hand-written `.git` file is refused
  the same way. The **Bash** route (`block_protected_path_write.py`)
  refuses the same class when the command names the path in its own
  operands — redirects, heredocs, `tee`, `sed -i`, `cp`/`mv`/`dd
  of=`/`install` destinations, `ln`. Stated open on the Bash route only:
  an interpreter writing through its own runtime (`python -c`, a wrapped
  script invocation, a `bash -c`/`eval` body) is invisible to an operand
  recognizer — the same route the orchestration's own legitimate record
  writes travel — so the file-edit refusal does not cover it, and no
  statement here may read as if it did. This remains the mirror image of
  the `worktree move` gap below: that one relabels a *target*; this one
  redirected the *root* the target is checked against.
- `git worktree move <human-worktree> .agents.worktrees/pwned` relabels a
  human's own worktree as agent-owned by path alone. A plain `mv` of the
  directory achieves the identical relabeling with no git subcommand at
  all — its operands name no protected path, so neither write guard sees
  it. Where that route once also leaned on a hand-edited `.git` file, that
  leg is now refused on both surfaces (see the ownership-anchor bullet
  above). Restricting `worktree move`'s destination operand is
  the natural follow-up and is not part of this change.
- `sdd/` and `plan/` are agent-writable branch namespaces. A human branch
  that happens to use either prefix is force-deletable under this rule the
  same as an agent's own.
