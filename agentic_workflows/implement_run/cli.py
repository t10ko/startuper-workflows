"""The /implement lead's bookkeeping command line: admit a group of specs
(`admit`), merge a finished task, report what is ready, record a finding,
check the task table's plan (`plan-check`), write a builder's code packet
only for a plan that passes (`packet`), and prepare a wave of ready tasks in
one call (`wave-prep`: a lease, a packet and a brief skeleton per task, or
none of them). Run it from the main checkout as
`python3 .agents/scripts/implement_run.py [--root <checkout>] <command>`.
"""

from __future__ import annotations

import argparse
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Protocol

from agentic_workflows.code_packet.cli import render_packet
from agentic_workflows.code_packet.packet import Section
from agentic_workflows.code_packet.spec_quotes import cited_sections
from agentic_workflows.implement_run.admission import Refusal, admit, check_entries
from agentic_workflows.implement_run.groups.commands import COMMANDS as GROUP_COMMANDS
from agentic_workflows.implement_run.groups.commands import (
    configure as configure_group_commands,
)
from agentic_workflows.implement_run.groups.commands import dispatch as dispatch_group
from agentic_workflows.implement_run.groups.commands import progress as group_progress
from agentic_workflows.implement_run.groups.source import assignment
from agentic_workflows.implement_run.lean_progress import (
    configure_lean_progress,
    render_lean_progress,
)
from agentic_workflows.implement_run.mark_built import mark_built
from agentic_workflows.implement_run.merge import (
    Leases,
    ReleaseError,
    merge_task,
    run_git,
    say,
)
from agentic_workflows.implement_run.plan_check import (
    PACKET_BUDGET_CHARS,
    PlanReport,
    check_plan,
)
from agentic_workflows.implement_run.spec_checks import criterion_ids
from agentic_workflows.implement_run.task_file import (
    Row,
    TaskFile,
    consumed_symbols,
    deleted_paths,
    needed_tasks,
    overlap,
    owned_paths,
    ready_tasks,
    tracked_files,
)
from agentic_workflows.implement_run.wave_prep import WaveLeases, prepare_wave
from agentic_workflows.project_config import default_quick_check_command
from agentic_workflows.sizing_profile import limits
from agentic_workflows.worktree_capacity import (
    load_max_concurrent_worktrees,
    resolve_config_path,
)

_FINDING_ID = re.compile(r"F-(\d+)")


class LeaseCall(Protocol):
    """Runs one `.agents/scripts/worktree_acquire.py` command from the main checkout."""

    def __call__(
        self, root: Path, args: list[str]
    ) -> subprocess.CompletedProcess[str]: ...


def run_lease_script(root: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, ".agents/scripts/worktree_acquire.py", *args],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )


