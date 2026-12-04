"""Validate ownership, dependency closure and unchanged profile limits before dispatch.

Forecast balance is advisory; exact source and publication prerequisites decide
readiness. Packet creation requires this same read-only plan validation.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from enum import StrEnum
from itertools import combinations
from pathlib import Path

from agentic_workflows.authored_source import is_unauthored
from agentic_workflows.implement_run.appendix_readers import (
    PartHRow,
    explicit_repo_path,
    parse_part_h,
    part_h_readers_by_ac,
)
from agentic_workflows.implement_run.entry import Entry, Goal, spec_goals
from agentic_workflows.implement_run.groups.plan import (
    graph_problems,
    provenance_problems,
)
from agentic_workflows.implement_run.importers import importers, python_files
from agentic_workflows.implement_run.spec_checks import criterion_ids, read_checks
from agentic_workflows.implement_run.task_file import (
    Row,
    TaskFile,
    consumed_symbols,
    deleted_paths,
    needed_tasks,
    overlap,
    owned_paths,
    repair_lines,
    repair_paths,
    tracked_files,
)
from agentic_workflows.sizing_profile import ProfileLimits, SizingProfile, limits
from agentic_workflows.worktree_capacity import CONFIG_PATH, resolve_config_path

# A builder's start-up cost in changed lines (measured from build-run logs).
START_COST_LINES = 265
# The advisory share of builder-slot time used to describe forecast balance.
MIN_SLOT_USE = 0.80
# What a task's whole packet may hold, in characters; a flash packet carries every
# owned file in full, so a flash build item's owned files must fit it.
PACKET_BUDGET_CHARS = 120_000

_FIRST_NUMBER = re.compile(r"\d[\d,]*")


class Kind(StrEnum):
    """The closed set a task row's Kind cell may hold."""

    CONTRACTS = "contracts"
    BUILD = "build"
    WIRING = "wiring"
    MERGE = "merge"


@dataclass(frozen=True)
class Task:
    """A Tasks row as the check reads it; `forecast` is None for a merge row
    and for a row whose Lines cell holds no number."""

    id: str
    kind: Kind
    paths: set[str]
    deleted: set[str]
    needs: set[str]
    forecast: int | None
    repair: int = 0
    repaired: set[str] = field(default_factory=set)
    cited: tuple[str, ...] = ()

    @property
    def lines(self) -> int:
        """The forecast as a number; a task without one is reported apart."""
        return self.forecast or 0


@dataclass(frozen=True)
class PlanReport:
    problems: list[str]
    text: str
    breakage: tuple[str, ...] = ()
    unowned_readers: tuple[str, ...] = ()

    @property
    def passed(self) -> bool:
        return not self.problems


def _parse(row: Row) -> Task:
    try:
        kind = Kind(row.cells["Kind"])
    except ValueError:
        kinds = ", ".join(Kind)
        raise ValueError(
            f"{row.id}: unknown Kind '{row.cells['Kind']}'; the kinds are {kinds}"
        ) from None
    owns = row.cells["Owns"]
    paths = owned_paths(owns)
    number = _FIRST_NUMBER.search(row.cells["Lines"])
    try:
        cited = tuple(criterion_ids(row.cells["Acceptance"]))
    except ValueError:
        cited = ()  # `_unresolved` names the cell
    return Task(
        id=row.id,
        kind=kind,
        paths=paths,
        deleted=deleted_paths(owns),
        needs=needed_tasks(row.cells["Needs"]),
        forecast=int(number.group().replace(",", "")) if number else None,
        repair=repair_lines(owns),
        repaired=repair_paths(owns),
        cited=cited,
    )


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def _percent(share: float) -> str:
    """Rounded down, so a share under the threshold never reads as equal to it."""
    return f"{math.floor(share * 100)}%"


