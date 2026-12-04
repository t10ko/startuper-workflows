"""Check the complete immutable candidate before any published reference moves."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

from agentic_workflows.implement_run.entry import Entry, spec_goals
from agentic_workflows.implement_run.groups.models import (
    Assignment,
    CandidateEvidence,
    CandidateIdentity,
    CheckSpec,
    MemberPin,
    PublicationIntent,
    Unpublished,
)
from agentic_workflows.implement_run.groups.ownership import prepared_history
from agentic_workflows.implement_run.groups.recovery import (
    persist_intent,
    plan_identity,
    reconcile,
    replace_group,
    validate_inputs,
)
from agentic_workflows.implement_run.groups.source import (
    LOGS,
    WORKTREES,
    acceptance_checks,
    checked_git,
    git,
    revision,
    run_checks,
    source_history,
)
from agentic_workflows.implement_run.importers import importers
from agentic_workflows.implement_run.plan_check import check_plan
from agentic_workflows.implement_run.task_file import (
    TaskFile,
    overlap,
    owned_paths,
    repair_paths,
)
from agentic_workflows.project_config import default_test_command
from agentic_workflows.worktree_capacity import (
    load_max_concurrent_worktrees,
    resolve_config_path,
)

if TYPE_CHECKING:
    from agentic_workflows.implement_run.merge import Leases


def _is_test_file(path: Path) -> bool:
    name = path.name
    if name.startswith("test_") or name.endswith(("_test.py", ".test.ts", ".test.tsx", ".test.js", ".spec.ts", ".spec.tsx", ".spec.js")):
        return True
    return bool(path.parts) and path.parts[0] in {"tests", "test"} and path.suffix in {
        ".py",
        ".ts",
        ".tsx",
        ".js",
        ".jsx",
    }


def select_affected_tests(changed: list[Path], *, root: Path) -> list[Path]:
    """Select existing tests directly changed or importing changed Python modules."""
    selected: set[Path] = set()
    py_changed: set[str] = set()
    for path in changed:
        if _is_test_file(path) and (root / path).is_file():
            selected.add(path)
        if path.suffix == ".py":
            py_changed.add(path.as_posix())
    if py_changed:
        found = importers(root, py_changed)
        for users in found.values():
            for user in users:
                candidate = Path(user)
                if _is_test_file(candidate) and (root / candidate).is_file():
                    selected.add(candidate)
    return sorted(selected)


def _members(
    tasks: TaskFile, group_id: str, *, early: bool
) -> tuple[list[Assignment], list[str]]:
    """Split a group into members with prepared source and the ids still waiting.

    Publication needs every member; an early check takes the prepared ones only.
    """
    members = [
        task for task in tasks.workflow().assignments if task.group_id == group_id
    ]
    if not members:
        raise ValueError(
            f"plan owner: unknown group {group_id}; repair explicit membership"
        )
    ready: list[Assignment] = []
    waiting: list[str] = []
    for member in members:
        status, reason = tasks.assignment_status(tasks.workflow(), member)
        if status == "source-prepared" and member.source and member.start:
            ready.append(member)
        elif early:
            waiting.append(member.task_id)
        else:
            raise ValueError(
                f"{member.task_id} owner: {reason}; prepare every exact member before publication"
            )
    return ready, waiting


def _assemble(
    tasks: TaskFile,
    group_id: str,
    expected: str,
    members: list[Assignment],
    *,
    early: bool,
) -> tuple[str, tuple[MemberPin, ...], list[Path]]:
    candidate = expected
    pins: list[MemberPin] = []
    histories = {member.task_id: source_history(tasks, member) for member in members}
    authored_paths, changed = prepared_history(tasks, members, histories)
    for member in members:
        if member.source is None or member.start is None:
            raise ValueError(f"{member.task_id} owner: source or start pin missing")
        if revision(tasks.root, member.source.ref) != member.source.revision:
            raise ValueError(
                f"{member.task_id} owner: stale source reference; repair provenance retaining all work"
            )
        authored = authored_paths[member.task_id]
        row = tasks.task(member.task_id)
        exemptions = repair_paths(row.cells["Owns"])
        goals, _ = spec_goals(tasks.spec_texts(tasks.root))
        exemptions |= {
            target.path
            for goal in goals.values()
            if isinstance(goal.entry, Entry)
            for target in (goal.entry.target, goal.entry.via)
            if target and (tasks.root / target.path).is_file()
        }
        untouched = sorted(
            path
            for path in owned_paths(row.cells["Owns"]) - exemptions
            if not overlap({path}, authored)
        )
        # An early check runs on unfinished work, so unedited owned files are expected.
        if untouched and not early:
            raise ValueError(
                f"{member.task_id} owner: owned files are unedited: {', '.join(untouched)}; correct the assignment explicitly, never pad unrelated work"
            )
        pins.append(
            MemberPin(
                assignment=member,
                definition=tasks.member_definition(member.task_id),
            )
        )
        if (
            git(
                tasks.root,
                "merge-base",
                "--is-ancestor",
                member.source.revision,
                candidate,
            ).returncode
            == 0
        ):
            continue
        merge = git(
            tasks.root, "merge-tree", "--write-tree", candidate, member.source.revision
        )
        if merge.returncode:
            raise ValueError(
                f"{group_id}/{member.task_id} owners: candidate assembly conflict\n{merge.stdout}{merge.stderr}\nPreserve all sources and explicitly repair conflicting owners/paths"
            )
        tree = merge.stdout.splitlines()[0]
        candidate = checked_git(
            tasks.root,
            "commit-tree",
            tree,
            "-p",
            candidate,
            "-p",
            member.source.revision,
            stdin=f"Verify group {group_id}\n",
        )
    ref = f"refs/implement/{tasks.run}/candidates/{group_id}/{candidate}"
    checked_git(tasks.root, "update-ref", ref, candidate)
    return candidate, tuple(pins), sorted(changed)


def _population(
    tasks: TaskFile,
    members: set[str],
    checkout: Path,
    changed: list[Path],
    lint_command: tuple[str, ...],
) -> tuple[CheckSpec, ...]:
    # Deletions and reverted checkpoint paths remain in the selector's inputs.
    targets = select_affected_tests(changed, root=checkout)
    population: list[CheckSpec] = []
    survivors = tuple(path for path in changed if (checkout / path).is_file())
    if lint_command:
        population.append(
            CheckSpec(
                check_id="affected-lint-format-type",
                command=lint_command + tuple(path.as_posix() for path in survivors),
                paths=tuple(changed),
            )
        )
    if targets:
        test_cmd = default_test_command(checkout, targets=targets)
        if test_cmd is not None:
            population.append(
                CheckSpec(
                    check_id="affected-tests",
                    command=test_cmd + tuple(path.as_posix() for path in targets),
                    paths=tuple(targets),
                )
            )
    population.extend(acceptance_checks(tasks, members))
    return tuple(population)


def _enter(integration: Path, run: str, group_id: str, candidate: str) -> None:
    """Detach the run's integration checkout onto the candidate it will test."""
    if checked_git(integration, "status", "--porcelain", "--untracked-files=all"):
        raise ValueError(
            f"{group_id} owner: integration has active uncommitted work; checkpoint before candidate verification"
        )
    current_branch = git(integration, "symbolic-ref", "--short", "HEAD")
    if (
        current_branch.returncode == 0
        and current_branch.stdout.strip() != f"plan/{run}"
    ):
        raise ValueError(
            f"{group_id} owner: foreign integration branch; recover its own checkout"
        )
    checked_git(integration, "switch", "--detach", candidate)


