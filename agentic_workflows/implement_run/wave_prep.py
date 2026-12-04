"""Prepare a wave of ready tasks in one command: lease one worktree per task,
write each task's packet, and stamp each brief skeleton, or change nothing.

All-or-nothing: any failure while leasing, writing packets, or stamping
(a refusal or an unexpected error alike) releases every lease this call took,
drops the branches it created, restores the packets it rewrote, and removes
the briefs it wrote; an unexpected error is then raised again. A task that
already holds a lease is reused: its packet is rewritten from the current task
file and its brief is left as the lead wrote it. Leasing goes through
`.agents/scripts/worktree_acquire.py` only, behind the `WaveLeases` seam.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from agentic_workflows.file_io import write_bytes_atomic
from agentic_workflows.implement_run.groups.source import assignment, pin_start
from agentic_workflows.implement_run.merge import (
    WORKTREES,
    Leases,
    ReleaseError,
    run_git,
)
from agentic_workflows.implement_run.plan_check import check_plan
from agentic_workflows.implement_run.spec_checks import criterion_ids
from agentic_workflows.implement_run.task_file import (
    RUNS_DIR,
    Row,
    TaskFile,
    consumed_symbols,
    publication_lock,
)
from agentic_workflows.worktree_capacity import (
    load_max_concurrent_worktrees,
    resolve_config_path,
)

GROUNDING = Path("docs/specs/grounding")
# Task statuses a wave may prepare: a task not started, or one already building
# whose lease is reused.
_PREPARABLE = ("ready", "building", "source-prepared")
_FREE_SLOTS = re.compile(r"(\d+) free\.")
_HOLDERS_HEADING = "your run's worktrees:"

_BRIEF_TEMPLATE = """\
Task: {task} — TODO(lead)
Worktree: {worktree}   Branch: {branch}
Spec: {spec}
Grounding: {grounding}
Packet: {packet}
  — read it before opening any source
  (.agents/references/context-gathering.md)
Personas: docs/USER_PERSONAS.md — for a product-facing task only
Owns: {owns} — edit only these files; `(repair N)` marks a file to repair
  because your change breaks its importers, `(delete)` a file you delete
Consumes: {consumes}
Group: {group}
Prerequisites: {prerequisites}
Start: {start}
Source pins: {source_pins}
Publication pins: {publication_pins}
Local outcomes: {local_outcomes}
  — every prerequisite is conjunctive; inherited source remains its producer's
  ownership and a stale pin requires explicit work-preserving repair/replan
Blocking: a needed change to a file outside `Owns` is reported, never made:
  write it as one line at the notes path; end BLOCKED naming the file (and
  the row that owns it, when one does) only when you cannot finish your own
  task without that change
Lines: {lines}
Checks: TODO(lead)
Tests: TODO(lead)
Integration test decision: TODO(lead)
Work kind: TODO(lead)
Resume: if this worktree already holds commits for this task, check them
  against this brief, finish only what is missing, and rerun the checks; a
  `Reference:` line, when the lead adds one, names a branch holding a stopped
  builder's later work: re-verify anything you take from it before relying on it
Notes: {notes}
  — preserve the exact start/source pins and all work; a clean commit alone
  proves no completion, and PREPARED grants no merged/passing credit; never
  reset, rebase or discard work to repair stale inputs
  — write it only when you end BLOCKED or FAILED or notice a problem you do
  not fix; at most 20 lines, one line per problem as `file:line — what is
  wrong — the command or quote that proves it`; a fresh builder on this
  task replaces the file, never appends
