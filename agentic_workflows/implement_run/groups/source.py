"""Run-owned immutable sources unlock dependents without claiming verification."""

from __future__ import annotations

import hashlib
import shlex
import shutil
import subprocess
from os import environ, pathsep
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

from agentic_workflows.git_checkout_resolution import AGENT_WORKTREE_ROOT
from agentic_workflows.implement_run.groups.models import (
    Assignment,
    CheckEvidence,
    CheckOutcome,
    CheckSpec,
    PreparedSource,
    PublicationPin,
    SourcePin,
    Start,
    Unpublished,
    WorkflowState,
)
from agentic_workflows.implement_run.spec_checks import (
    check_specs,
    criterion_ids,
    read_checks,
)
from agentic_workflows.implement_run.task_file import TaskFile, overlap, owned_paths

if TYPE_CHECKING:
    from agentic_workflows.implement_run.wave_prep import WaveLeases

WORKTREES = AGENT_WORKTREE_ROOT
LOGS = Path("logs/implement_run/groups")
PYTEST_COLLECTION_FAILED = 2


class ReleaseError(Exception):
    """The external lease manager refused to release preserved source."""


def git(
    root: Path, *args: str, stdin: str | None = None
) -> subprocess.CompletedProcess[str]:
    executable = shutil.which("git")
    if executable is None:
        raise ValueError(
            "Git owner: git executable unavailable; install Git before retry"
        )
    return subprocess.run(
        [executable, *args],
        cwd=root,
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
    )


def checked_git(root: Path, *args: str, stdin: str | None = None) -> str:
    result = git(root, *args, stdin=stdin)
    if result.returncode:
        raise ValueError(
            f"Git owner: {' '.join(args[:2])}: {result.stderr.strip()}; retain source and repair explicitly"
        )
    return result.stdout.strip()


def revision(root: Path, value: str) -> str:
    if not value or value.startswith("-"):
        raise ValueError(
            "source owner: option-shaped or empty revision; provide an exact local commit"
        )
    return checked_git(
        root, "rev-parse", "--verify", "--end-of-options", f"{value}^{{commit}}"
    )


def name(run: str, task: str) -> str:
    return f"{run}-{task.lower().replace('-', '')}"


def assignment(state: WorkflowState, task_id: str) -> Assignment:
    for member in state.assignments:
        if member.task_id == task_id:
            return member
    raise ValueError(f"plan owner: unknown assignment {task_id}; repair ownership")


def replace_assignment(state: WorkflowState, member: Assignment) -> WorkflowState:
    return state.with_updates(
        assignments=tuple(
            member if task.task_id == member.task_id else task
            for task in state.assignments
        )
    )


def owned_delta(tasks: TaskFile, member: Assignment, source: str) -> list[str]:
    if member.start is None:
        raise ValueError(
            f"{member.task_id} owner: missing exact start; recover provenance before preparation"
        )
    changed = checked_git(
        tasks.root, "diff", "--name-only", "-z", member.start.revision, source
    ).split("\0")
    changed = [path for path in changed if path]
    owns = owned_paths(tasks.task(member.task_id).cells["Owns"])
    foreign = [path for path in changed if not overlap({path}, owns)]
    if foreign:
        raise ValueError(
            f"{member.task_id} owner: edits outside ownership {', '.join(foreign)}; explicitly replan without discarding work"
        )
    return changed


def acceptance_checks(tasks: TaskFile, member_ids: set[str]) -> tuple[CheckSpec, ...]:
    population: list[CheckSpec] = []
    for row in tasks.rows("Tasks"):
        if row.id not in member_ids:
            continue
        for check in read_checks(
            tasks.spec_texts(tasks.root), criterion_ids(row.cells["Acceptance"])
        ):
            population.extend(check_specs(check, row.id))
    return tuple(population)


def source_history(tasks: TaskFile, member: Assignment) -> tuple[Assignment, ...]:
    """Context adoption cannot hide an earlier authored delta from the final checks."""
    versions = [member]
    for path in sorted((tasks.root / LOGS / tasks.run / "plans").glob("*.json")):
        state = WorkflowState.from_json(path.read_text(encoding="utf-8"))
        if state.run != tasks.run:
            raise ValueError(
                "plan owner: foreign retained source history; restore this run's own evidence"
            )
        versions.extend(
            task
            for task in state.assignments
            if task.task_id == member.task_id and task.source is not None
        )
    unique = {}
    for version in versions:
        if version.start and version.source:
            unique[(version.start.revision, version.source.revision)] = version
    return tuple(unique.values())