def _lines(root: Path, paths: set[str]) -> int:
    """Newline bytes in the authored files the paths name, a folder through every
    file under it, each file once. A path that does not exist holds none, and a
    file in a directory this repository does not author (a bytecode cache,
    installed packages, build output) is skipped because a commit never
    deletes it."""
    files: set[Path] = set()
    for name in paths:
        target = root / name
        found = target.rglob("*") if target.is_dir() else [target]
        files.update(
            path
            for path in found
            if path.is_file() and not is_unauthored(path.relative_to(root))
        )
    return sum(path.read_bytes().count(b"\n") for path in files)


def _files(root: Path, paths: set[str]) -> set[Path]:
    """The files the paths name, a folder as the files git tracks in it; a path
    that is no folder counts as one file, created or deleted ones included."""
    files: set[Path] = set()
    for name in paths:
        if (root / name).is_dir():
            files.update(tracked_files(root, name))
        else:
            files.add(Path(name))
    return files


def _existing_sizes(root: Path, task: Task) -> dict[Path, int]:
    """Characters in each owned file that exists and is not deleted: the files
    a flash packet carries in full."""
    owned = _files(root, task.paths) - _files(root, task.deleted)
    return {
        path: len((root / path).read_text(encoding="utf-8", errors="replace"))
        for path in sorted(owned)
        if (root / path).is_file()
    }


def _shared(first: set[str], second: set[str]) -> list[str]:
    """What two tasks both claim: of each colliding pair, the narrower path."""
    return sorted(
        {max(a, b, key=len) for a in first for b in second if overlap({a}, {b})}
    )


def _duration(task: Task) -> int:
    return task.lines + START_COST_LINES


def _load(lane: list[Task]) -> int:
    return sum(_duration(task) for task in lane)


def _simulate(builds: list[Task], slots: int) -> list[list[Task]]:
    """Each build task, longest first, goes to the lane with the least work so
    far; `min` keeps the first of equals, so a tie goes to the lowest lane."""
    lanes: list[list[Task]] = [[] for _ in range(min(slots, len(builds)))]
    for task in sorted(builds, key=_duration, reverse=True):
        min(lanes, key=_load).append(task)
    return lanes


def _slot_use(lanes: list[list[Task]]) -> float:
    loads = [_load(lane) for lane in lanes]
    return sum(loads) / (len(loads) * max(loads))


def _unforecast(work: list[Task]) -> list[str]:
    return [
        f"{task.id} has no forecast: its Lines cell holds no number"
        for task in work
        if task.forecast is None
    ]


def _unresolved(tasks: TaskFile, root: Path) -> list[str]:
    """Every id a row's Acceptance cell cites names a spec in the header and
    has a `Check:` line there, so a merge never meets an id it cannot run."""
    texts = tasks.spec_texts(root)
    problems: list[str] = []
    for row in tasks.rows("Tasks"):
        try:
            read_checks(texts, criterion_ids(row.cells["Acceptance"]))
        except ValueError as error:
            problems.append(f"{row.id}: {error}")
    return problems


def _shared_files(work: list[Task]) -> list[str]:
    """One owner per file: no two tasks own paths that overlap."""
    return [
        f"{first.id} and {second.id} both own {', '.join(shared)}; a file has "
        "one owning task"
        for first, second in combinations(work, 2)
        if (shared := _shared(first.paths, second.paths))
    ]


def _consumes(rows: list[Row]) -> list[str]:
    """Every Consumes cell is `—` or a list of `<repo-relative path>::<dotted
    name>`; the cell is the one owner of what a task consumes."""
    problems: list[str] = []
    for row in rows:
        if "Consumes" not in row.cells:
            problems.append(
                f"{row.id} has no Consumes cell: the Tasks table has no Consumes column"
            )
            continue
        for entry in consumed_symbols(row.cells["Consumes"]):
            path, separator, name = entry.partition("::")
            if not separator or not path or not name:
                problems.append(
                    f"{row.id} consumes '{entry}', which is not "
                    "<repo-relative path>::<dotted name>"
                )
            elif Path(path).is_absolute():
                problems.append(
                    f"{row.id} consumes '{entry}', whose path is absolute; use a "
                    "repo-relative path"
                )
    return problems