"""


class WaveLeases(Leases, Protocol):
    """The worktree lease script, as far as a wave needs it."""

    def status(self, run_branch: str) -> str:
        """The run's slots-and-holders picture; the script sweeps stale
        worktrees before it counts."""
        ...

    def acquire(self, name: str, branch: str, run_branch: str) -> str | None:
        """Lease a worktree; the refusal text, or None when it was leased."""
        ...


# Writes one task's packet: task id, the task's worktree, the packet path.
PacketWriter = Callable[[str, Path, Path], None]


@dataclass(frozen=True)
class WaveResult:
    lines: list[str]
    refused: bool


@contextmanager
def dispatch_transaction(path: Path) -> Iterator[Callable[[], None]]:
    """Keep failed dispatch from publishing partial starts over another writer."""
    with publication_lock(path):
        original = path.read_bytes()

        def restore() -> None:
            write_bytes_atomic(path, original)

        try:
            yield restore
        except BaseException as error:
            try:
                restore()
            except OSError as rollback_error:
                error.add_note(f"canonical dispatch rollback failed: {rollback_error}")
            raise


@dataclass
class _Taken:
    """What this call has changed, so a failure can undo exactly that."""

    leased: list[str] = field(default_factory=list)
    fresh_branches: set[str] = field(default_factory=set)
    old_packets: dict[str, bytes | None] = field(default_factory=dict)
    new_briefs: list[Path] = field(default_factory=list)


def _name(run: str, task_id: str) -> str:
    return f"{run}-{task_id.lower().replace('-', '')}"


def _holders(picture: str) -> set[str]:
    """The worktree names the run holds, from the status picture."""
    lines = picture.splitlines()
    if _HOLDERS_HEADING not in lines:
        raise ValueError(f"worktree status output not understood: {picture!r}")
    held: set[str] = set()
    for line in lines[lines.index(_HOLDERS_HEADING) + 1 :]:
        path, separator, _ = line.strip().partition(" branch=")
        if not line.startswith("  ") or not separator:
            break
        held.add(Path(path).name)
    return held


def _free_slots(picture: str) -> int:
    found = _FREE_SLOTS.search(picture)
    if found is None:
        raise ValueError(f"worktree status output not understood: {picture!r}")
    return int(found.group(1))


def _spec_line(root: Path, tasks: TaskFile, acceptance: str) -> str:
    cited: dict[str, list[str]] = {}
    for qualified in criterion_ids(acceptance):
        alias, _, _ = qualified.partition(":")
        cited.setdefault(alias, []).append(qualified)
    specs = tasks.specs()
    rows = [
        f"{alias}={(root / specs[alias]).as_posix()} — acceptance "
        f"{', '.join(ids)}; the packet quotes them, so open a spec only for a "
        "line it does not quote"
        for alias, ids in cited.items()
    ]
    return "\n  ".join(rows) or "none"


def _grounding_line(root: Path, tasks: TaskFile) -> str:
    found = [
        f"{alias}={(root / GROUNDING / path.name).as_posix()}"
        for alias, path in tasks.specs().items()
        if (root / GROUNDING / path.name).is_file()
    ]
    return ", ".join(found) or "none"


def _brief(root: Path, tasks: TaskFile, row: Row, run: str) -> str:
    """The brief skeleton: every field the task file fixes is filled, the
    lead's own fields read `TODO(lead)`."""
    name = _name(run, row.id)
    run_dir = root / RUNS_DIR / run
    consumes = ", ".join(consumed_symbols(row.cells["Consumes"])) or "none"
    state = TaskFile(root, run).workflow()
    member = assignment(state, row.id)
    group = next(group for group in state.groups if group.group_id == member.group_id)
    return _BRIEF_TEMPLATE.format(
        task=f"{row.id} ({row.cells['Kind']})",
        worktree=(root / WORKTREES / name).as_posix(),
        branch=f"sdd/{name}",
        spec=_spec_line(root, tasks, row.cells["Acceptance"]),
        grounding=_grounding_line(root, tasks),
        packet=(run_dir / "briefs" / f"{row.id}.packet.md").as_posix(),
        owns=row.cells["Owns"],
        consumes=consumes,
        lines=row.cells["Lines"],
        notes=(run_dir / "notes" / f"{row.id}.md").as_posix(),
        group=f"{group.group_id}: {group.reason}",
        prerequisites=", ".join(need.to_json() for need in member.needs) or "none",
        start=(
            f"revision={member.start.revision}; base={member.start.base}"
            if member.start
            else "unstarted"
        ),
        source_pins=(
            ", ".join(pin.to_json() for pin in member.start.sources)
            if member.start
            else "none"
        ),
        publication_pins=(
            ", ".join(pin.to_json() for pin in member.start.publications)
            if member.start
            else "none"
        ),
        local_outcomes=(
            member.source.checks.to_json() if member.source else "not-run"
        ),
    )