class ScriptLeases:
    """`.agents/scripts/worktree_acquire.py`, the one legal way to lease or free a
    worktree. `call` runs that script; tests give one that runs it in-process."""

    def __init__(self, root: Path, call: LeaseCall = run_lease_script) -> None:
        self.root = root
        self._run = call

    def _call(self, *args: str) -> subprocess.CompletedProcess[str]:
        return self._run(self.root, list(args))

    def release(self, name: str, run_branch: str) -> None:
        result = self._call("release", "--name", name, "--run", run_branch)
        if result.returncode != 0:
            raise ReleaseError(result.stderr.strip())

    def slots(self, run_branch: str) -> str:
        result = self._call("status", "--run", run_branch)
        lines = (result.stdout or result.stderr).splitlines()
        return lines[0] if lines else f"worktree status exited {result.returncode}"

    def status(self, run_branch: str) -> str:
        result = self._call("status", "--run", run_branch)
        if result.returncode != 0:
            raise ValueError(f"worktree status failed: {result.stderr.strip()}")
        return result.stdout

    def acquire(self, name: str, branch: str, run_branch: str) -> str | None:
        result = self._call(
            "acquire", "--name", name, "--branch", branch, "--run", run_branch
        )
        if result.returncode == 0:
            return None
        return result.stderr.strip() or "worktree acquire failed"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="implement_run")
    parser.add_argument("--root", type=Path, default=Path())
    commands = parser.add_subparsers(dest="command", required=True)

    admit_parser = commands.add_parser(
        "admit", help="name the run for one to three approved specs, or refuse"
    )
    admit_parser.add_argument(
        "--spec",
        type=Path,
        action="append",
        required=True,
        help="a spec path; repeat it once per spec",
    )
    admit_parser.add_argument(
        "--check-only",
        action="store_true",
        help="check only each spec's `Entry:` grammar, so a draft can be checked",
    )

    merge = commands.add_parser("merge", help="merge a finished task and record it")
    merge.add_argument("--run", required=True)
    merge.add_argument("--task", required=True)

    status = commands.add_parser(
        "status", help="phase, ready and building tasks, slots"
    )
    status.add_argument("--run", required=True)
    status.add_argument("--json", dest="json_output", action="store_true")
    configure_group_commands(commands.add_parser)

    finding = commands.add_parser("finding", help="the run's Findings table")
    actions = finding.add_subparsers(dest="action", required=True)
    add = actions.add_parser("add", help="record one open finding")
    for field in ("run", "source", "where", "note"):
        add.add_argument(f"--{field}", required=True)

    plan_check = commands.add_parser(
        "plan-check", help="refuse a task table with small or chained build tasks"
    )
    plan_check.add_argument("--run", required=True)

    packet = commands.add_parser(
        "packet", help="write a task's code packet, once the plan passes the check"
    )
    packet.add_argument("--run", required=True)
    packet.add_argument("--task", required=True)
    packet.add_argument("--worktree", type=Path, required=True)
    packet.add_argument(
        "--symbol",
        action="append",
        default=[],
        help="a function to include in full: path/to/file.py::name",
    )
    packet.add_argument("--out", type=Path, required=True)

    wave_prep = commands.add_parser(
        "wave-prep",
        help="lease a worktree, write the packet, and stamp the brief of each "
        "ready task, or change nothing",
    )
    wave_prep.add_argument("--run", required=True)
    wave_prep.add_argument("--task", action="append", required=True)

    mark_built_parser = commands.add_parser(
        "mark-built",
        help="mark landed specs Built and update realized decision notes",
    )
    mark_built_parser.add_argument("--run", required=True)
    mark_built_parser.add_argument(
        "--spec",
        action="append",
        default=[],
        type=Path,
        help="an approved spec path for a lean run without tasks.md; repeat once per spec",
    )
    mark_built_parser.add_argument(
        "--unbuilt-spec",
        action="append",
        default=[],
        type=Path,
        help="a spec path left partly unbuilt by a carried finding; repeat once per spec",
    )
    mark_built_parser.add_argument(
        "--no-commit",
        action="store_true",
        help="write files without creating a git commit",
    )
    configure_lean_progress(
        commands.add_parser(
            "lean-progress",
            help="render a stateless progress-report bar for /lean or /implement --lean",
        )
    )
    return parser


def _admit(root: Path, specs: list[Path], *, check_only: bool) -> int:
    try:
        if check_only:
            check_entries(root, specs)
            say("Entries: ok")
        else:
            admission = admit(root, specs)
            say(f"Slug: {admission.slug}", admission.header)
    except Refusal as refusal:
        sys.stderr.write(f"implement_run: {refusal}\n")
        return 1
    return 0


def _status(root: Path, run: str, leases: Leases, *, json_output: bool = False) -> int:
    tasks = TaskFile(root, run)
    tasks.profile()
    if json_output:
        say(group_progress(tasks))
        return 0
    rows = tasks.rows("Tasks")
    ready = [row.id for row in ready_tasks(rows)]
    building = [row.id for row in rows if row.status == "building"]
    say(
        f"Phase: {tasks.field('Phase')}",
        f"Ready: {', '.join(ready) or 'none'}",
        f"Building: {', '.join(building) or 'none'}",
        f"Slots: {leases.slots(f'plan/{run}')}",
        *(
            f"{row.id}: {row.status}; {row.cells['Wait']}"
            for row in rows
            if row.status in ("waiting", "blocked", "source-prepared")
        ),
    )
    return 0


def _add_finding(root: Path, args: argparse.Namespace) -> int:
    values: list[str] = [args.source, args.where, args.note]
    if any("|" in value or "\n" in value for value in values):
        sys.stderr.write(
            "a finding's source, where and note cannot hold '|' or a line break\n"
        )
        return 2
    tasks = TaskFile(root, args.run)
    taken = [
        int(match.group(1))
        for row in tasks.rows("Findings")
        if (match := _FINDING_ID.fullmatch(row.id))
    ]
    finding_id = f"F-{max(taken, default=0) + 1:02d}"
    source, where, note = values
    tasks.append(
        "Findings",
        {
            "ID": finding_id,
            "Source": source,
            "Where": where,
            "Ending": "open",
            "Batch or note": note,
        },
    )
    tasks.save()
    say(finding_id)
    return 0


def _check(root: Path, tasks: TaskFile) -> PlanReport:
    slots = load_max_concurrent_worktrees(resolve_config_path(root))
    return check_plan(tasks, root, slots)


