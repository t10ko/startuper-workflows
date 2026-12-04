"""Prove sequential ownership from immutable prepared path history."""

from __future__ import annotations

from itertools import combinations
from pathlib import Path

from agentic_workflows.implement_run.groups.models import Assignment
from agentic_workflows.implement_run.groups.source import checked_git
from agentic_workflows.implement_run.task_file import TaskFile, overlap, owned_paths


def prepared_history(
    tasks: TaskFile,
    members: list[Assignment],
    histories: dict[str, tuple[Assignment, ...]],
) -> tuple[dict[str, set[str]], set[Path]]:
    """Present authority is exclusive; past foreign authors need causal handoffs."""
    authored: dict[str, set[str]] = {member.task_id: set() for member in members}
    contributions: dict[str, list[Assignment]] = {}
    for task_id, versions in histories.items():
        for version in versions:
            if version.start is None or version.source is None:
                raise ValueError(f"{task_id} history owner: missing prepared pins")
            paths = set(
                checked_git(
                    tasks.root,
                    "diff",
                    "--name-only",
                    "-z",
                    version.start.revision,
                    version.source.revision,
                ).split("\0")
            )
            authored[task_id].update(path for path in paths if path)
            paths.update(
                checked_git(
                    tasks.root,
                    "log",
                    "--full-history",
                    "--format=",
                    "--name-only",
                    "-z",
                    f"{version.start.revision}..{version.source.revision}",
                ).split("\0")
            )
            paths.discard("")
            for path in paths:
                contributions.setdefault(path, []).append(version)

    cache: dict[tuple[str, str, str], bool] = {}

    def consumed(source: Assignment, later: Assignment, path: str) -> bool:
        if source.source is None or later.start is None:
            raise ValueError(f"{path} history owner: missing handoff pins")
        key = (source.source.revision, later.start.revision, path)
        if key not in cache:
            cache[key] = not checked_git(
                tasks.root,
                "--literal-pathspecs",
                "rev-list",
                "--full-history",
                key[0],
                f"^{key[1]}",
                "--",
                path,
            )
        return cache[key]

    current = {member.task_id: member for member in members}
    ownership = [
        (row.id, owned_paths(row.cells["Owns"])) for row in tasks.rows("Tasks")
    ]
    for path, authors in contributions.items():
        owners = [task_id for task_id, owns in ownership if overlap({path}, owns)]
        if len(owners) != 1 or owners[0] not in current:
            raise ValueError(
                f"{path} history owner: require one current candidate owner"
            )
        owner = current[owners[0]]
        for author in authors:
            if author.task_id != owner.task_id and not consumed(author, owner, path):
                raise ValueError(
                    f"{path} history owner: {owner.task_id} start has not consumed {author.task_id}"
                )
        for first, second in combinations(authors, 2):
            if first.task_id != second.task_id and not (
                consumed(first, second, path) or consumed(second, first, path)
            ):
                raise ValueError(
                    f"{path} history owner: unordered authors {first.task_id}, {second.task_id}"
                )
    return authored, {Path(path) for path in contributions}