def _owners(path: str, work: list[Task]) -> list[Task]:
    return [task for task in work if overlap({path}, task.paths)]


def _owner_label(path: str, work: list[Task]) -> str:
    owners = _owners(path, work)
    return f"owned by {owners[0].id}" if owners else "owned by no task"


def _goal_problems(
    goals: dict[str, Goal], work: list[Task], groups: dict[str, str]
) -> list[str]:
    """Every AC is cited by a task that owns what its goal needs: no other
    task owns its entry file, the citing task owns its `via` file and its
    fail-first test files. An entry file no task owns is fine."""
    problems: list[str] = []
    for qualified, goal in goals.items():
        citers = [task for task in work if qualified in task.cited]
        if len(citers) > 1:
            problems.append(
                f"{qualified}: duplicate acceptance owner; keep exactly one accountable assignment"
            )
        if not citers:
            problems.append(
                f"{qualified} is cited by no task; every AC of the run's specs "
                "needs a task whose Acceptance names it"
            )
        for task in citers:
            if isinstance(goal.entry, Entry):
                target, via = goal.entry.target, goal.entry.via
                others = [
                    o
                    for o in _owners(target.path, work)
                    if groups[o.id] != groups[task.id]
                ]
                if others:
                    problems.append(
                        f"{qualified}: its entry file {target.path} is owned by "
                        f"{others[0].id}, not by {task.id}, which cites it"
                    )
                if via and not any(
                    groups[owner.id] == groups[task.id]
                    for owner in _owners(via.path, work)
                ):
                    problems.append(
                        f"{qualified}: its via file {via.path} is "
                        f"{_owner_label(via.path, work)}; {task.id}, "
                        "which cites it, makes the connection and must own it"
                    )
            problems += [
                f"{qualified}: {task.id} cites it but does not own its fail-first "
                f"test file {test}"
                for test in sorted(goal.check.test_files)
                if not overlap({test}, task.paths)
            ]
    return problems


def _wiring(
    work: list[Task],
    goals: dict[str, Goal],
    part_h_by_ac: dict[str, set[str]],
) -> list[str]:
    """A wiring task only connects: deletes nothing, cites at least one AC,
    and owns only entry, `via`, Part H reader,
    fail-first test, and `(repair N)` seam files."""
    problems: list[str] = []
    for task in work:
        if task.kind is not Kind.WIRING:
            continue
        cited = [goals[q] for q in task.cited if q in goals]
        if not task.cited:
            problems.append(f"{task.id} is a wiring task and cites no AC")
        allowed = (
            {
                target.path
                for goal in cited
                if isinstance(goal.entry, Entry)
                for target in (goal.entry.target, goal.entry.via)
                if target
            }
            | {test for goal in cited for test in goal.check.test_files}
            | {path for q in task.cited for path in part_h_by_ac.get(q, ())}
            | task.repaired
        )
        problems += [
            f"{task.id} is a wiring task and owns {path} (delete); a deletion "
            "belongs to the build task that retires the code"
            for path in sorted(task.deleted)
        ]
        problems += [
            f"{task.id} is a wiring task and owns {path}, which is neither an "
            "entry, via, Part H reader, or fail-first test file of an AC it "
            "cites nor a (repair N) file"
            for path in sorted(task.paths - task.deleted - allowed)
        ]
    return problems