def _plan_check(root: Path, run: str) -> int:
    tasks = TaskFile(root, run)
    report = _check(root, tasks)
    say(report.text)
    fresh_breakage = [line for line in report.breakage if not tasks.logged(line)]
    fresh_readers = [line for line in report.unowned_readers if not tasks.logged(line)]
    for line in fresh_breakage:
        tasks.log(f"plan-check breakage: {line}")
    for line in fresh_readers:
        tasks.log(f"plan-check part-h: {line}")
    if fresh_breakage or fresh_readers:
        tasks.save()
    return 0 if report.passed else 1


def _owned_files(worktree: Path, owns: str, *, without_deleted: bool) -> list[Path]:
    """The files a task owns: a folder as the files git tracks in it, any other
    path as it is, so a file the task will create shows up as a new file. A file
    the task deletes is left out when `without_deleted`."""
    names = owned_paths(owns) - (deleted_paths(owns) if without_deleted else set())
    files: list[Path] = []
    for name in sorted(names):
        if (worktree / name).is_dir():
            files.extend(tracked_files(worktree, name))
        else:
            files.append(Path(name))
    return list(dict.fromkeys(files))


def _packet_command(
    root: Path, run: str, task: str, worktree: Path, symbols: list[str]
) -> str:
    """This packet command without `--out`, for the packet's reader to run again."""
    words = ["python3", ".agents/scripts/implement_run.py"]
    if root != Path():
        words += ["--root", root.as_posix()]
    words += ["packet", "--run", run, "--task", task]
    words += ["--worktree", worktree.as_posix()]
    for symbol in symbols:
        words += ["--symbol", symbol]
    return shlex.join(words)


def _spec_quotes(root: Path, tasks: TaskFile, acceptance: str) -> list[Section]:
    """What the task's acceptance lines rest on, each id read in its own spec."""
    cited: dict[str, list[str]] = {}
    for qualified in criterion_ids(acceptance):
        alias, _, criterion = qualified.partition(":")
        cited.setdefault(alias, []).append(criterion)
    specs = tasks.specs()
    texts = tasks.spec_texts(root)
    return [
        quote
        for alias, criteria in cited.items()
        for quote in cited_sections(specs[alias], alias, texts[alias], criteria)
    ]


class PlanRefused(ValueError):
    """The plan check failed, so no packet is written; carries its report."""


def _over_budget(worktree: Path, files: list[Path], task_id: str, size: int) -> str:
    sizes = "; ".join(
        f"{path.as_posix()} "
        f"{len((worktree / path).read_text(encoding='utf-8', errors='replace')):,}"
        for path in files
        if (worktree / path).is_file()
    )
    return (
        f"{task_id}'s flash packet holds {size:,} characters, over the "
        f"{PACKET_BUDGET_CHARS:,}-character budget by "
        f"{size - PACKET_BUDGET_CHARS:,}; owned files: {sizes}; cut the item so "
        "its packet fits"
    )


def _changed_since_base(worktree: Path, base: str) -> set[str]:
    """Repo-relative files added or modified in `worktree` since `base`."""
    if (
        not base
        or run_git(worktree, "rev-parse", "--verify", f"{base}^{{commit}}").returncode
        != 0
    ):
        return set()
    diff = run_git(worktree, "diff", "--name-only", "-z", base, "HEAD")
    if diff.returncode != 0:
        return set()
    return {name for name in diff.stdout.split("\0") if name}


def _split_consumes(
    worktree: Path,
    tasks: TaskFile,
    row: Row,
    consumes: list[str],
    files: list[Path],
    *,
    whole: bool,
) -> tuple[list[str], list[str]]:
    """Under `whole` (`Profile: flash`), promote `Consumes` symbols whose files
    belong to an upstream `Needs` task and changed since `Base:` to full symbol
    sections while keeping pre-existing repository `Consumes` entries as compact
    signatures."""
    if not whole:
        return consumes, []
    needs = needed_tasks(row.cells["Needs"])
    if not needs:
        return consumes, []
    upstream_owned: set[str] = set()
    for other in tasks.rows("Tasks"):
        if other.id in needs:
            upstream_owned |= owned_paths(other.cells["Owns"])
    in_run = _changed_since_base(worktree, tasks.field("Base"))
    owned = {path.as_posix() for path in files}
    full = [
        entry
        for entry in consumes
        if (path := entry.partition("::")[0]) in in_run
        and overlap({path}, upstream_owned)
        and path not in owned
    ]
    signatures = [entry for entry in consumes if entry not in full]
    return signatures, full