def _state(task_id: str, state: str, swept: set[str]) -> str:
    stale = (
        "; its worktree was removed as stale, so it needed a new lease and a "
        "restamped brief"
        if task_id in swept
        else ""
    )
    return f"{task_id}: {state}{stale}"


def _refusals(root: Path, tasks: TaskFile, rows: dict[str, Row]) -> dict[str, str]:
    """Why a task cannot join a wave, before any lease is taken."""
    problems = {
        task_id: f"{task_id} is {row.status}, not ready or building"
        for task_id, row in rows.items()
        if row.status not in _PREPARABLE
    }
    slots = load_max_concurrent_worktrees(resolve_config_path(root))
    report = check_plan(tasks, root, slots)
    if not report.passed:
        reason = (
            f"the plan check failed with {len(report.problems)} problem(s); "
            "run plan-check"
        )
        problems.update(dict.fromkeys(rows, reason))
    return problems


def _lease_and_pack(
    root: Path,
    run: str,
    ids: list[str],
    new: list[str],
    *,
    leases: WaveLeases,
    write_packet: PacketWriter,
    taken: _Taken,
) -> tuple[str, str] | None:
    """Lease each new task's worktree, then write every packet; the failing
    task id and the reason, or None."""
    run_branch = f"plan/{run}"
    for task_id in new:
        name = _name(run, task_id)
        branch = f"sdd/{name}"
        existed = (
            run_git(
                root, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"
            ).returncode
            == 0
        )
        refusal = leases.acquire(name, branch, run_branch)
        if refusal is not None:
            return task_id, " ".join(refusal.split())
        taken.leased.append(task_id)
        if not existed:
            taken.fresh_branches.add(task_id)
    for task_id in ids:
        pin_start(root, run, task_id)
        out = root / RUNS_DIR / run / "briefs" / f"{task_id}.packet.md"
        taken.old_packets[task_id] = out.read_bytes() if out.exists() else None
        try:
            write_packet(task_id, root / WORKTREES / _name(run, task_id), out)
        except (ValueError, OSError) as error:
            return task_id, " ".join(f"packet failed: {error}".split())
    return None


def _roll_back(
    root: Path, run: str, taken: _Taken, leases: WaveLeases
) -> dict[str, str]:
    """Undo this call: release the leases it took, drop the branches it
    created, restore the packets it wrote, remove the briefs it wrote. A lease
    that will not release, or a branch git will not delete, is returned with
    the reason."""
    stuck: dict[str, str] = {}
    for task_id in reversed(taken.leased):
        name = _name(run, task_id)
        try:
            leases.release(name, f"plan/{run}")
        except ReleaseError as error:
            stuck[task_id] = f"its lease was not released: {error}"
            continue
        if task_id in taken.fresh_branches:
            deletion = run_git(root / WORKTREES / run, "branch", "-d", f"sdd/{name}")
            if deletion.returncode != 0:
                stuck[task_id] = (
                    f"branch sdd/{name} was not deleted: {deletion.stderr.strip()}"
                )
    for brief in taken.new_briefs:
        brief.unlink(missing_ok=True)
    for task_id, old in taken.old_packets.items():
        out = root / RUNS_DIR / run / "briefs" / f"{task_id}.packet.md"
        if old is None:
            out.unlink(missing_ok=True)
        else:
            out.write_bytes(old)
    return stuck