def _part_h_problems(
    rows: list[PartHRow],
    goals: dict[str, Goal],
    work: list[Task],
    root: Path,
) -> tuple[list[str], list[str]]:
    """Validate Appendix Part H (`### H. Value-reader list`) rows against the
    spec's ACs and the task table's file ownership."""
    cited_all = {ac for task in work for ac in task.cited}
    problems: list[str] = []
    advisory: list[str] = []
    for row in rows:
        if row.none_proving:
            continue
        for ac in row.proving_acs:
            if ac not in goals:
                problems.append(
                    f"spec {row.alias} Part H row '{row.changed_set}' names "
                    f"unknown Proving AC {ac}"
                )
            elif ac not in cited_all:
                problems.append(
                    f"spec {row.alias} Part H row '{row.changed_set}' names "
                    f"Proving AC {ac}, which no task cites"
                )
        ac_label = ", ".join(row.proving_acs)
        share_lower = row.share.lower()
        read_only_share = "unchanged" in share_lower or "read-only" in share_lower
        for path in row.reader_paths:
            if _owners(path, work):
                continue
            if (root / path).is_file():
                if not read_only_share:
                    advisory.append(
                        f"spec {row.alias} Part H reader {path} ({ac_label}): "
                        "owned by no task"
                    )
            elif explicit_repo_path(path, root):
                problems.append(
                    f"spec {row.alias} Part H reader {path} ({ac_label}) does "
                    "not exist yet and is owned by no task"
                )
    return problems, list(dict.fromkeys(advisory))


def _repairs(work: list[Task]) -> list[str]:
    return [
        f"{task.id} forecasts {task.forecast:,} lines, below the {task.repair:,} "
        "lines its (repair N) annotations set aside"
        for task in work
        if task.forecast is not None and task.forecast < task.repair
    ]


def _breakage(
    work: list[Task], root: Path, groups: dict[str, str]
) -> tuple[list[str], list[str]]:
    """The importers of every existing Python file a task owns. An importer of
    a deleted file must be repaired by that task; for any other owned file the
    importers outside the task's Owns are the breakage report."""
    held = {task.id: python_files(root, task.paths) for task in work}
    gone = {task.id: python_files(root, task.deleted) for task in work}
    removed = set().union(*gone.values())
    found = importers(root, set().union(*held.values()))
    problems: list[str] = []
    report: list[str] = []

    for task in work:
        for file in sorted(held[task.id]):
            if file in gone[task.id]:
                for user in sorted(found[file] - removed):
                    owners = _owners(user, work)
                    if not owners:
                        problems.append(
                            f"{user} imports {file}, which {task.id} deletes, and "
                            f"no task owns it; add `{user} (repair N)` to {task.id}'s Owns"
                        )
                    elif groups[owners[0].id] != groups[task.id]:
                        problems.append(
                            f"{user} ({_owner_label(user, work)}) imports {file}, which "
                            f"{task.id} deletes; assign the consumer to the same verification group"
                        )
                continue
            outside = sorted(u for u in found[file] if not overlap({u}, task.paths))
            if outside:
                users = ", ".join(
                    f"{user} ({_owner_label(user, work)})" for user in outside
                )
                report.append(
                    f"{task.id} changes {file}; importers outside its Owns: {users}"
                )
    return problems, report


def _packet_fits(work: list[Task], root: Path) -> list[str]:
    """A flash packet carries every existing owned file in full across
    contracts, build, and wiring tasks, so any item whose owned files together
    pass the packet budget cannot be packeted."""
    problems: list[str] = []
    for task in work:
        sizes = _existing_sizes(root, task)
        total = sum(sizes.values())
        if total > PACKET_BUDGET_CHARS:
            held = "; ".join(
                f"{path.as_posix()} {size:,}" for path, size in sizes.items()
            )
            problems.append(
                f"{task.id}'s existing owned files hold {total:,} characters, over "
                f"the {PACKET_BUDGET_CHARS:,}-character packet budget by "
                f"{total - PACKET_BUDGET_CHARS:,} ({held}); cut the item so its "
                "owned files fit"
            )
    return problems


def _deletions(
    work: list[Task], root: Path, removed: dict[str, int], profile: SizingProfile
) -> list[str]:
    """A deleted path exists, and the lines it removes are inside the forecast;
    under flash a deleted file's lines are in no figure, so only the first holds."""
    problems: list[str] = []
    for task in work:
        missing = sorted(path for path in task.deleted if not (root / path).exists())
        if missing:
            problems.append(
                f"{task.id} marks {', '.join(missing)} for deletion, but no such "
                "path exists in the checkout"
            )
        if (
            profile is not SizingProfile.FLASH
            and task.forecast is not None
            and task.forecast < removed[task.id]
        ):
            problems.append(
                f"{task.id} forecasts {task.forecast:,} lines but deletes "
                f"{removed[task.id]:,}; its forecast must cover the lines it deletes"
            )
    return problems