def _write_packet(
    root: Path, run: str, task: str, worktree: Path, symbols: list[str], out: Path
) -> str:
    """Write the task's packet; the summary line. A flash packet carries every
    existing owned file in full and fails, never drops text, when it passes the
    budget; a claude packet is cut to the budget."""
    tasks = TaskFile(root, run)
    row = tasks.task(task)
    report = _check(root, tasks)
    if not report.passed:
        raise PlanRefused(report.text)
    whole = limits(tasks.profile()).full_owned_bodies
    files = _owned_files(worktree, row.cells["Owns"], without_deleted=whole)
    sig_consumes, full_consumes = _split_consumes(
        worktree,
        tasks,
        row,
        consumed_symbols(row.cells["Consumes"]),
        files,
        whole=whole,
    )
    text, written, left_out = render_packet(
        root=worktree,
        symbols=symbols,
        files=files,
        diff=None,
        scope=[],
        max_chars=sys.maxsize if whole else PACKET_BUDGET_CHARS,
        command=_packet_command(root, run, task, worktree, symbols),
        quotes=_spec_quotes(root, tasks, row.cells["Acceptance"]),
        consumes=sig_consumes,
        whole_files=whole,
        full_consumes=full_consumes,
    )
    stamp = f"Plan check: passed — {tasks.path.relative_to(root).as_posix()} {row.id}"
    member = assignment(tasks.workflow(), row.id)
    pins = member.start.to_json() if member.start else "unstarted"
    outcomes = member.source.checks.to_json() if member.source else "unavailable"
    content = (
        f"{stamp}\nGroup: {member.group_id}\n"
        f"Exact start/source pins: {pins}\nLocal outcomes: {outcomes}\n\n{text}"
    )
    if whole and len(content) > PACKET_BUDGET_CHARS:
        raise ValueError(_over_budget(worktree, files, row.id, len(content)))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(content, encoding="utf-8")
    return (
        f"{out.as_posix()}: {len(content)} chars, {written} sections, "
        f"{left_out} left out"
    )


def _packet(root: Path, args: argparse.Namespace) -> int:
    try:
        summary = _write_packet(
            root, args.run, args.task, args.worktree, args.symbol, args.out
        )
    except PlanRefused as refused:
        sys.stderr.write(f"{refused}\n")
        return 1
    say(summary)
    return 0


def _wave_prep(root: Path, args: argparse.Namespace, leases: WaveLeases) -> int:
    def write_packet(task_id: str, worktree: Path, out: Path) -> None:
        _write_packet(root, args.run, task_id, worktree, [], out)

    result = prepare_wave(
        root, args.run, args.task, leases=leases, write_packet=write_packet
    )
    say(*result.lines)
    return 1 if result.refused else 0


def _dispatch(
    args: argparse.Namespace, leases: WaveLeases, lint_command: tuple[str, ...]
) -> int:
    root: Path = args.root
    try:
        if args.command == "admit":
            return _admit(root, args.spec, check_only=args.check_only)
        if args.command == "merge":
            return merge_task(
                root, args.run, args.task, leases=leases, lint_command=lint_command
            )
        if args.command == "status":
            return _status(root, args.run, leases, json_output=args.json_output)
        if args.command in GROUP_COMMANDS:
            say(dispatch_group(args, leases, lint_command))
            return 0
        if args.command == "plan-check":
            return _plan_check(root, args.run)
        if args.command == "wave-prep":
            return _wave_prep(root, args, leases)
        if args.command == "packet":
            return _packet(root, args)
        if args.command == "mark-built":
            result = mark_built(
                root,
                run_slug=args.run,
                specs=args.spec,
                unbuilt_specs=args.unbuilt_spec,
                no_commit=args.no_commit,
            )
            say(
                f"Specs: {', '.join(result.updated_specs) or 'none'}",
                f"Notes: {', '.join(result.updated_notes) or 'none'}",
                f"Committed: {'yes' if result.committed else 'no'}",
            )
            return 0
        if args.command == "lean-progress":
            say(
                render_lean_progress(
                    root,
                    done=args.done,
                    total=args.total,
                    checks_passing=args.checks_passing,
                    checks_total=args.checks_total,
                    manual_acs=args.manual_acs,
                    specs=tuple(args.spec),
                    findings=args.findings,
                    phase=args.phase,
                    finished=args.finished,
                    blockers=args.blockers,
                    next_milestone=args.next_milestone,
                )
            )
            return 0
        return _add_finding(root, args)
    except (ValueError, OSError, ReleaseError) as error:
        sys.stderr.write(f"implement_run: {error}\n")
        return 2


def run(argv: list[str], *, leases: WaveLeases, lint_command: tuple[str, ...]) -> int:
    return _dispatch(build_parser().parse_args(argv), leases, lint_command)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    lint_cmd = default_quick_check_command(args.root) or ()
    return _dispatch(args, ScriptLeases(args.root), lint_cmd)