def _leave(integration: Path, run: str) -> None:
    # A concurrent branch advance is preserved: switch to its CURRENT value, never reset.
    if not checked_git(integration, "status", "--porcelain", "--untracked-files=all"):
        checked_git(integration, "switch", f"plan/{run}")


def check(root: Path, run: str, group_id: str, lint_command: tuple[str, ...]) -> str:
    """Test a group's prepared members together before the rest finish.

    Early feedback only: it moves no published reference, writes nothing to the
    task file and earns no completion credit; publication reruns every check
    on the final candidate.
    """
    tasks = TaskFile(root, run)
    ready, waiting = _members(tasks, group_id, early=True)
    if not ready:
        raise ValueError(
            f"{group_id} owner: no member has prepared source; check after the first handback"
        )
    expected = revision(root, f"refs/heads/plan/{run}")
    candidate, _, changed = _assemble(tasks, group_id, expected, ready, early=True)
    integration = root / WORKTREES / run
    _enter(integration, run, group_id, candidate)
    try:
        population = _population(
            tasks,
            {member.task_id for member in ready},
            integration,
            changed,
            lint_command,
        )
        attempt = LOGS / run / group_id / "early" / candidate / uuid4().hex
        checks = run_checks(root, integration, population, attempt)
    finally:
        _leave(integration, run)
    included = ", ".join(member.task_id for member in ready)
    lines = [
        f"{group_id} early check of {included}; waiting: {', '.join(waiting) or 'none'}"
    ]
    lines += [
        f"{item.check_id} {item.status} log={item.log}" for item in checks.outcomes
    ]
    if not checks.passing:
        raise ValueError("\n".join(lines))
    return "\n".join(lines)