def _small_plan(work: list[Task], total: int, band: ProfileLimits) -> list[str]:
    """A plan whose forecasts total under the floor is one build task."""
    if len(work) == 1 and work[0].kind is Kind.BUILD:
        return []
    held = ", ".join(f"{task.id} {task.kind}" for task in work) or "none"
    return [
        f"the plan forecasts {total:,} lines in all, under the {band.build_floor:,}-line "
        f"floor, so it must be one build task; it has {_count(len(work), 'task')} "
        f"({held})"
    ]


def _side_tasks(work: list[Task], band: ProfileLimits) -> list[str]:
    """At most one contracts task, which needs nothing, and one wiring task,
    each small enough that it cannot hide build work."""
    problems: list[str] = []
    for kind in (Kind.CONTRACTS, Kind.WIRING):
        side = [task for task in work if task.kind is kind]
        if len(side) > 1:
            ids = ", ".join(task.id for task in side)
            problems.append(
                f"the plan has {len(side)} {kind} tasks ({ids}); at most one"
            )
        problems.extend(
            f"{task.id} is a {kind} task forecasting {task.lines:,} lines; a {kind} "
            f"task holds at most {band.side_ceiling:,}, so it cannot hide build work"
            for task in side
            if task.lines > band.side_ceiling
        )
    return problems


def _settings(slots: int, band: ProfileLimits, config_label: str) -> list[str]:
    ceiling = (
        []
        if band.build_ceiling is None
        else [f"Build task ceiling: {band.build_ceiling:,} forecast lines"]
    )
    return [
        f"Build task floor: {band.build_floor:,} forecast lines (sizing_profile.build_floor)",
        *ceiling,
        f"Contracts or wiring task ceiling: {band.side_ceiling:,} forecast lines "
        "(sizing_profile.side_ceiling)",
        f"Builder start-up cost: {START_COST_LINES} lines per task (START_COST_LINES)",
        f"Forecast balance reference: {_percent(MIN_SLOT_USE)} (advisory only)",
        f"Builder slots: {slots}, read from {config_label}",
    ]


def _task_line(task: Task, held: int, removed: int, profile: SizingProfile) -> str:
    forecast = (
        "no forecast" if task.forecast is None else f"forecast {task.lines:,} lines"
    )
    needs = ", ".join(sorted(task.needs)) or "none"
    if profile is SizingProfile.FLASH:
        return (
            f"{task.id} {task.kind}: {forecast}; its files hold {held:,} lines "
            f"today, deleted files not counted; it deletes "
            f"{_count(len(task.deleted), 'path')}; needs {needs}"
        )
    return (
        f"{task.id} {task.kind}: {forecast}; its files hold {held:,} lines today; "
        f"it deletes {removed:,} lines; needs {needs}"
    )


def _file_counts(work: list[Task], root: Path, band: ProfileLimits) -> list[str]:
    """Each build item's owned-file count against the file target. A cut-time
    measurement: an item over it is marked, never a problem."""
    if band.target_files is None:
        return []
    low, high = band.target_files
    lines: list[str] = []
    for task in work:
        if task.kind is not Kind.BUILD:
            continue
        count = len(_files(root, task.paths))
        mark = "; over target" if count > high else ""
        lines.append(
            f"{task.id} owns {_count(count, 'file')} (target {low} to {high}){mark}"
        )
    return lines