def run_checks(
    root: Path, cwd: Path, population: tuple[CheckSpec, ...], prefix: Path
) -> CheckEvidence:
    outcomes: list[CheckOutcome] = []
    environment = environ.copy()
    pythonpath = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = (
        pathsep.join((cwd.as_posix(), pythonpath)) if pythonpath else cwd.as_posix()
    )
    for check in population:
        log = prefix / f"{hashlib.sha256(check.check_id.encode()).hexdigest()[:16]}.txt"
        (root / log).parent.mkdir(parents=True, exist_ok=True)
        command = list(check.command)
        negated = command[0] == "!"
        if negated:
            command = command[1:]
        try:
            result = subprocess.run(
                command,
                cwd=cwd,
                capture_output=True,
                text=True,
                check=False,
                env=environment,
            )
            output = (
                f"Command: {shlex.join(command)}\nExit: {result.returncode}\n"
                + result.stdout
                + result.stderr
            )
            passed = (result.returncode == 0) != negated
            code = 0 if passed else (result.returncode or 1)
            tokens = (
                shlex.split(command[2]) if command[:2] == ["bash", "-c"] else command
            )
            collection_failed = (
                result.returncode == PYTEST_COLLECTION_FAILED
                and "pytest" in tokens
                and "ERROR collecting" in output
            )
            status = (
                "pass"
                if passed
                else "collection-failed"
                if collection_failed
                else "fail"
            )
        except OSError as error:
            output, code, status = str(error), 127, "fail"
        (root / log).write_text(output, encoding="utf-8")
        outcomes.append(
            CheckOutcome(
                check_id=check.check_id, status=status, returncode=code, log=log
            )
        )
    return CheckEvidence(population=population, outcomes=tuple(outcomes))


def prepare_source(root: Path, run: str, task_id: str) -> str:
    tasks = TaskFile(root, run)
    state = tasks.workflow()
    member = assignment(state, task_id)
    group = next(group for group in state.groups if group.group_id == member.group_id)
    if group.publication.kind in ("published", "legacy-verified"):
        raise ValueError(
            f"{task_id} owner: group already verified; retain its immutable publication fact"
        )
    if member.start is None:
        raise ValueError(
            f"{task_id} owner: assignment has not started; pin inputs with wave-prep"
        )
    worktree = root / WORKTREES / name(run, task_id)
    expected_branch = f"sdd/{name(run, task_id)}"
    if checked_git(worktree, "symbolic-ref", "--short", "HEAD") != expected_branch:
        raise ValueError(
            f"{task_id} owner: foreign worktree branch; reacquire its own source"
        )
    if checked_git(worktree, "status", "--porcelain", "--untracked-files=all"):
        raise ValueError(
            f"{task_id} owner: source has uncommitted changes; checkpoint without discarding work"
        )
    source_revision = revision(worktree, "HEAD")
    if (
        member.source
        and git(
            root, "merge-base", "--is-ancestor", member.source.revision, source_revision
        ).returncode
    ):
        raise ValueError(
            f"{task_id} owner: source update loses earlier work; retain it and merge explicitly"
        )
    owned_delta(tasks, member, source_revision)
    ref = f"refs/implement/{run}/{task_id}/{source_revision}"
    old = git(root, "rev-parse", "--verify", ref)
    if old.returncode == 0 and old.stdout.strip() != source_revision:
        raise ValueError(
            f"{task_id} owner: source reference differs; preserve and repair foreign provenance"
        )
    checked_git(
        root,
        "update-ref",
        ref,
        source_revision,
        "0" * 40 if old.returncode else source_revision,
    )
    population = acceptance_checks(tasks, {task_id})
    checks = run_checks(
        root, worktree, population, LOGS / run / task_id / source_revision / uuid4().hex
    )
    source = PreparedSource(
        run=run,
        start=member.start.revision,
        revision=source_revision,
        ref=ref,
        checks=checks,
    )
    updated = member.with_updates(source=source, state="source-prepared", refusal=None)
    state = replace_assignment(state, updated)
    groups = tuple(
        group.with_updates(publication=Unpublished())
        if group.group_id == member.group_id and group.publication.kind != "published"
        else group
        for group in state.groups
    )
    state = state.with_updates(groups=groups)
    tasks.set_workflow(state)
    tasks.save()
    return f"{task_id}: UNVERIFIED source {source_revision}; " + ", ".join(
        f"{row.check_id} {row.status} log={row.log}" for row in checks.outcomes
    )


