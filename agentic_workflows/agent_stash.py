"""An agent's own entries on the shared stash stack: save one under the agent
tag, and drop exactly that one later. Run it as
`python3 .agents/scripts/agent_stash.py [--root <checkout>] save|drop`.

The stash stack is one list shared by every worktree, so the git guard denies
a raw `git stash drop`: git drops only by position (`stash@{n}`), never by
commit hash, and a position names whatever entry sits there when the command
runs. This command resolves the entry by its commit hash, refuses any entry
not saved under the agent tag, and drops it by the position it holds at that
moment.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

# Every agent-saved entry's message starts with this; nothing else may be
# dropped by an agent.
AGENT_STASH_PREFIX = "agent/"
_MIN_HASH_LENGTH = 7


class AgentStashError(Exception):
    """The command refused; the message says why."""


class StashEntry(NamedTuple):
    commit: str
    position: str
    message: str


def _git(root: Path, *args: str) -> str:
    git_executable = shutil.which("git")
    if git_executable is None:
        raise AgentStashError("git is not on PATH")
    done = subprocess.run(
        [git_executable, *args], cwd=root, capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        raise AgentStashError(f"git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout


def stash_entries(root: Path) -> list[StashEntry]:
    listing = _git(root, "stash", "list", "--format=%H%x00%gd%x00%gs")
    return [StashEntry(*line.split("\0")) for line in listing.splitlines()]


def save(root: Path, tag: str) -> str:
    """Save the working tree's tracked changes as a stash entry tagged
    `agent/<tag>`, without touching the working tree, and return its commit."""
    message = f"{AGENT_STASH_PREFIX}{tag}"
    commit = _git(root, "stash", "create", message).strip()
    if not commit:
        raise AgentStashError("nothing to save: the working tree has no changes")
    _git(root, "stash", "store", "-m", message, commit)
    return commit


def drop(root: Path, commit: str) -> StashEntry:
    """Drop the one entry whose commit starts with `commit`, only when it was
    saved under the agent tag."""
    if len(commit) < _MIN_HASH_LENGTH:
        raise AgentStashError(
            f"give at least {_MIN_HASH_LENGTH} hex digits of the commit"
        )
    matches = [
        entry for entry in stash_entries(root) if entry.commit.startswith(commit)
    ]
    if len(matches) != 1:
        raise AgentStashError(
            f"{len(matches)} stash entries match {commit!r}; need exactly one"
        )
    entry = matches[0]
    if not entry.message.startswith(AGENT_STASH_PREFIX):
        raise AgentStashError(
            f"{entry.position} ({entry.message!r}) was not saved by an agent "
            f"(no {AGENT_STASH_PREFIX!r} tag); only a human drops it"
        )
    _git(root, "stash", "drop", entry.position)
    return entry


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="agent_stash")
    parser.add_argument("--root", type=Path, default=Path())
    commands = parser.add_subparsers(dest="command", required=True)
    save_command = commands.add_parser("save", help="save changes under the agent tag")
    save_command.add_argument("--tag", required=True)
    drop_command = commands.add_parser("drop", help="drop one agent-saved entry")
    drop_command.add_argument("commit")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "save":
            sys.stdout.write(f"{save(args.root, args.tag)}\n")
        else:
            entry = drop(args.root, args.commit)
            sys.stdout.write(f"dropped {entry.commit} ({entry.message})\n")
    except AgentStashError as refusal:
        sys.stderr.write(f"{refusal}\n")
        return 1
    return 0
