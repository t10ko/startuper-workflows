"""Assignment metadata and canonical workflow evidence share one atomic owner."""

from __future__ import annotations

import fcntl
import hashlib
import json
import re
import shutil
import subprocess
import threading
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import TextIO

from agentic_workflows.file_io import write_text_atomic
from agentic_workflows.implement_run.groups import (
    WORKFLOW_HEADER,
    WORKFLOW_SECTION,
    Assignment,
    WorkflowState,
)
from agentic_workflows.implement_run.groups.models import Publication
from agentic_workflows.implement_run.spec_checks import (
    Check,
    check_specs,
    criterion_ids,
    read_all_checks,
    read_checks,
    repo_path,
)
from agentic_workflows.sizing_profile import SizingProfile, parse_profile
from agentic_workflows.time import utc_now

RUNS_DIR = Path("docs/runs/build-runs")


class _ReentrantFileLock:
    """Process- and thread-safe re-entrant advisory lock (stdlib-only)."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._thread_lock = threading.RLock()
        self._depth = 0
        self._handle: TextIO | None = None

    def __enter__(self) -> _ReentrantFileLock:
        self._thread_lock.acquire()
        if self._depth == 0:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            handle = self._path.open("a+")
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            except BaseException:
                handle.close()
                self._thread_lock.release()
                raise
            self._handle = handle
        self._depth += 1
        return self

    def __exit__(self, *_exc: object) -> None:
        try:
            self._depth -= 1
            if self._depth == 0 and self._handle is not None:
                try:
                    fcntl.flock(self._handle.fileno(), fcntl.LOCK_UN)
                finally:
                    self._handle.close()
                    self._handle = None
        finally:
            self._thread_lock.release()


@cache
def _publication_lock(path: Path) -> _ReentrantFileLock:
    return _ReentrantFileLock(path)


def publication_lock(path: Path) -> _ReentrantFileLock:
    """Every canonical write shares publication's lock, including nested accounting."""
    return _publication_lock(path.resolve().with_suffix(".publication.lock"))


_CELL_SPLIT = re.compile(r"(?<!\\)\|")
_ALIAS = re.compile(r"[a-z]")
_FILE_SUFFIX = re.compile(r"\.\w+$")
_DELETED = re.compile(r"([^\s,;`()]+)[\s`]*\(delete\)")
_REPAIR = re.compile(r"\(repair (\d+)\)")
_REPAIR_PATH = re.compile(r"([^\s,;`()]+)[\s`]*\(repair \d+\)")


@dataclass
class Row:
    line: int
    cells: dict[str, str]

    @property
    def id(self) -> str:
        return self.cells["ID"]

    @property
    def status(self) -> str:
        return self.cells["Status"].split(" ", 1)[0]

    def render(self) -> str:
        return "| " + " | ".join(self.cells.values()) + " |"


def _split(line: str) -> list[str]:
    return [cell.strip() for cell in _CELL_SPLIT.split(line.strip()[1:-1])]


def _acceptance_result(
    check: Check, owner: str, status: str, publication: Publication
) -> str:
    if check.manual:
        return "manual"
    if status != "merged" or publication.kind != "published":
        return "not run"
    expected = check_specs(check, owner)
    outcomes = {
        outcome.check_id: outcome.status for outcome in publication.checks.outcomes
    }
    passed = bool(expected) and all(
        scope in publication.checks.population and outcomes[scope.check_id] == "pass"
        for scope in expected
    )
    return "pass" if passed else "not run"


