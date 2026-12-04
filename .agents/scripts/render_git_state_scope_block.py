#!/usr/bin/env python3
"""Render the git state-scope declaration into the delimited block both
rule files carry.

The classification of what each `git` subcommand touches lives once, in
`agentic_workflows/git_state_scope.py`. Regenerate with:

    python3 .agents/scripts/render_git_state_scope_block.py --apply
"""

from __future__ import annotations


def _bootstrap() -> None:
    import sys as _sys
    from pathlib import Path as _Path

    here = _Path(__file__).resolve().parent
    for candidate in (here, *here.parents):
        if (candidate / "agentic_workflows" / "__init__.py").is_file():
            _sys.path.insert(0, str(candidate))
            break
    if str(here) not in _sys.path:
        _sys.path.insert(0, str(here))


_bootstrap()

import argparse
import sys
import textwrap
from pathlib import Path

from agentic_workflows.git_state_scope import (
    GIT_STATE_SCOPE,
    HOST_WIDE_HAZARDS,
    GitStateScope,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
RULE_FILES = (
    REPO_ROOT / ".agents/rules/agent-worktrees.md",
    REPO_ROOT / ".agents/rules/block-git-mutations.md",
)
BEGIN_MARKER = "<!-- BEGIN GENERATED: git-state-scope -->"
END_MARKER = "<!-- END GENERATED: git-state-scope -->"

INSERTION_ANCHORS: dict[str, str] = {
    "agent-worktrees.md": (
        "## What's unrestricted inside — scoped to the session's own `cwd`"
    ),
    "block-git-mutations.md": ("## Agent-owned worktrees: a third relaxation tier"),
}

_PROVENANCE = (
    "<!-- Rendered from agentic_workflows/git_state_scope.py by "
    ".agents/scripts/render_git_state_scope_block.py; regenerate with "
    "`python3 .agents/scripts/render_git_state_scope_block.py --apply` — "
    "never hand-edit this block. "
    "tests/unit/test_git_state_scope_block.py fails on any drift from the "
    "declaration. -->"
)

_INTRO = (
    "What each `git` subcommand touches, declared once in code. The "
    "classification covers subcommands only — never flags or operand "
    "shapes — and a subcommand with no entry below is decided by the "
    "guard's other lists."
)

_CATEGORY_DESCRIPTIONS: dict[GitStateScope, str] = {
    GitStateScope.WORKTREE_LOCAL: (
        "state that exists once per working tree; relaxed inside an "
        "agent-owned worktree, and nothing else is"
    ),
    GitStateScope.REPOSITORY_WIDE: (
        "one instance shared by every worktree of this repository, so one "
        "worktree's command can destroy another worktree's"
    ),
    GitStateScope.UNVERIFIED: (
        "scope not established in either direction; relaxed nowhere, so every "
        "tier decides each member by the guard's other lists alone"
    ),
    GitStateScope.HOST_WIDE: (
        "shared by every repository on this machine, so no "
        "repository-scoped rule can contain it"
    ),
}

_DERIVATION = (
    "The guard's agent-owned-worktree relaxation is derived from this "
    "declaration, never re-stated: it is exactly the worktree-local members "
    "above."
)

_WRAP_WIDTH = 79
_BULLET_INDENT = "  "


def _members(scope: GitStateScope) -> list[str]:
    if scope is GitStateScope.HOST_WIDE:
        return list(HOST_WIDE_HAZARDS)
    return [
        subcommand
        for subcommand, member_scope in GIT_STATE_SCOPE.items()
        if member_scope is scope
    ]


def _category_order() -> list[GitStateScope]:
    ordered: list[GitStateScope] = []
    for scope in GIT_STATE_SCOPE.values():
        if scope not in ordered:
            ordered.append(scope)
    if GitStateScope.HOST_WIDE not in ordered:
        ordered.append(GitStateScope.HOST_WIDE)
    return ordered


def render_block() -> str:
    lines: list[str] = [BEGIN_MARKER, _PROVENANCE, ""]
    lines.append(textwrap.fill(_INTRO, width=_WRAP_WIDTH))
    lines.append("")
    for scope in _category_order():
        entries = ", ".join(_members(scope)) or "none"
        bullet = f"- {scope.value} — {_CATEGORY_DESCRIPTIONS[scope]}: {entries}"
        lines.append(
            textwrap.fill(bullet, width=_WRAP_WIDTH, subsequent_indent=_BULLET_INDENT)
        )
    lines.append("")
    lines.append(textwrap.fill(_DERIVATION, width=_WRAP_WIDTH))
    lines.append(END_MARKER)
    return "\n".join(lines)


def insert_or_replace(text: str, block: str, anchor: str) -> str:
    start = text.find(BEGIN_MARKER)
    if start != -1:
        end = text.find(END_MARKER, start)
        if end == -1:
            raise ValueError("existing generated block is never terminated")
        return text[:start] + block + text[end + len(END_MARKER) :]

    heading = text.find(anchor)
    if heading == -1:
        raise ValueError(f"insertion anchor not found: {anchor!r}")
    line_end = text.find("\n", heading)
    if line_end == -1:
        return f"{text}\n\n{block}\n"
    return f"{text[: line_end + 1]}\n{block}\n{text[line_end + 1 :]}"


def apply_to_files(rule_files: tuple[Path, ...], block: str | None = None) -> None:
    block = block if block is not None else render_block()
    for path in rule_files:
        anchor = INSERTION_ANCHORS.get(path.name)
        if anchor is None:
            raise ValueError(f"no insertion anchor registered for {path.name}")
        updated = insert_or_replace(path.read_text(encoding="utf-8"), block, anchor)
        path.write_text(updated, encoding="utf-8")


def main(
    argv: list[str] | None = None,
    *,
    rule_files: tuple[Path, ...] = RULE_FILES,
) -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Render the git state-scope declaration as the delimited block "
            "the rule files carry; prints to stdout unless --apply."
        )
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="insert or replace the block in the rule files in place",
    )
    args = parser.parse_args(argv)

    block = render_block()
    if not args.apply:
        sys.stdout.write(block + "\n")
        return
    apply_to_files(rule_files, block)


if __name__ == "__main__":
    main()
