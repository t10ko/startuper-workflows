"""The run record's command line: `/implement` creates a run's record, then
writes each recorded SHA, the pull request's URL, and the final status into
it. The push guard reads this record from the main checkout, so the default
root is the main checkout of wherever the command runs. Run it as
`python3 .agents/scripts/plan_run_record.py [--root <checkout>] <command>`.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from agentic_workflows.git_checkout_resolution import main_checkout_root
from agentic_workflows.plan_run_state import (
    PlanRunState,
    PlanRunStateUpdate,
    RunStatus,
    parse_plan_run_state,
    record_path_for_branch,
    update_plan_run_state,
    write_plan_run_state,
)

_STATUSES: tuple[RunStatus, ...] = ("InProgress", "Finished")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="plan_run_record")
    parser.add_argument("--root", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)

    create = commands.add_parser("create", help="write a new in-progress record")
    create.add_argument("--branch", required=True)
    create.add_argument("--worktree", required=True)

    update = commands.add_parser("set", help="change named fields of a record")
    update.add_argument("--branch", required=True)
    update.add_argument("--status", choices=_STATUSES)
    update.add_argument("--verify-sha")
    update.add_argument("--secret-scan-sha")
    update.add_argument("--pr-url")
    update.add_argument("--outcome")

    show = commands.add_parser("show", help="print a record")
    show.add_argument("--branch", required=True)
    return parser


def _create(path: Path, branch: str, worktree: str) -> int:
    if path.exists():
        sys.stderr.write(f"{path.as_posix()} already exists; a resume reuses it\n")
        return 1
    path.parent.mkdir(parents=True, exist_ok=True)
    state = PlanRunState(
        status="InProgress",
        branch=branch,
        integration_worktree=worktree,
        verify_status_sha="",
        secret_scan_clean_sha="",
        pr_url="",
        terminal_outcome="",
    )
    write_plan_run_state(path, state)
    sys.stdout.write(f"{path.as_posix()}\n")
    return 0


def _set(path: Path, args: argparse.Namespace) -> int:
    if not path.is_file():
        sys.stderr.write(f"{path.as_posix()} does not exist; create it first\n")
        return 1
    updates = PlanRunStateUpdate()
    if args.status is not None:
        updates["status"] = args.status
    if args.verify_sha is not None:
        updates["verify_status_sha"] = args.verify_sha
    if args.secret_scan_sha is not None:
        updates["secret_scan_clean_sha"] = args.secret_scan_sha
    if args.pr_url is not None:
        updates["pr_url"] = args.pr_url
    if args.outcome is not None:
        updates["terminal_outcome"] = args.outcome
    update_plan_run_state(path, **updates)
    return _show(path)


def _show(path: Path) -> int:
    if not path.is_file():
        sys.stderr.write(f"{path.as_posix()} does not exist\n")
        return 1
    text = path.read_text(encoding="utf-8")
    if parse_plan_run_state(text) is None:
        sys.stderr.write(f"{path.as_posix()} does not parse as a run record\n")
        return 1
    sys.stdout.write(text)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = args.root if args.root is not None else main_checkout_root(Path.cwd())
    if root is None:
        sys.stderr.write("could not find the main checkout; pass --root\n")
        return 2
    path = root / record_path_for_branch(args.branch)
    if args.command == "create":
        return _create(path, args.branch, args.worktree)
    if args.command == "set":
        return _set(path, args)
    return _show(path)
