"""Keep publication, landing ownership and verified closeout distinct across restarts."""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from pathlib import Path

from agentic_workflows.design_records import parse_spec
from agentic_workflows.git_checkout_resolution import AGENT_WORKTREE_ROOT
from agentic_workflows.github_client import GithubPrClient, LandingPullRequest
from agentic_workflows.implement_run.admission import admit
from agentic_workflows.spec_workflow.repository import git
from agentic_workflows.workflow_queue.state import (
    Job,
    Queue,
    check_key,
    check_nonempty_str,
    check_payload_keys,
    digest,
)
from agentic_workflows.worktree_capacity import parse_worktree_list

_BRANCH_RE = re.compile(r"^(?:plan|agent)/[a-zA-Z0-9][a-zA-Z0-9._/-]*$")
_HEAD_RE = re.compile(r"^[a-f0-9]{40}$")


def _check_pr(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError("pr must be a positive integer")
    return value


def _check_head(value: object) -> str:
    if not isinstance(value, str) or not _HEAD_RE.fullmatch(value):
        raise ValueError("head must be a 40-character lowercase hex SHA")
    return value


@dataclass(frozen=True)
class Target:
    id: str

    def __post_init__(self) -> None:
        check_key(self.id, "id")

    @classmethod
    def from_payload(cls, raw: object) -> Target:
        data = check_payload_keys(raw, {"id"}, set(), "Target")
        return cls(id=data["id"])


@dataclass(frozen=True)
class Work(Target):
    intent: str

    def __post_init__(self) -> None:
        super().__post_init__()
        check_nonempty_str(self.intent, "intent")

    @classmethod
    def from_payload(cls, raw: object) -> Work:
        data = check_payload_keys(raw, {"id", "intent"}, set(), "Work")
        return cls(id=data["id"], intent=data["intent"])


@dataclass(frozen=True)
class Checkpoint(Work):
    branch: str

    def __post_init__(self) -> None:
        super().__post_init__()
        if not isinstance(self.branch, str) or not _BRANCH_RE.fullmatch(self.branch):
            raise ValueError(f"Invalid branch {self.branch!r}")

    @classmethod
    def from_payload(cls, raw: object) -> Checkpoint:
        data = check_payload_keys(raw, {"id", "intent", "branch"}, set(), "Checkpoint")
        return cls(id=data["id"], intent=data["intent"], branch=data["branch"])


@dataclass(frozen=True)
class Publication(Work):
    pr: int
    head: str
    child: str
    quiescent: bool

    def __post_init__(self) -> None:
        super().__post_init__()
        _check_pr(self.pr)
        _check_head(self.head)
        if not isinstance(self.child, str):
            raise ValueError("child must be a string")
        if not isinstance(self.quiescent, bool):
            raise ValueError("quiescent must be a boolean")

    @classmethod
    def from_payload(cls, raw: object) -> Publication:
        data = check_payload_keys(
            raw, {"id", "intent", "pr", "head", "child", "quiescent"}, set(), "Publication"
        )
        return cls(
            id=data["id"],
            intent=data["intent"],
            pr=data["pr"],
            head=data["head"],
            child=data["child"],
            quiescent=data["quiescent"],
        )


@dataclass(frozen=True)
class Landed(Target):
    """The parent takes these pins from the completed landing report."""

    pr: int
    head: str

    def __post_init__(self) -> None:
        super().__post_init__()
        _check_pr(self.pr)
        _check_head(self.head)

    @classmethod
    def from_payload(cls, raw: object) -> Landed:
        data = check_payload_keys(raw, {"id", "pr", "head"}, set(), "Landed")
        return cls(id=data["id"], pr=data["pr"], head=data["head"])


@dataclass(frozen=True)
class LandingHold(Target):
    reason: str

    def __post_init__(self) -> None:
        super().__post_init__()
        check_nonempty_str(self.reason, "reason")

    @classmethod
    def from_payload(cls, raw: object) -> LandingHold:
        data = check_payload_keys(raw, {"id", "reason"}, set(), "LandingHold")
        return cls(id=data["id"], reason=data["reason"])


def get_job(queue: Queue, target: Target) -> Job:
    if target.id not in queue.jobs:
        raise ValueError(f"Unknown job {target.id}")
    job = queue.jobs[target.id]
    if isinstance(target, Work) and job.intent != target.intent:
        raise ValueError("Launch identity has changed")
    return job


def next_landing(queue: Queue, *, reserve: bool = False) -> dict[str, object]:
    for phase in ("landing", "open"):
        for job in queue.jobs.values():
            if job.phase == phase and job.landing_due:
                action = "resume-landing" if phase == "landing" else "land"
                if reserve:
                    job.phase = "landing"
                return {
                    "action": action,
                    "id": job.item.id,
                    "pr": job.pr,
                    "head": job.head,
                }
    manual_closeouts = [
        {"id": job.item.id, "pr": job.pr, "head": job.head}
        for job in queue.jobs.values()
        if job.manual_closeout_reason
    ]
    if manual_closeouts:
        return {"action": "wait", "manual_closeouts": manual_closeouts}
    return {"action": "wait"}


def standalone_slug(queue: Queue, job: Job) -> str:
    return "queue-" + digest(f"{queue.parent}/{job.item.id}")[:18]


def checkpoint_branch(root: Path, queue: Queue, data: object) -> dict[str, object]:
    checkpoint = Checkpoint.from_payload(data)
    job = get_job(queue, checkpoint)
    if job.item.mode == "spec" or job.phase != "running" or not job.child:
        raise ValueError("Only a live code job can bind its branch")
    if (
        ".." in checkpoint.branch
        or (job.branch and job.branch != checkpoint.branch)
        or any(
            other is not job and other.branch == checkpoint.branch
            for other in queue.jobs.values()
        )
    ):
        raise ValueError("Branch already bound or invalid")
    managed = (root / AGENT_WORKTREE_ROOT).resolve()
    entries = parse_worktree_list(git(root, "worktree", "list", "--porcelain").decode())
    if not any(
        entry.branch == checkpoint.branch and entry.path.resolve().parent == managed
        for entry in entries
    ):
        raise ValueError("Branch is not checked out in a managed build worktree")
    if job.item.specs:
        slug = admit(root, list(map(Path, job.item.specs))).slug
        prefix = "agent" if job.item.mode == "lean" else "plan"
        if checkpoint.branch != f"{prefix}/{slug}":
            raise ValueError("Branch does not match the admitted group")
    elif checkpoint.branch != f"agent/{standalone_slug(queue, job)}":
        raise ValueError("Branch differs from this standalone job's reserved branch")
    job.branch = checkpoint.branch
    return {"branch": job.branch}


def hold_landing(queue: Queue, action: str, data: object) -> dict[str, object]:
    target: Target = (
        LandingHold.from_payload(data)
        if action == "landing-hold"
        else Target.from_payload(data)
    )
    job = get_job(queue, target)
    if job.phase not in {"open", "landing"} or not job.item.auto_land:
        raise ValueError("Only a pending queue-owned landing can be held")
    job.landing_hold = target.reason if isinstance(target, LandingHold) else ""
    return {"id": job.item.id, "reason": job.landing_hold}


def require_merged(root: Path, actual: LandingPullRequest) -> None:
    if actual.state != "MERGED" or not actual.mergeCommit:
        raise ValueError("PR is not confirmed merged")
    git(root, "merge-base", "--is-ancestor", actual.mergeCommit.oid, "refs/heads/main")


def unbuilt_specs(root: Path, specs: list[str]) -> list[str]:
    """Only committed main can supply code to a later build."""
    if not specs:
        return []
    tracked = (
        git(root, "ls-tree", "-z", "--name-only", "refs/heads/main", "--", *specs)
        .decode()
        .split("\0")
    )
    return [
        path
        for path in specs
        if path not in tracked
        or not parse_spec(
            path, git(root, "show", f"refs/heads/main:{path}").decode()
        ).is_built
    ]


def publishing_child(queue: Queue, publication: Publication) -> Job:
    job = get_job(queue, publication)
    if (
        not job.branch
        or not publication.quiescent
        or job.child != publication.child
        or job.phase not in {"running", "open", "landing", "complete"}
    ):
        raise ValueError("Missing live build checkpoint")
    if job.pr and (job.pr, job.head) != (publication.pr, publication.head):
        raise ValueError("Publication differs from the saved receipt")
    return job


def observe(
    root: Path, queue: Queue, action: str, data: object, client: GithubPrClient | None
) -> dict[str, object]:
    if action in {"landing-hold", "retry-landing"}:
        return hold_landing(queue, action, data)
    if action == "checkpoint":
        return checkpoint_branch(root, queue, data)
    if action == "publish":
        publication = Publication.from_payload(data)
        job = publishing_child(queue, publication)
        number, head = publication.pr, publication.head
    else:
        closeout = Landed.from_payload(data)
        job = get_job(queue, closeout)
        if (
            job.item.mode == "spec"
            or job.phase not in {"open", "landing", "complete"}
            or (closeout.pr, closeout.head) != (job.pr, job.head)
        ):
            raise ValueError("Landing report differs from the verified code PR receipt")
        number, head = job.pr, job.head
    actual = asyncio.run((client or GithubPrClient()).inspect_landing(number))
    if (
        actual.number != number
        or actual.isCrossRepository
        or actual.isDraft
        or actual.baseRefName != "main"
        or (actual.headRefName, actual.headRefOid) != (job.branch, head)
    ):
        raise ValueError("GitHub PR repository, branch, base or verified head differs")
    if actual.state not in {"OPEN", "MERGED"}:
        raise ValueError(f"PR is {actual.state}")
    if action == "landed" or job.phase == "complete":
        require_merged(root, actual)
        job.phase = "complete"
        job.landing_hold = ""
    elif actual.state == "MERGED":
        job.phase = "landing"
    elif job.phase != "landing":
        job.phase = "open"
    job.pr, job.head, job.publication = number, head, actual.url
    if action == "landed":
        return {
            "state": job.phase,
            "url": actual.url,
            "unbuilt_specs": unbuilt_specs(root, job.item.specs),
        }
    return {"state": job.phase, "url": actual.url}