def publish(
    root: Path, run: str, group_id: str, leases: Leases, lint_command: tuple[str, ...]
) -> str:
    tasks = TaskFile(root, run)
    group = next(
        (item for item in tasks.workflow().groups if item.group_id == group_id), None
    )
    if group is None:
        raise ValueError(f"plan owner: unknown group {group_id}; repair membership")
    if group.publication.kind in ("published", "legacy-verified", "intent"):
        return reconcile(root, run, group_id, leases)
    report = check_plan(
        tasks, root, load_max_concurrent_worktrees(resolve_config_path(root))
    )
    if not report.passed:
        raise ValueError(
            f"{group_id} plan owner: incomplete closure\n{report.text}\nExplicitly replan while retaining all source"
        )
    expected = revision(root, f"refs/heads/plan/{run}")
    members, _ = _members(tasks, group_id, early=False)
    candidate, pins, changed = _assemble(
        tasks, group_id, expected, members, early=False
    )
    member_ids = {member.task_id for member in members}
    integration = root / WORKTREES / run
    _enter(integration, run, group_id, candidate)
    try:
        population = _population(tasks, member_ids, integration, changed, lint_command)
        state = tasks.workflow()
        identity = CandidateIdentity(
            run=run,
            group_id=group_id,
            expected_tip=expected,
            run_base=state.run_base,
            main_base=state.main_base,
            plan_revision=plan_identity(tasks),
            candidate=candidate,
            members=pins,
            check_population=population,
        )
        validate_inputs(tasks, identity)
        attempt = LOGS / run / group_id / candidate / uuid4().hex
        checks = run_checks(root, integration, population, attempt)
        if revision(integration, "HEAD") != candidate or checked_git(
            integration, "status", "--porcelain", "--untracked-files=all"
        ):
            raise ValueError(
                f"{group_id} owner: candidate checkout changed during verification; preserve work and rebuild exact checked source"
            )
        evidence = CandidateEvidence(identity=identity, checks=checks)
        evidence_path = root / attempt / "evidence.json"
        evidence_path.write_text(evidence.to_json(indent=2), encoding="utf-8")
        latest = TaskFile(root, run)
        validate_inputs(latest, identity)
        # Recompute population after checks, since tests may create or remove reaching files.
        latest_ids = {
            task.task_id
            for task in latest.workflow().assignments
            if task.group_id == group_id
        }
        if population != _population(
            latest, latest_ids, integration, changed, lint_command
        ):
            raise ValueError(
                f"{group_id} owner: check scope changed during verification; retain candidate and rerun full checks"
            )
        if not checks.passing:
            latest.set_workflow(
                replace_group(
                    latest.workflow(),
                    group.with_updates(publication=Unpublished(attempt=evidence)),
                )
            )
            latest.save()
            failures = [
                f"{outcome.check_id} owner={next(check.owner or group_id for check in population if check.check_id == outcome.check_id)} {outcome.status} log={outcome.log}"
                for outcome in checks.outcomes
                if outcome.status != "pass"
            ]
            raise ValueError(
                f"{group_id}: candidate failed; published tip unchanged; "
                + "; ".join(failures)
            )
        intent = PublicationIntent(identity=identity, checks=checks)
        persist_intent(latest, group, intent)
        result = reconcile(root, run, group_id, leases)
    finally:
        _leave(integration, run)
    return result