class TaskFile:
    def __init__(self, root: Path, run: str) -> None:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", run):
            raise ValueError("run owner: invalid run identity; use the owning run slug")
        self.root = root
        self.run = run
        self.path = root / RUNS_DIR / run / "tasks.md"
        self.original = self.path.read_text(encoding="utf-8")
        self.lines = self.original.splitlines()

    def workflow(self) -> WorkflowState:
        if WORKFLOW_HEADER not in self.lines or self.lines.count(WORKFLOW_SECTION) != 1:
            raise ValueError(
                f"run {self.run} owner: canonical workflow missing; quiesce and migrate task records"
            )
        start = self.lines.index(WORKFLOW_SECTION) + 1
        if self.lines[start] != "```json":
            raise ValueError(
                f"run {self.run} owner: malformed workflow; restore the migration backup"
            )
        end = self.lines.index("```", start + 1)
        state = WorkflowState.from_json("\n".join(self.lines[start + 1 : end]))
        if state.run != self.run:
            raise ValueError(
                f"run {self.run} owner: foreign workflow identity; restore its own record"
            )
        return state

    def set_workflow(self, state: WorkflowState) -> None:
        if state.run != self.run:
            raise ValueError("cannot write a foreign run's workflow")
        # Round-trip validate invariants cleanly.
        validated = WorkflowState.from_json(state.to_json())
        start = self.lines.index(WORKFLOW_SECTION) + 1
        end = self.lines.index("```", start + 1)
        self.lines[start : end + 1] = [
            "```json",
            *validated.to_json().splitlines(),
            "```",
        ]

    def assignment_status(
        self, state: WorkflowState, task: Assignment
    ) -> tuple[str, str]:
        groups = {group.group_id: group for group in state.groups}
        members = {member.task_id: member for member in state.assignments}
        publication = groups[task.group_id].publication
        if publication.kind == "published":
            pin = next(
                (
                    pin
                    for pin in publication.identity.members
                    if pin.task_id == task.task_id
                ),
                None,
            )
            if (
                pin is None
                or pin.assignment != task
                or pin.definition != self.member_definition(task.task_id)
            ):
                return (
                    "blocked",
                    "verified assignment definition changed; create an explicit new assignment without rewriting its receipt",
                )
            return "merged", "verified group publication"
        if publication.kind == "legacy-verified":
            return "merged", "verified group publication"
        waits: list[str] = []
        if task.refusal:
            waits.append(task.refusal)
        for need in task.needs:
            if need.kind == "source" and members[need.task_id].source is None:
                waits.append(f"source {need.task_id} unavailable")
            if need.kind == "publication" and groups[
                need.group_id
            ].publication.kind not in ("published", "legacy-verified"):
                waits.append(f"publication {need.group_id} unavailable")
        waits.extend(self._input_waits(state, task))
        if waits:
            return ("blocked" if task.start else "waiting"), "; ".join(waits)
        if task.state in ("building", "source-prepared", "blocked"):
            return task.state, task.refusal or task.state
        return "ready", "all prerequisites available"

    def _input_waits(self, state: WorkflowState, task: Assignment) -> list[str]:
        waits: list[str] = []
        groups = {group.group_id: group for group in state.groups}
        members = {member.task_id: member for member in state.assignments}
        if task.start:
            required_sources = {
                need.task_id for need in task.needs if need.kind == "source"
            }
            required_publications = {
                need.group_id for need in task.needs if need.kind == "publication"
            }
            actual_sources = {pin.task_id for pin in task.start.sources}
            actual_publications = {pin.group_id for pin in task.start.publications}
            for kind, required, actual in (
                ("source", required_sources, actual_sources),
                ("publication", required_publications, actual_publications),
            ):
                waits.extend(
                    f"missing {kind} pin {missing}; explicitly replan preserving work"
                    for missing in sorted(required - actual)
                )
                waits.extend(
                    f"extra {kind} pin {extra}; explicitly replan preserving work"
                    for extra in sorted(actual - required)
                )
            for pin in task.start.sources:
                source = members[pin.task_id].source
                if source is None or source.revision != pin.revision:
                    waits.append(
                        f"stale source pin {pin.task_id} {pin.revision}; explicitly replan preserving work"
                    )
            for pin in task.start.publications:
                publication = groups[pin.group_id].publication
                actual = (
                    publication.revision
                    if publication.kind == "legacy-verified"
                    else (
                        publication.identity.candidate
                        if publication.kind == "published"
                        else None
                    )
                )
                if actual != pin.revision:
                    waits.append(
                        f"stale publication pin {pin.group_id}; explicitly replan preserving work"
                    )
        return waits

    def profile(self) -> SizingProfile:
        try:
            return parse_profile(self.field("Profile"))
        except ValueError as error:
            raise ValueError(f"run {self.run}: {error}") from None

    def field(self, name: str) -> str:
        if name == "Base":
            return self.workflow().run_base
        prefix = f"{name}:"
        for line in self.lines:
            if line.startswith(prefix):
                return line.removeprefix(prefix).strip()
        raise ValueError(f"{self.path.as_posix()} has no '{prefix}' line")

    def specs(self) -> dict[str, Path]:
        found: dict[str, Path] = {}
        for pair in self.field("Specs").split(","):
            alias, sign, path = pair.strip().partition("=")
            if not sign or not _ALIAS.fullmatch(alias) or not path:
                raise ValueError(
                    f"{self.path.as_posix()}: '{pair.strip()}' on the Specs: line "
                    "is not <alias>=<path>"
                )
            if alias in found:
                raise ValueError(
                    f"{self.path.as_posix()}: alias '{alias}' appears twice on the "
                    "Specs: line"
                )
            found[alias] = Path(path)
        return found

    def spec_texts(self, root: Path) -> dict[str, str]:
        return {
            alias: (root / path).read_text(encoding="utf-8")
            for alias, path in self.specs().items()
        }

    def member_definition(self, task_id: str) -> str:
        columns, span = self._table("Tasks")
        for index in span:
            cells = dict(zip(columns, _split(self.lines[index]), strict=True))
            if cells["ID"] != task_id:
                continue
            cells["Lines"] = cells["Lines"].split("→", 1)[0].strip()
            ids = criterion_ids(cells["Acceptance"])
            cells["Acceptance"] = ",".join(ids)
            checks = read_checks(self.spec_texts(self.root), ids)
            material = (
                self.field("Profile"),
                self.field("Mode"),
                cells,
                [
                    (criterion, self.specs()[criterion.partition(":")[0]].as_posix())
                    for criterion in ids
                ],
                [
                    (
                        check.criterion,
                        list(check.commands),
                        check.manual,
                        check.keep_passing,
                    )
                    for check in checks
                ],
            )
            return hashlib.sha256(
                json.dumps(material, sort_keys=True).encode()
            ).hexdigest()
        raise ValueError(f"unknown assignment {task_id}")

    def _table(self, section: str) -> tuple[list[str], range]:
        heading = f"## {section}"
        if heading not in self.lines:
            raise ValueError(f"{self.path.as_posix()} has no '{heading}' section")
        start = self.lines.index(heading) + 1
        header = start
        while header < len(self.lines) and not self.lines[header].startswith("|"):
            if self.lines[header].startswith("## "):
                raise ValueError(f"{self.path.as_posix()}: '{heading}' has no table")
            header += 1
        end = header + 2
        while end < len(self.lines) and self.lines[end].startswith("|"):
            end += 1
        return _split(self.lines[header]), range(header + 2, end)

    def rows(self, section: str) -> list[Row]:
        columns, span = self._table(section)
        rows: list[Row] = []
        for index in span:
            cells = _split(self.lines[index])
            if len(cells) != len(columns):
                raise ValueError(
                    f"{self.path.as_posix()}:{index + 1} has {len(cells)} cells; "
                    f"the {section} table has {len(columns)} columns"
                )
            rows.append(Row(line=index, cells=dict(zip(columns, cells, strict=True))))
        if section != "Tasks":
            return rows
        state = self.workflow()
        if "Status" in columns or "Needs" in columns:
            raise ValueError(
                f"run {self.run} owner: duplicate lifecycle columns; finish canonical migration"
            )
        members = {task.task_id: task for task in state.assignments}
        if set(members) != {row.id for row in rows} or len(rows) != len(members):
            raise ValueError(
                f"run {self.run} owner: assignment metadata/group membership differs; explicitly replan"
            )
        history = self.field("Phase") == "done" and all(
            group.publication.kind == "legacy-verified" for group in state.groups
        )
        checks = {} if history else read_all_checks(self.spec_texts(self.root))
        publications = {group.group_id: group.publication for group in state.groups}
        for row in rows:
            member = members[row.id]
            status, reason = self.assignment_status(state, member)
            row.cells["Status"] = status
            row.cells["Wait"] = reason
            row.cells["Group"] = member.group_id
            row.cells["Needs"] = (
                ", ".join(
                    need.task_id for need in member.needs if need.kind == "source"
                )
                or "—"
            )
            publication = publications[member.group_id]
            if publication.kind == "legacy-verified":
                recorded = {
                    criterion: value
                    for value in publication.acceptance
                    for criterion in criterion_ids(value)
                }
                row.cells["Acceptance"] = (
                    ", ".join(
                        recorded.get(criterion, f"{criterion} not run")
                        for criterion in criterion_ids(row.cells["Acceptance"])
                    )
                    or "-"
                )
            else:
                missing = set(criterion_ids(row.cells["Acceptance"])) - set(checks)
                if missing:
                    raise ValueError(
                        f"{row.id} plan owner: {', '.join(sorted(missing))} has no `Check:` line; repair the specification"
                    )
                row.cells["Acceptance"] = (
                    ", ".join(
                        f"{criterion} {_acceptance_result(checks[criterion], row.id, status, publication)}"
                        for criterion in criterion_ids(row.cells["Acceptance"])
                    )
                    or "-"
                )
        return rows

    def task(self, task_id: str) -> Row:
        for row in self.rows("Tasks"):
            if row.id == task_id:
                return row
        raise ValueError(f"{self.path.as_posix()} has no task {task_id}")

    def plan_text(self) -> str:
        columns, span = self._table("Tasks")
        normalized = ["|".join(columns)]
        for index in span:
            cells = _split(self.lines[index])
            if "Lines" in columns:
                position = columns.index("Lines")
                cells[position] = cells[position].split("→", 1)[0].strip()
            normalized.append("|".join(cells))
        return "\n".join(normalized)

    def put(self, row: Row) -> None:
        _, task_span = self._table("Tasks")
        columns, _ = self._table("Tasks" if row.line in task_span else "Findings")
        cells = {column: row.cells[column] for column in columns}
        if "Acceptance" in cells:
            cells["Acceptance"] = ", ".join(criterion_ids(cells["Acceptance"])) or "-"
        self.lines[row.line] = Row(line=row.line, cells=cells).render()

    def append(self, section: str, cells: dict[str, str]) -> None:
        columns, span = self._table(section)
        if list(cells) != columns:
            raise ValueError(
                f"the {section} table's columns are {columns}, not {list(cells)}"
            )
        self.lines.insert(span.stop, Row(line=span.stop, cells=cells).render())

    def log(self, text: str) -> None:
        if "## Log" not in self.lines:
            raise ValueError(f"{self.path.as_posix()} has no '## Log' section")
        end = self.lines.index("## Log") + 1
        while end < len(self.lines) and not self.lines[end].startswith("## "):
            end += 1
        while self.lines[end - 1].strip() == "":
            end -= 1
        stamp = utc_now().strftime("%Y-%m-%d %H:%MZ")
        self.lines.insert(end, f"- {stamp} {text}")

    def logged(self, text: str) -> bool:
        return any(line.startswith("- ") and line.endswith(text) for line in self.lines)

    def save(self) -> None:
        with publication_lock(self.path):
            if self.path.read_text(encoding="utf-8") != self.original:
                raise ValueError(
                    f"run {self.run} owner: concurrent task record changed; reload before retry"
                )
            self.original = "\n".join(self.lines) + "\n"
            write_text_atomic(self.path, self.original)


