"""Durable intent and Git's reference transaction make publication recoverable."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import TYPE_CHECKING

from agentic_workflows.implement_run.groups.models import (
    CandidateIdentity,
    Group,
    PublicationIntent,
    VerifiedPublication,
    WorkflowState,
)
from agentic_workflows.implement_run.groups.plan import fingerprint
from agentic_workflows.implement_run.groups.source import (
    WORKTREES,
    assignment,
    checked_git,
    git,
    name,
    revision,
    source_history,
)
from agentic_workflows.implement_run.task_file import (
    TaskFile,
    owned_paths,
    publication_lock,
)
from agentic_workflows.sizing_profile import SizingProfile

if TYPE_CHECKING:
    from agentic_workflows.implement_run.merge import Leases


def plan_identity(tasks: TaskFile) -> str:
    return hashlib.sha256(
        (tasks.workflow().plan_revision + fingerprint(tasks)).encode()
    ).hexdigest()


def replace_group(state: WorkflowState, group: Group) -> WorkflowState:
    return state.with_updates(
        groups=tuple(
            group if item.group_id == group.group_id else item for item in state.groups
        )
    )


def remote_main(root: Path) -> str | None:
    result = git(
        root,
        "for-each-ref",
        "--format=%(refname) %(objectname)",
        "refs/remotes/origin/main",
    )
    if result.returncode or result.stderr.strip():
        raise ValueError(
            f"Git owner: origin/main lookup failed: {result.stderr.strip()}; repair the repository before publication"
        )
    for line in result.stdout.splitlines():
        ref, _, value = line.partition(" ")
        if ref == "refs/remotes/origin/main":
            return revision(root, value)
    return None


def is_ancestor(root: Path, first: str, last: str) -> bool:
    result = git(root, "merge-base", "--is-ancestor", first, last)
    if result.returncode not in (0, 1):
        raise ValueError(
            f"Git owner: ancestry lookup failed: {result.stderr.strip()}; repair the repository before accounting"
        )
    return result.returncode == 0


def _validate_main(tasks: TaskFile, identity: CandidateIdentity) -> None:
    if revision(tasks.root, "refs/heads/main") != identity.main_base:
        raise ValueError(
            f"{identity.group_id} owner: main advanced; refresh base and verify candidate"
        )
    remote = remote_main(tasks.root)
    if remote is not None and remote != identity.main_base:
        raise ValueError(
            f"{identity.group_id} owner: origin/main advanced; refresh base and verify candidate"
        )


def validate_inputs(
    tasks: TaskFile, identity: CandidateIdentity, *, advanced: bool = False
) -> None:
    state = tasks.workflow()
    if identity.run != state.run or identity.plan_revision != plan_identity(tasks):
        raise ValueError(
            f"{identity.group_id} owner: stale plan/ownership/check scope; explicitly replan and verify retained source"
        )
    if identity.run_base != state.run_base or identity.main_base != state.main_base:
        raise ValueError(
            f"{identity.group_id} owner: stale run/main base; reassemble and verify retained source"
        )
    actual = revision(tasks.root, f"refs/heads/plan/{state.run}")
    expected = identity.candidate if advanced else identity.expected_tip
    if actual != expected:
        raise ValueError(
            f"{identity.group_id} owner: concurrent run reference advanced to {actual}; preserve it and rebuild candidate"
        )
    if not advanced:
        _validate_main(tasks, identity)
    members = {
        task.task_id: task
        for task in state.assignments
        if task.group_id == identity.group_id
    }
    if set(members) != {pin.task_id for pin in identity.members}:
        raise ValueError(
            f"{identity.group_id} owner: stale member population; repair group closure"
        )
    for pin in identity.members:
        member = members[pin.task_id]
        if (
            member.source is None
            or member != pin.assignment
            or tasks.member_definition(member.task_id) != pin.definition
        ):
            raise ValueError(
                f"{pin.task_id} owner: stale source/start pin; preserve source and explicitly replan"
            )
        if revision(tasks.root, member.source.ref) != pin.source:
            raise ValueError(
                f"{pin.task_id} owner: stale immutable source ref; repair provenance"
            )
        if not advanced:
            branch = f"refs/heads/sdd/{name(state.run, pin.task_id)}"
            if revision(tasks.root, branch) != pin.source:
                raise ValueError(
                    f"{pin.task_id} owner: member advanced after source preparation; retain and prepare new source"
                )
            checkout = tasks.root / WORKTREES / name(state.run, pin.task_id)
            if checkout.exists() and checked_git(
                checkout, "status", "--porcelain", "--untracked-files=all"
            ):
                raise ValueError(
                    f"{pin.task_id} owner: active uncommitted work; checkpoint before publication"
                )
        status, reason = tasks.assignment_status(state, member)
        if status == "blocked":
            raise ValueError(f"{pin.task_id} owner: {reason}")


def _advance(tasks: TaskFile, identity: CandidateIdentity) -> None:
    state = tasks.workflow()
    lines = ["start", f"verify refs/heads/main {identity.main_base}"]
    if remote_main(tasks.root) is not None:
        lines.append(f"verify refs/remotes/origin/main {identity.main_base}")
    lines.extend(
        f"verify {task.source.ref} {task.source.revision}"
        for task in state.assignments
        if task.group_id == identity.group_id and task.source
    )
    lines.extend(
        f"verify refs/heads/sdd/{name(state.run, pin.task_id)} {pin.source}"
        for pin in identity.members
    )
    lines += [
        f"update refs/heads/plan/{state.run} {identity.candidate} {identity.expected_tip}",
        "prepare",
        "commit",
        "",
    ]
    checked_git(tasks.root, "update-ref", "--stdin", stdin="\n".join(lines))


def _account(tasks: TaskFile, group: Group) -> None:
    publication = group.publication
    if publication.kind != "published":
        raise ValueError("publication owner: accounting requires its verified receipt")
    if publication.accounted:
        return
    flash = tasks.profile() is SizingProfile.FLASH
    for pin in publication.identity.members:
        member = assignment(tasks.workflow(), pin.task_id)
        original_start = pin.start
        for version in source_history(tasks, member):
            if version.start and is_ancestor(
                tasks.root,
                version.start.revision,
                original_start,
            ):
                original_start = version.start.revision
        row = tasks.task(pin.task_id)
        owned = sorted(owned_paths(row.cells["Owns"]))
        removed = set(
            checked_git(
                tasks.root,
                "diff",
                "--name-only",
                "--diff-filter=D",
                original_start,
                pin.source,
                "--",
                *owned,
            ).splitlines()
        )
        total = 0
        for line in checked_git(
            tasks.root, "diff", "--numstat", original_start, pin.source, "--", *owned
        ).splitlines():
            added, deleted, path = line.split("\t", 2)
            if (
                added.isdigit()
                and deleted.isdigit()
                and (not flash or path not in removed)
            ):
                total += int(added) + int(deleted)
        row.cells["Lines"] = row.cells["Lines"].split("→", 1)[0].strip() + f" → {total}"
        tasks.put(row)
    accounted = publication.with_updates(accounted=True)
    tasks.set_workflow(
        replace_group(tasks.workflow(), group.with_updates(publication=accounted))
    )
    tasks.save()


def _cleanup(tasks: TaskFile, group: Group, leases: Leases) -> None:
    publication = group.publication
    if publication.kind != "published" or publication.cleaned:
        return
    for pin in publication.identity.members:
        checkout = tasks.root / WORKTREES / name(tasks.run, pin.task_id)
        if not checkout.exists():
            continue
        if (
            checked_git(checkout, "symbolic-ref", "--short", "HEAD")
            != f"sdd/{name(tasks.run, pin.task_id)}"
        ):
            raise ValueError(
                f"{pin.task_id} owner: foreign checkout during cleanup; retain all source and repair lease"
            )
        if checked_git(checkout, "status", "--porcelain", "--untracked-files=all"):
            raise ValueError(
                f"{pin.task_id} owner: new work during cleanup; preserve it and reconcile after checkpoint"
            )
        if revision(checkout, "HEAD") != pin.source:
            raise ValueError(
                f"{pin.task_id} owner: source advanced after verified publication; preserve new work before cleanup"
            )
        leases.release(name(tasks.run, pin.task_id), f"plan/{tasks.run}")
    cleaned = publication.with_updates(cleaned=True)
    tasks.set_workflow(
        replace_group(tasks.workflow(), group.with_updates(publication=cleaned))
    )
    tasks.save()


def reconcile(root: Path, run: str, group_id: str, leases: Leases) -> str:
    path = root / "docs/runs/build-runs" / run / "tasks.md"
    with publication_lock(path):
        tasks = TaskFile(root, run)
        group = next(
            (group for group in tasks.workflow().groups if group.group_id == group_id),
            None,
        )
        if group is None:
            raise ValueError(f"plan owner: unknown group {group_id}; repair membership")
        publication = group.publication
        if publication.kind == "legacy-verified":
            return f"{group_id}: previously verified publication {publication.revision}"
        if publication.kind == "unpublished":
            raise ValueError(
                f"{group_id} owner: no passing publication intent; prepare and verify complete group"
            )
        if publication.kind == "intent":
            actual = revision(root, f"refs/heads/plan/{run}")
            advanced = actual == publication.identity.candidate
            validate_inputs(tasks, publication.identity, advanced=advanced)
            if not advanced:
                _advance(tasks, publication.identity)
            verified = VerifiedPublication(
                identity=publication.identity, checks=publication.checks
            )
            group = group.with_updates(publication=verified)
            tasks.set_workflow(replace_group(tasks.workflow(), group))
            tasks.save()
        _account(tasks, group)
        group = next(
            group for group in tasks.workflow().groups if group.group_id == group_id
        )
        _cleanup(tasks, group, leases)
        return f"{group_id}: verified publication {publication.identity.candidate}; every member accepted once"


def persist_intent(tasks: TaskFile, group: Group, intent: PublicationIntent) -> None:
    validate_inputs(tasks, intent.identity)
    tasks.set_workflow(
        replace_group(tasks.workflow(), group.with_updates(publication=intent))
    )
    tasks.save()