def _after_failure(
    task_id: str,
    failed: str,
    reason: str,
    taken: _Taken,
    stuck: dict[str, str],
    held: list[str],
) -> str:
    """One task's result line once the wave failed and was rolled back."""
    if task_id == failed:
        return f"refused: {reason}"
    if task_id in stuck:
        return f"refused: rollback incomplete, {stuck[task_id]}"
    if task_id in taken.leased:
        return "rolled back"
    if task_id in held:
        return "already prepared"
    return f"refused: not prepared, {failed} failed"


def _stamp(
    root: Path,
    tasks: TaskFile,
    run: str,
    rows: dict[str, Row],
    new: list[str],
    taken: _Taken,
) -> None:
    """Write the new tasks' briefs, recording each in `taken` before it is
    written; a held task keeps the brief it has."""
    for task_id, row in rows.items():
        brief = root / RUNS_DIR / run / "briefs" / f"{task_id}.md"
        if task_id in new or not brief.exists():
            brief.parent.mkdir(parents=True, exist_ok=True)
            taken.new_briefs.append(brief)
            brief.write_text(_brief(root, tasks, row, run), encoding="utf-8")


def _prepare_wave(
    root: Path,
    run: str,
    task_ids: list[str],
    *,
    leases: WaveLeases,
    write_packet: PacketWriter,
) -> WaveResult:
    """Prepare the tasks, or none of them. One result line per task."""
    root = root.resolve()
    tasks = TaskFile(root, run)
    tasks.profile()
    ids = list(dict.fromkeys(task_ids))
    rows = {task_id: tasks.task(task_id) for task_id in ids}
    refusals = _refusals(root, tasks, rows)
    swept: set[str] = set()
    new: list[str] = []
    held: list[str] = []
    if not refusals:
        before = {t for t in ids if (root / WORKTREES / _name(run, t)).exists()}
        picture = leases.status(f"plan/{run}")
        swept = {t for t in before if not (root / WORKTREES / _name(run, t)).exists()}
        holders = _holders(picture)
        held = [t for t in ids if _name(run, t) in holders]
        new = [t for t in ids if t not in held]
        free = _free_slots(picture)
        if len(new) > free:
            reason = (
                f"{len(new)} tasks need a new lease but only {free} slots are "
                f"free under the run's cap"
            )
            refusals = dict.fromkeys(ids, reason)
    if not refusals:
        taken = _Taken()
        try:
            failure = _lease_and_pack(
                root,
                run,
                ids,
                new,
                leases=leases,
                write_packet=write_packet,
                taken=taken,
            )
            if failure is None:
                _stamp(root, tasks, run, rows, new, taken)
        except BaseException as error:
            stuck = _roll_back(root, run, taken, leases)
            if stuck:
                error.add_note(f"rollback incomplete: {stuck}")
            raise
        if failure is not None:
            failed, reason = failure
            stuck = _roll_back(root, run, taken, leases)
            outcome = {
                t: _after_failure(t, failed, reason, taken, stuck, held) for t in ids
            }
            return WaveResult([_state(t, outcome[t], swept) for t in ids], refused=True)
        return WaveResult(
            [
                _state(t, "already prepared" if t in held else "prepared", swept)
                for t in ids
            ],
            refused=False,
        )
    lines = [
        _state(
            t,
            f"refused: {refusals[t]}"
            if t in refusals
            else "refused: nothing was prepared, the wave was refused",
            swept,
        )
        for t in ids
    ]
    return WaveResult(lines, refused=True)


def prepare_wave(
    root: Path,
    run: str,
    task_ids: list[str],
    *,
    leases: WaveLeases,
    write_packet: PacketWriter,
) -> WaveResult:
    path = root / RUNS_DIR / run / "tasks.md"
    with dispatch_transaction(path) as restore:
        result = _prepare_wave(
            root, run, task_ids, leases=leases, write_packet=write_packet
        )
        if result.refused:
            restore()
        return result
