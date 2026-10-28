"""Write Claude Code's subagent limit from the repo's cap N.

`.agents/config.toml` owns N (consumer overrides in `.agents.local.toml`).
Claude Code reads its limit on running subagents only from the env block of
`.claude/settings.json`, and a settings file cannot point at another file, so
that key holds a copy. This script is the copy's single writer: edit N in the
config, never the settings file. Run it after changing N (or wire it into a
pre-commit hook); `tests/unit/test_claude_projection.py` fails on drift.

Only the one value is rewritten in place, so the settings file keeps its
formatting.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path


# This file may be reached through a symlink into a shared checkout of this
# repo, so the runtime is located relative to the symlink-resolved path:
# walk up from here to the directory containing agentic_workflows/, and put
# it on sys.path before any agentic_workflows import runs.
def _bootstrap() -> None:
    here = Path(__file__).resolve().parent
    for candidate in (here, *here.parents):
        if (candidate / "agentic_workflows" / "__init__.py").is_file():
            sys.path.insert(0, str(candidate))
            break
    if str(here) not in sys.path:
        sys.path.insert(0, str(here))


_bootstrap()

from agentic_workflows.worktree_capacity import (
    load_max_concurrent_worktrees,
    resolve_config_path,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
SETTINGS_PATH = Path(".claude/settings.json")
SUBAGENT_LIMIT_KEY = "CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS"
_LIMIT_ENTRY = re.compile(rf'("{SUBAGENT_LIMIT_KEY}"\s*:\s*)"[^"]*"')


def sync_subagent_limit(repo_root: Path, *, check: bool) -> bool:
    """Return whether the settings copy differed from N; write N unless *check*."""
    cap = load_max_concurrent_worktrees(resolve_config_path(repo_root))
    settings_path = repo_root / SETTINGS_PATH
    current = settings_path.read_text(encoding="utf-8")
    synced, matches = _LIMIT_ENTRY.subn(rf'\g<1>"{cap}"', current)
    if matches != 1:
        raise ValueError(
            f"{SETTINGS_PATH.as_posix()} must hold exactly one "
            f'"{SUBAGENT_LIMIT_KEY}": "<number>" entry in its env block, found '
            f"{matches}; add it there so Claude Code obeys the cap N."
        )
    if synced == current:
        return False
    if not check:
        settings_path.write_text(synced, encoding="utf-8")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Write Claude Code's subagent limit from .agents/config.toml."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="report drift with exit code 1 instead of writing",
    )
    args = parser.parse_args(argv)
    drifted = sync_subagent_limit(REPO_ROOT, check=args.check)
    if drifted and args.check:
        sys.stderr.write(
            f"{SETTINGS_PATH.as_posix()} disagrees with the "
            "`.agents/config.toml` cap; run "
            "`python3 .agents/scripts/sync_claude_subagent_limit.py`.\n"
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
