#!/usr/bin/env python3
"""Write Claude Code's and OMP's subagent limits from the repo's cap N.

`.agents/config.toml` (or consumer `.agents.local.toml`) owns N. Claude Code
reads its limit on running subagents from the env block of `.claude/settings.json`,
and OMP from `task.maxConcurrent` in `.omp/config.yml`; this script keeps both
copies synchronized without rewriting surrounding comments or formatting.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path


def _bootstrap() -> None:
    here = Path(__file__).resolve()
    for parent in (here.parent, *here.parents):
        if (parent / "agentic_workflows" / "__init__.py").is_file():
            if str(parent) not in sys.path:
                sys.path.insert(0, str(parent))
            return


_bootstrap()

from agentic_workflows.worktree_capacity import (  # noqa: E402
    CONFIG_PATH,
    load_max_concurrent_worktrees,
    resolve_config_path,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
SETTINGS_PATH = Path(".claude/settings.json")
SUBAGENT_LIMIT_KEY = "CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS"
_LIMIT_ENTRY = re.compile(rf'("{SUBAGENT_LIMIT_KEY}"\s*:\s*)"[^"]*"')
OMP_CONFIG_PATH = Path(".omp/config.yml")
_OMP_LIMIT_ENTRY = re.compile(r"^(task:\n  maxConcurrent: )\d+$", re.MULTILINE)


def _sync_copy(
    path: Path, entry: re.Pattern[str], value: str, missing: str, *, check: bool
) -> bool:
    current = path.read_text(encoding="utf-8")
    synced, matches = entry.subn(rf"\g<1>{value}", current)
    if matches != 1:
        raise ValueError(
            f"{missing}, found {matches}; add it so the host obeys the cap N."
        )
    if synced == current:
        return False
    if not check:
        path.write_text(synced, encoding="utf-8")
    return True


def sync_subagent_limit(repo_root: Path, *, check: bool) -> bool:
    """Return whether any present host copy differed from N; write N unless *check*."""
    cap = load_max_concurrent_worktrees(resolve_config_path(repo_root))
    claude_path = repo_root / SETTINGS_PATH
    omp_path = repo_root / OMP_CONFIG_PATH
    if not claude_path.is_file() and not omp_path.is_file():
        raise ValueError(
            f"Neither {SETTINGS_PATH.as_posix()} nor {OMP_CONFIG_PATH.as_posix()} "
            f"exists under {repo_root}"
        )
    drifted = False
    if claude_path.is_file():
        drifted |= _sync_copy(
            claude_path,
            _LIMIT_ENTRY,
            f'"{cap}"',
            f"{SETTINGS_PATH.as_posix()} must hold exactly one "
            f'"{SUBAGENT_LIMIT_KEY}": "<number>" entry in its env block',
            check=check,
        )
    if omp_path.is_file():
        drifted |= _sync_copy(
            omp_path,
            _OMP_LIMIT_ENTRY,
            str(cap),
            f"{OMP_CONFIG_PATH.as_posix()} must hold exactly one top-level "
            "`task:` block whose first line is `  maxConcurrent: <number>`",
            check=check,
        )
    return drifted


def _default_root() -> Path:
    cwd = Path.cwd()
    for candidate in (cwd, *cwd.parents):
        if (candidate / SETTINGS_PATH).is_file() or (candidate / OMP_CONFIG_PATH).is_file():
            return candidate
    return REPO_ROOT


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Write Claude Code's and OMP's subagent limits from .agents/config.toml."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="report drift with exit code 1 instead of writing",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="target repository root (defaults to active checkout)",
    )
    args = parser.parse_args(argv)
    root = args.root if args.root is not None else _default_root()
    drifted = sync_subagent_limit(root, check=args.check)
    if drifted and args.check:
        sys.stderr.write(
            f"{SETTINGS_PATH.as_posix()} or {OMP_CONFIG_PATH.as_posix()} "
            f"disagrees with {CONFIG_PATH.as_posix()}; "
            "run `python3 .agents/scripts/sync_claude_subagent_limit.py`.\n"
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