def _resume_start(
    tasks: TaskFile, member: Assignment, status: str, reason: str
) -> None:
    if status == "blocked":
        raise ValueError(f"{member.task_id} owner: {reason}")
    if member.source is not None:
        checkout = tasks.root / WORKTREES / name(tasks.run, member.task_id)
        if revision(checkout, "HEAD") != member.source.revision:
            raise ValueError(
                f"{member.task_id} owner: reacquired checkout differs from exact saved source; preserve and repair explicitly"
            )
    updated = member.with_updates(state="building")
    tasks.set_workflow(replace_assignment(tasks.workflow(), updated))
    tasks.save()


def pin_start(root: Path, run: str, task_id: str) -> None:
    tasks = TaskFile(root, run)
    state = tasks.workflow()
    member = assignment(state, task_id)
    status, reason = tasks.assignment_status(state, member)
    if member.start is not None:
        _resume_start(tasks, member, status, reason)
        return
    if status != "ready":
        raise ValueError(f"{task_id} owner: {reason}; wait for exact prerequisites")
    checkout = root / WORKTREES / name(run, task_id)
    branch = f"refs/heads/sdd/{name(run, task_id)}"
    base = revision(root, f"refs/heads/plan/{run}")
    sources: list[SourcePin] = []
    publications: list[PublicationPin] = []
    for need in member.needs:
        if need.kind == "source":
            source = assignment(state, need.task_id).source
            if source is None:
                raise ValueError(f"{task_id} owner: missing source {need.task_id}")
            if revision(root, source.ref) != source.revision:
                raise ValueError(
                    f"{task_id} owner: stale source ref {source.ref}; recover exact source"
                )
            result = git(checkout, "merge", "--no-edit", source.revision)
            if result.returncode:
                raise ValueError(
                    f"{task_id} owner: prerequisite assembly conflict; preserve checkout and repair {need.task_id}"
                )
            sources.append(
                SourcePin(run=run, task_id=need.task_id, revision=source.revision)
            )
        else:
            group = next(
                group for group in state.groups if group.group_id == need.group_id
            )
            publication = group.publication
            source_sha = (
                publication.revision
                if publication.kind == "legacy-verified"
                else publication.identity.candidate
                if publication.kind == "published"
                else None
            )
            if source_sha is None:
                raise ValueError(
                    f"{task_id} owner: publication {need.group_id} unavailable"
                )
            if git(
                checkout, "merge-base", "--is-ancestor", source_sha, "HEAD"
            ).returncode:
                raise ValueError(
                    f"{task_id} owner: checkout does not contain published prerequisite; reacquire without discarding work"
                )
            publications.append(
                PublicationPin(run=run, group_id=need.group_id, revision=source_sha)
            )
    start = Start(
        base=base,
        revision=revision(root, branch),
        sources=tuple(sources),
        publications=tuple(publications),
    )
    checked_git(
        root,
        "update-ref",
        f"refs/implement/{run}/{task_id}/starts/{start.revision}",
        start.revision,
    )
    updated = member.with_updates(start=start, state="building")
    tasks.set_workflow(replace_assignment(state, updated))
    tasks.save()


def park(root: Path, run: str, task_id: str, leases: WaveLeases) -> str:
    tasks = TaskFile(root, run)
    member = assignment(tasks.workflow(), task_id)
    if member.state != "source-prepared" or member.source is None:
        raise ValueError(
            f"{task_id} owner: active writer or source unavailable; finish source preparation before parking"
        )
    checkout = root / WORKTREES / name(run, task_id)
    if member.source.ref != f"refs/implement/{run}/{task_id}/{member.source.revision}":
        raise ValueError(
            f"{task_id} owner: foreign source reference; restore this run's exact immutable source before parking"
        )
    if not checkout.exists():
        if revision(root, member.source.ref) != member.source.revision:
            raise ValueError(
                f"{task_id} owner: parked source is unreachable; restore exact retained reference"
            )
        return f"{task_id}: already parked UNVERIFIED source {member.source.revision}; completion unchanged"
    if checked_git(checkout, "status", "--porcelain", "--untracked-files=all"):
        raise ValueError(f"{task_id} owner: dirty source; checkpoint before parking")
    if (
        checked_git(checkout, "symbolic-ref", "--short", "HEAD")
        != f"sdd/{name(run, task_id)}"
    ):
        raise ValueError(
            f"{task_id} owner: foreign source checkout; preserve work and repair the lease before parking"
        )
    if revision(root, member.source.ref) != member.source.revision:
        raise ValueError(
            f"{task_id} owner: unreachable source; restore its own immutable reference"
        )
    if revision(checkout, "HEAD") != member.source.revision:
        raise ValueError(
            f"{task_id} owner: active writer changed source; prepare the new snapshot first"
        )
    leases.release(name(run, task_id), f"plan/{run}")
    return f"{task_id}: parked UNVERIFIED source {member.source.revision}; completion unchanged"