def _lane_lines(lanes: list[list[Task]]) -> list[str]:
    if not lanes:
        return []
    rows = [
        f"lane {number}: {', '.join(task.id for task in lane)} — {_load(lane):,} lines"
        for number, lane in enumerate(lanes, 1)
    ]
    return [
        *rows,
        f"Slot use: {_percent(_slot_use(lanes))} of the builder-slot time; a lane "
        f"counts each task's forecast plus {START_COST_LINES} start-up lines",
    ]


def check_plan(tasks: TaskFile, root: Path, slots: int) -> PlanReport:
    """Check the Tasks table against the run's sizing profile. `root` is the
    checkout the deleted paths are counted in; merge rows are skipped by every
    rule."""
    profile = tasks.profile()
    state = tasks.workflow()
    groups = {task.task_id: task.group_id for task in state.assignments}
    band = limits(profile)
    flash = profile is SizingProfile.FLASH
    work = [
        task for task in map(_parse, tasks.rows("Tasks")) if task.kind is not Kind.MERGE
    ]
    removed = {task.id: _lines(root, task.deleted) for task in work}
    spec_texts = tasks.spec_texts(root)
    goals, entry_problems = spec_goals(spec_texts)
    part_h_rows, part_h_parse_problems = parse_part_h(spec_texts)
    part_h_problems, unowned_readers = _part_h_problems(part_h_rows, goals, work, root)
    breaking, breakage = _breakage(work, root, groups)
    problems = [
        *_unforecast(work),
        *_consumes(tasks.rows("Tasks")),
        *_unresolved(tasks, root),
        *entry_problems,
        *part_h_parse_problems,
        *_goal_problems(goals, work, groups),
        *_wiring(work, goals, part_h_readers_by_ac(part_h_rows)),
        *graph_problems(state),
        *provenance_problems(tasks),
        *part_h_problems,
        *_repairs(work),
        *breaking,
        *_shared_files(work),
        *_deletions(work, root, removed, profile),
        *(_packet_fits(work, root) if band.full_owned_bodies else []),
    ]
    resolved_cfg = resolve_config_path(root)
    try:
        config_label = resolved_cfg.relative_to(root).as_posix()
    except ValueError:
        config_label = CONFIG_PATH.as_posix()
    report = [
        *_settings(slots, band, config_label),
        *(
            _task_line(
                task,
                _lines(root, task.paths - task.deleted if flash else task.paths),
                removed[task.id],
                profile,
            )
            for task in work
        ),
        *_file_counts(work, root, band),
        *(
            ["Breakage (importers outside the task's Owns):", *breakage]
            if breakage
            else []
        ),
        *(
            [
                "Unowned Part H readers (verify read-only compatibility via proving AC):",
                *unowned_readers,
            ]
            if unowned_readers
            else []
        ),
    ]
    total = sum(task.lines for task in work)
    if total < band.build_floor:
        problems += _small_plan(work, total, band)
        report.append(
            f"Small plan ({total:,} lines, under {band.build_floor:,}): one build "
            "task is expected, and no lane check runs"
        )
    else:
        problems += _side_tasks(work, band)
        problems += [
            f"{task.id} is a build task forecasting {task.lines:,} lines, under the {band.build_floor:,}-line floor"
            for task in work
            if task.kind is Kind.BUILD and task.lines < band.build_floor
        ]
        problems += [
            f"{task.id} is a build task forecasting {task.lines:,} lines, above the {band.build_ceiling:,}-line ceiling"
            for task in work
            if task.kind is Kind.BUILD
            and band.build_ceiling is not None
            and task.lines > band.build_ceiling
        ]
        report += [
            *_lane_lines(
                _simulate([task for task in work if task.kind is Kind.BUILD], slots)
            ),
            "Forecast balance is advisory; only available prerequisites and free slots govern dispatch",
        ]
    report += [f"- {problem}" for problem in problems]
    verdict = (
        "Plan check: passed"
        if not problems
        else f"Plan check: failed — {_count(len(problems), 'problem')}"
    )
    return PlanReport(
        problems=problems,
        text="\n".join([*report, verdict]),
        breakage=tuple(breakage),
        unowned_readers=tuple(unowned_readers),
    )
