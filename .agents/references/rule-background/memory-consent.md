# Memory Consent Gate — background

The incident, rationale, and detail behind `.agents/rules/memory-consent.md`, moved here so the rule itself stays short. The rule is the owner of what to do; this file explains it.

## Why this rule exists

A record in the untracked, per-machine memory store — dated 2026-07-18,
forbidding autonomous branches, commits, and pushes — silently suppressed a
shipped parallel branch/PR workflow across three separate sessions, with
each agent citing the stale record unprompted, and nothing in the repo able
to catch it because the record was never subject to review.

## Known gaps

This rule is enforced by a `PreToolUse` hook blocking writes to
`~/.claude/**/memory/` and `.remember/` — the same enforcement mechanism as
the `block_git_mutations.py` and `block_grep_search.py` hooks. Like those,
it has real, stated limits:

- **Bash-mediated writes** (`cat > ~/.claude/.../memory/x.md`, `tee`,
  `sed -i`): this repo's `shell_command_parsing.py` has no redirect support
  at all, and a partial parser would give false confidence rather than real
  protection. The built-in automatic-memory-write mechanism is disabled at
  its source instead of being caught after the fact, so this hook is
  defence-in-depth, not the only control.
- **Other coding agents** that never execute this repo's `.agents/hooks/` —
  the hook is advisory only outside this harness.
- **The human's own edits** — by design; a human editing their own memory
  store directly is never blocked.
- **A harness-internal writer**, if one exists outside this repo's own
  tool-call surface — unverifiable from this repo.

The honest framing: the hook enforces "not without a gate" — it can stop an
agent's own tool-mediated write from landing unreviewed. Whether that write
was actually *asked first* is agent compliance with the rule above, not
something the hook itself can verify.
