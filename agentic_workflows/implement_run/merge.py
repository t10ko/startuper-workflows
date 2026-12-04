"""The singleton command is an adapter onto complete verified-group publication."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Protocol

from agentic_workflows.implement_run.groups.candidate import publish
from agentic_workflows.implement_run.groups.source import (
    WORKTREES,
    ReleaseError,
    assignment,
    prepare_source,
)
from agentic_workflows.implement_run.groups.source import git as run_git
from agentic_workflows.implement_run.task_file import TaskFile

__all__ = ["WORKTREES", "Leases", "ReleaseError", "merge_task", "run_git", "say"]


class Leases(Protocol):
    def release(self, name: str, run_branch: str) -> None: ...

    def slots(self, run_branch: str) -> str: ...


def say(*lines: str) -> None:
    sys.stdout.write("".join(f"{line}\n" for line in lines))


def merge_task(
    root: Path, run: str, task_id: str, *, leases: Leases, lint_command: tuple[str, ...]
) -> int:
    """The existing singleton command uses the same verified-group publication."""
    tasks = TaskFile(root, run)
    member = assignment(tasks.workflow(), task_id)
    if tasks.task(task_id).status != "merged" and member.source is None:
        say(prepare_source(root, run, task_id))
    say(publish(root, run, member.group_id, leases, lint_command))
    return 0
