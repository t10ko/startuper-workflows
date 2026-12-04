"""The public command adapter projects one canonical dependency-aware engine."""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from agentic_workflows.implement_run.groups.candidate import check, publish
from agentic_workflows.implement_run.groups.plan import replan
from agentic_workflows.implement_run.groups.recovery import reconcile
from agentic_workflows.implement_run.groups.source import park, prepare_source
from agentic_workflows.implement_run.plan_check import check_plan
from agentic_workflows.implement_run.spec_checks import criterion_ids
from agentic_workflows.implement_run.task_file import TaskFile
from agentic_workflows.worktree_capacity import (
    load_max_concurrent_worktrees,
    resolve_config_path,
)

if TYPE_CHECKING:
    from agentic_workflows.implement_run.wave_prep import WaveLeases

COMMANDS = (
    "source-prepare",
    "park",
    "check",
    "publish",
    "reconcile",
    "replan",
)


def configure(make_parser: Callable[[str], argparse.ArgumentParser]) -> None:
    for command in ("source-prepare", "park"):
        operation = make_parser(command)
        operation.add_argument("--run", required=True)
        operation.add_argument("--task", required=True)
    for command in ("check", "publish", "reconcile"):
        operation = make_parser(command)
        operation.add_argument("--run", required=True)
        operation.add_argument("--group", required=True)
    operation = make_parser("replan")
    operation.add_argument("--run", required=True)
    operation.add_argument("--state", required=True, type=Path)


def dispatch(
    args: argparse.Namespace, leases: WaveLeases, lint_command: tuple[str, ...]
) -> str:
    root: Path = args.root
    if args.command == "source-prepare":
        return prepare_source(root, args.run, args.task)
    if args.command == "park":
        return park(root, args.run, args.task, leases)
    if args.command == "check":
        return check(root, args.run, args.group, lint_command)
    if args.command == "publish":
        return publish(root, args.run, args.group, leases, lint_command)
    if args.command == "reconcile":
        return reconcile(root, args.run, args.group, leases)

    def validate(tasks: TaskFile) -> None:
        report = check_plan(
            tasks, root, load_max_concurrent_worktrees(resolve_config_path(root))
        )
        if not report.passed:
            raise ValueError(
                f"plan owner: replacement closure refused\n{report.text}\nRepair named ownership/check gaps"
            )

    return replan(root, args.run, args.state, validate)


def progress(tasks: TaskFile) -> str:
    rows = tasks.rows("Tasks")
    members = {member.task_id: member for member in tasks.workflow().assignments}
    states = ("waiting", "ready", "building", "source-prepared", "blocked", "merged")
    counts = {status: sum(row.status == status for row in rows) for status in states}
    acceptance = ", ".join(row.cells["Acceptance"] for row in rows)
    assigned = set(criterion_ids(acceptance))
    statuses = dict(
        re.findall(r"(?<![\w:])([a-z][a-z0-9_-]*:AC-\d+) (pass|manual)\b", acceptance)
    )
    manual = {
        criterion for criterion in assigned if statuses.get(criterion) == "manual"
    }
    passing = {criterion for criterion in assigned if statuses.get(criterion) == "pass"}
    total = assigned - manual
    by_spec = {}
    for alias in tasks.specs():
        by_spec[alias] = {
            "passing": sum(
                criterion.partition(":")[0] == alias for criterion in passing
            ),
            "total": sum(criterion.partition(":")[0] == alias for criterion in total),
            "manual": sum(criterion.partition(":")[0] == alias for criterion in manual),
        }
    return json.dumps(
        {
            "phase": tasks.field("Phase"),
            "tasks": len(rows),
            "counts": counts,
            "passing": len(passing),
            "total": len(total),
            "manual": len(manual),
            "per_spec": by_spec,
            "open_findings": sum(
                row.cells["Ending"] == "open" for row in tasks.rows("Findings")
            ),
            "assignments": [
                {
                    "task": row.id,
                    "group": members[row.id].group_id,
                    "status": row.status,
                    "reason": row.cells["Wait"],
                    "start": (
                        members[row.id].start.to_dict()
                        if members[row.id].start is not None
                        else None
                    ),
                    "source": (
                        members[row.id].source.to_dict()
                        if members[row.id].source is not None
                        else None
                    ),
                    "prerequisites": [n.to_dict() for n in members[row.id].needs],
                }
                for row in rows
            ],
        },
        sort_keys=True,
    )