def needed_tasks(needs: str) -> set[str]:
    return {word.strip() for word in needs.split(",") if word.strip() not in ("", "—")}


def owned_paths(owns: str) -> set[str]:
    words = re.split(r"[\s,;`()]+", owns)
    return {
        repo_path(word, "Owns")
        for word in words
        if "/" in word or _FILE_SUFFIX.search(word)
    }


def overlap(first: set[str], second: set[str]) -> bool:
    return any(
        a == b or a.startswith(f"{b}/") or b.startswith(f"{a}/")
        for a in first
        for b in second
    )


def ready_tasks(rows: list[Row]) -> list[Row]:
    busy = [owned_paths(row.cells["Owns"]) for row in rows if row.status == "building"]
    return [
        row
        for row in rows
        if row.status == "ready"
        and not any(overlap(owned_paths(row.cells["Owns"]), paths) for paths in busy)
    ]


def consumed_symbols(consumes: str) -> list[str]:
    if consumes in ("—", ""):
        return []
    return [entry.strip() for entry in consumes.split(",") if entry.strip()]


def deleted_paths(owns: str) -> set[str]:
    owned = owned_paths(owns)
    return {repo_path(word, "Owns") for word in _DELETED.findall(owns)} & owned


def repair_paths(owns: str) -> set[str]:
    owned = owned_paths(owns)
    return {repo_path(word, "Owns") for word in _REPAIR_PATH.findall(owns)} & owned


def repair_lines(owns: str) -> int:
    return sum(int(number) for number in _REPAIR.findall(owns))


def tracked_files(checkout: Path, folder: str) -> list[Path]:
    git = shutil.which("git")
    if git is None:
        raise ValueError("git executable not found in PATH")
    result = subprocess.run(
        [git, "-C", checkout.as_posix(), "ls-files", "-z", "--", folder],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise ValueError(f"git ls-files {folder}: {result.stderr.strip()}")
    return [Path(name) for name in result.stdout.split("\0") if name]
