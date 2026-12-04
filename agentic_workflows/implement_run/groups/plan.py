"""Explicit dependency graphs determine readiness; forecasts never invent edges."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

from agentic_workflows.implement_run.groups.models import (
    Assignment,
    Unpublished,
    WorkflowState,
)
from agentic_workflows.implement_run.groups.source import (
    LOGS,
    WORKTREES,
    checked_git,
    git,
    name,
    revision,
)
from agentic_workflows.implement_run.task_file import TaskFile


def _acyclic(label: str, graph: dict[str, set[str]]) -> None:
    try:
        tuple(TopologicalSorter(graph).static_order())
    except CycleError as error:
        raise ValueError(f"{label} prerequisite cycle: {error}") from error


def graph_problems(state: WorkflowState) -> list[str]:
    sources = {
        task.task_id: {need.task_id for need in task.needs if need.kind == "source"}
        for task in state.assignments
    }
    publications = {group.group_id: set[str]() for group in state.groups}
    for task in state.assignments:
        publications[task.group_id].update(
            need.group_id for need in task.needs if need.kind == "publication"
        )
    problems: list[str] = []
    branches = [task.task_id.lower().replace("-", "") for task in state.assignments]
    if len(branches) != len(set(branches)):
        problems.append(
            "plan owner: task IDs collide as worktree/branch names; choose distinct IDs before dispatch"
        )
    for label, graph in (("source", sources), ("publication", publications)):
        try:
            _acyclic(label, graph)
        except ValueError as error:
            problems.append(
                f"plan owner: {error}; explicitly repair the dependency graph"
            )
    return problems


def provenance_problems(tasks: TaskFile) -> list[str]:
    state = tasks.workflow()
    problems: list[str] = []
    try:
        objects = {state.run_base: state.run_base, state.main_base: state.main_base}
        for member in state.assignments:
            if member.start:
                objects[member.start.base] = member.start.base
                objects[member.start.revision] = member.start.revision
            if member.source:
                prefix = f"refs/implement/{state.run}/{member.task_id}/"
                if not member.source.ref.startswith(prefix):
                    raise ValueError(
                        f"{member.task_id}: foreign source ref {member.source.ref}"
                    )
                objects[member.source.ref] = member.source.revision
        result = git(
            tasks.root,
            "cat-file",
            "--batch-check=%(objectname) %(objecttype)",
            stdin="\n".join(objects) + "\n",
        )
        if result.returncode:
            raise ValueError(result.stderr.strip())
        answers = result.stdout.splitlines()
        if len(answers) != len(objects):
            raise ValueError("Git did not resolve the exact complete source population")
        for (requested, expected), answer in zip(objects.items(), answers, strict=True):
            if answer != f"{expected} commit":
                raise ValueError(
                    f"missing/foreign object or stale reference {requested}"
                )
        for member in state.assignments:
            if (
                member.start
                and member.start.base != member.start.revision
                and git(
                    tasks.root,
                    "merge-base",
                    "--is-ancestor",
                    member.start.base,
                    member.start.revision,
                ).returncode
            ):
                raise ValueError(
                    f"{member.task_id}: start does not contain its pinned base"
                )
    except ValueError as error:
        problems.append(
            f"provenance owner: {error}; recover exact run-owned objects before dispatch"
        )
    return problems


def fingerprint(tasks: TaskFile) -> str:
    """Bind checks to metadata, spec commands and declared topology, not outcomes."""
    state = tasks.workflow()
    material = (
        tasks.plan_text()
        + tasks.field("Profile")
        + tasks.field("Mode")
        + state.run_base
        + state.main_base
    )
    material += json.dumps(tasks.spec_texts(tasks.root), sort_keys=True)
    material += json.dumps(
        [
            (
                task.task_id,
                task.group_id,
                [need.to_dict() for need in task.needs],
            )
            for task in state.assignments
        ],
        sort_keys=True,
    )
    material += json.dumps([(group.group_id, group.reason) for group in state.groups])
    return hashlib.sha256(material.encode()).hexdigest()


def _validate_adopted_start(root: Path, old: Assignment, new: Assignment) -> None:
    if old.start is None or new.start is None or old.start == new.start:
        return
    expected = old.source.revision if old.source else old.start.revision
    contexts = (
        new.start.base,
        *(pin.revision for pin in new.start.sources),
        *(pin.revision for pin in new.start.publications),
    )
    for context in contexts:
        if git(root, "merge-base", "--is-ancestor", context, expected).returncode == 0:
            continue
        merged = git(root, "merge-tree", "--write-tree", expected, context)
        if merged.returncode:
            raise ValueError(
                f"{old.task_id} owner: adopted context conflicts with retained source; preserve checkout and explicitly repair its declared inputs"
            )
        expected = checked_git(
            root,
            "commit-tree",
            merged.stdout.splitlines()[0],
            "-p",
            expected,
            "-p",
            context,
            stdin="Validate declared start context\n",
        )
    actual_tree = checked_git(root, "rev-parse", f"{new.start.revision}^{{tree}}")
    if actual_tree != checked_git(root, "rev-parse", f"{expected}^{{tree}}"):
        raise ValueError(
            f"{old.task_id} owner: adopted start hides unattributed edits; preserve checkout, merge only declared context into the retained start, and keep authored edits above that start"
        )


def _preserve_member(root: Path, run: str, old: Assignment, new: Assignment) -> None:
    if old.start == new.start and old.source == new.source:
        return
    if new.start is None or old.start is None:
        raise ValueError(
            f"{old.task_id} owner: replan cannot drop or invent started provenance"
        )
    checkout = root / WORKTREES / name(run, old.task_id)
    head = revision(checkout, "HEAD")
    retained = old.source.revision if old.source else old.start.revision
    pairs = (
        (old.start.revision, new.start.revision),
        (retained, head),
        (new.start.revision, head),
    )
    if any(
        git(root, "merge-base", "--is-ancestor", first, last).returncode
        for first, last in pairs
    ):
        raise ValueError(
            f"{old.task_id} owner: replacement loses prior work or exact start ancestry; merge context explicitly without reset/rebase/discard"
        )
    if new.source is not None and (
        new.source.revision != head or new.source.start != new.start.revision
    ):
        raise ValueError(
            f"{old.task_id} owner: replacement source is not its exact retained checkout"
        )
    if old.start == new.start and old.source and new.source is None:
        raise ValueError(
            f"{old.task_id} owner: source availability may clear only for an explicit new pinned start"
        )
    _validate_adopted_start(root, old, new)


def _completed_groups(
    tasks: TaskFile, previous: WorkflowState, proposed: WorkflowState
) -> set[str]:
    completed = {
        group.group_id
        for group in previous.groups
        if group.publication.kind in ("published", "legacy-verified")
    }
    for group in previous.groups:
        if group.group_id not in completed:
            continue
        old_members = {
            member.task_id: member
            for member in previous.assignments
            if member.group_id == group.group_id
        }
        new_members = {
            member.task_id: member
            for member in proposed.assignments
            if member.group_id == group.group_id
        }
        if old_members != new_members:
            raise ValueError(
                f"{group.group_id} owner: replan cannot rewrite verified member assignments"
            )
        if group.publication.kind == "published" and any(
            tasks.member_definition(pin.task_id) != pin.definition
            for pin in group.publication.identity.members
        ):
            raise ValueError(
                f"{group.group_id} owner: replan cannot rewrite verified assignment definitions"
            )
    return completed


def replan(
    root: Path, run: str, path: Path, validate: Callable[[TaskFile], None]
) -> str:
    if (
        path.is_absolute()
        or ".." in path.parts
        or not (root / path).resolve().is_relative_to(root.resolve())
    ):
        raise ValueError(
            "plan owner: replacement state must stay inside this installation"
        )
    tasks = TaskFile(root, run)
    previous = tasks.workflow()
    proposed = WorkflowState.from_json((root / path).read_text(encoding="utf-8"))
    if proposed.run != run:
        raise ValueError(
            "plan owner: foreign replacement state; use this run's explicit replan"
        )
    proposed_members = {task.task_id: task for task in proposed.assignments}
    completed = _completed_groups(tasks, previous, proposed)
    for member in previous.assignments:
        if member.task_id not in proposed_members:
            raise ValueError(
                f"{member.task_id} owner: replan cannot drop existing work"
            )
        _preserve_member(root, run, member, proposed_members[member.task_id])
    groups = []
    for group in proposed.groups:
        old = next(
            (item for item in previous.groups if item.group_id == group.group_id), None
        )
        if old and old.publication.kind in ("published", "legacy-verified"):
            if group != old:
                raise ValueError(
                    f"{group.group_id} owner: replan cannot rewrite verified publication"
                )
            groups.append(group)
        else:
            groups.append(group.with_updates(publication=Unpublished()))
    replacement = proposed.with_updates(groups=tuple(groups))
    tasks.set_workflow(replacement)
    validate(tasks)
    digest = fingerprint(tasks)
    if digest != previous.plan_revision:
        old_members = {task.task_id: task for task in previous.assignments}
        repaired = []
        for task in replacement.assignments:
            updated_task = task
            old = old_members.get(task.task_id)
            if (
                old
                and task.group_id not in completed
                and task.start
                and task.start == old.start
                and task.needs
            ):
                updated_task = task.with_updates(
                    state="blocked",
                    refusal="plan changed; explicitly repair or adopt these exact retained input pins",
                )
            repaired.append(updated_task)
        replacement = replacement.with_updates(assignments=tuple(repaired))
    old_json = previous.to_json()
    backup = (
        root
        / LOGS
        / run
        / "plans"
        / f"{previous.plan_revision}-{hashlib.sha256(old_json.encode()).hexdigest()}.json"
    )
    backup.parent.mkdir(parents=True, exist_ok=True)
    if not backup.exists():
        backup.write_text(old_json, encoding="utf-8")
    tasks.set_workflow(replacement.with_updates(plan_revision=digest))
    tasks.save()
    return f"{run}: explicit replan accepted; all source/start history retained and unpublished receipts invalidated"
