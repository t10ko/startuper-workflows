"""Discover the actual files claimed by an author, including files absent from its handback."""

from __future__ import annotations

import asyncio
import shlex
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from agentic_workflows.design_records import first_status_word, parse_spec
from agentic_workflows.github_client import GithubPrClient
from agentic_workflows.spec_workflow.bundle import Bundle, approved_digest, canonical
from agentic_workflows.spec_workflow.repository import Repository, git
from agentic_workflows.workflow_queue.publication import (
    Publication,
    get_job,
    unbuilt_specs,
)
from agentic_workflows.workflow_queue.sessions import Child
from agentic_workflows.workflow_queue.state import (
    Item,
    Job,
    Queue,
    check_payload_keys,
    digest,
)


@dataclass(frozen=True)
class Outputs(Child):
    quiescent: bool
    recommended: dict[str, Literal["lean", "implement"]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        super().__post_init__()
        if not isinstance(self.quiescent, bool):
            raise ValueError("quiescent must be a boolean")
        if not isinstance(self.recommended, dict):
            raise ValueError("recommended must be an object")
        for key, mode in self.recommended.items():
            if not isinstance(key, str) or mode not in {"lean", "implement"}:
                raise ValueError(
                    f"recommended[{key!r}] must be 'lean' or 'implement', got {mode!r}"
                )

    @classmethod
    def from_payload(cls, raw: object) -> Outputs:
        data = check_payload_keys(
            raw,
            {"id", "intent", "child", "quiescent"},
            {"recommended"},
            "Outputs",
        )
        return cls(
            id=data["id"],
            intent=data["intent"],
            child=data["child"],
            quiescent=data["quiescent"],
            recommended=dict(data.get("recommended", {})),
        )


def source(repo: Repository, queue: Queue) -> tuple[Bundle, Path] | None:
    receipt = repo.path(queue.parent)
    if not receipt.exists():
        return None
    bundle = Bundle.from_json(receipt.read_bytes())
    return bundle, repo.main if bundle.closed else repo.tree(bundle)


def author_pr(
    repo: Repository, queue: Queue, data: object, client: GithubPrClient | None
) -> dict[str, object]:
    receipt = Publication.from_payload(data)
    job = get_job(queue, receipt)
    if (
        not job.returned
        or job.child != receipt.child
        or not receipt.quiescent
        or not (
            job.item.handoff == "spec-only"
            or "--requirements-only" in shlex.split(job.item.command)
        )
    ):
        raise ValueError(
            "Only a returned spec-only author can finish on an unsealed PR"
        )
    bundle = Bundle.from_json(repo.path(queue.parent).read_bytes())
    actual = asyncio.run((client or GithubPrClient()).inspect_landing(receipt.pr))
    if (
        actual.isCrossRepository
        or actual.state != "OPEN"
        or actual.baseRefName != "main"
        or (actual.headRefName, actual.headRefOid) != (bundle.branch, receipt.head)
        or actual.url.lower()
        != f"https://github.com/{bundle.repository}/pull/{receipt.pr}".lower()
    ):
        raise ValueError("Unsealed PR does not match the author's published revision")
    changed = {f.path for f in actual.files}
    for path in job.artifacts:
        if (
            path not in changed
            or approved_digest(git(repo.main, "show", f"{receipt.head}:{path}"))
            != bundle.members[path].reviewed
        ):
            raise ValueError(
                f"Published spec differs from its reviewed revision: {path}"
            )
    job.pr, job.head, job.publication, job.phase = (
        receipt.pr,
        receipt.head,
        actual.url,
        "complete",
    )
    job.discovery_hold = ""
    return {"state": job.phase, "pr": job.publication}


def register_output(queue: Queue, bundle: Bundle, notice: Outputs) -> None:
    author = queue.jobs[notice.id]
    if (
        not notice.quiescent
        or not author.child
        or author.child != notice.child
        or author.intent != notice.intent
        or author.phase not in {"running", "paused", "complete"}
    ):
        raise ValueError("Only the bound quiescent author can return its outputs")
    if not any(member.writer == notice.id for member in bundle.members.values()):
        raise ValueError("No spec claimed by this writer")
    author.recommendation.update(notice.recommended)
    author.returned = True


def build_for(
    queue: Queue, builds: dict[str, Job], author: Job, path: str
) -> Job | None:
    job = builds.get(path)
    if (
        not job
        and author.item.handoff != "spec-only"
        and "--requirements-only" not in author.item.command.split()
    ):
        mode = author.item.handoff
        if mode == "recommended":
            if path not in author.recommendation:
                author.discovery_hold = f"Missing author recommendation for {path}"
                return None
            mode = author.recommendation[path]
        key = f"build-{digest(path)[:16]}"
        if key in queue.jobs:
            raise ValueError(f"Conflicting job key for {path}")
        command = "/implement --lean" if mode == "lean" else "/implement"
        job = Job(item=Item(id=key, command=f"{command} {path}"))
        queue.jobs[key] = builds[path] = job
    return job


def require_spec(repo: Repository, job: Job, path: str, producer: Job | None) -> None:
    if producer:
        job.discovered_needs.add(producer.item.id)
        if producer.phase != "complete":
            return
    if unbuilt_specs(repo.main, [path]):
        job.discovery_hold = f"missing Built prerequisite on main: {path}"


def finish_authors(
    repo: Repository,
    queue: Queue,
    bundle: Bundle,
    builds: dict[str, Job],
    blockers: dict[str, list[str]],
    dependencies: dict[str, list[str]],
) -> None:
    for key, deps in dependencies.items():
        job = queue.jobs[key]
        job.discovery_hold = "; ".join(blockers[key])
        if job.phase == "waiting" and not job.discovery_hold:
            for path in deps:
                require_spec(repo, job, path, builds.get(path))
    for job in queue.jobs.values():
        if job.returned and job.artifacts:
            if bundle.head and (
                job.item.handoff != "recommended"
                or all(
                    path in job.recommendation or path in builds
                    for path in job.artifacts
                )
            ):
                job.phase = "complete"
                job.discovery_hold = ""
                job.publication = (
                    f"https://github.com/{bundle.repository}/pull/{bundle.pr}"
                )
            elif not job.pr:
                job.phase = "paused"
                job.discovery_hold = (
                    "spec review, recommended build mode or cumulative PR publication"
                )


def hold_cycles(queue: Queue) -> None:
    for job in queue.jobs.values():
        seen: set[str] = set()
        todo = [*job.needs, *job.item.after]
        while todo:
            key = todo.pop()
            if key == job.item.id:
                job.discovery_hold = f"dependency cycle involving {key}"
                break
            if key not in seen:
                seen.add(key)
                pred = queue.jobs[key]
                todo.extend([*pred.needs, *pred.item.after])


def observed_file(folder: Path, path: str, returned: bool) -> Path:
    file = folder / canonical(path)
    if file.resolve() != file.absolute():
        raise ValueError(f"Unexpected symlink for {path}")
    if returned and not file.is_file():
        raise ValueError(f"Returned author is missing its claimed spec {path}")
    return file


def sync_outputs(repo: Repository, queue: Queue, notice: Outputs | None) -> None:
    if notice and (
        notice.id not in queue.jobs or queue.jobs[notice.id].item.mode != "spec"
    ):
        raise ValueError("Output must belong to an author in this queue")
    observed = source(repo, queue)
    if not observed:
        if notice:
            raise ValueError("No shared authoring receipt")
        return
    bundle, folder = observed
    if notice:
        register_output(queue, bundle, notice)
    builds = {path: job for job in queue.jobs.values() for path in job.item.specs}
    blockers: dict[str, list[str]] = {}
    dependencies: dict[str, list[str]] = {}
    for path, member in bundle.members.items():
        author = queue.jobs.get(member.writer)
        if not author or author.item.mode != "spec":
            continue
        file = observed_file(folder, path, author.returned)
        if not file.is_file():
            continue
        data = file.read_bytes()
        author.artifacts[path] = member.reviewed or approved_digest(data)
        if not author.returned:
            continue
        job = build_for(queue, builds, author, path)
        if job:
            reasons = blockers.setdefault(job.item.id, [])
            if not bundle.closed and (
                member.approved != approved_digest(data) or not bundle.head
            ):
                reasons.append(
                    f"approval and sealed spec PR for {path} (review {author.artifacts[path]})"
                )
            if any(
                other.item.mode == "spec" and not other.returned
                for other in queue.jobs.values()
            ):
                reasons.append("remaining authors in the shared spec PR")
            dependencies.setdefault(job.item.id, []).extend(
                parse_spec(path, data.decode()).depends_on
            )
    finish_authors(repo, queue, bundle, builds, blockers, dependencies)


def refresh_builds(repo: Repository, queue: Queue) -> None:
    """Resolve explicit groups already on main or in another session's sealed spec PR."""
    emitted = {path for author in queue.jobs.values() for path in author.artifacts}
    builds = {path: job for job in queue.jobs.values() for path in job.item.specs}
    bundles = repo.bundles() if builds else []
    for job in queue.jobs.values():
        if job.phase != "waiting":
            continue
        if not emitted.intersection(job.item.specs):
            job.discovery_hold = ""
        for path in job.item.specs:
            if path in emitted:
                continue
            sources = [b for b in bundles if not b.closed and path in b.members]
            folder = repo.tree(sources[0]) if sources else repo.main
            doc = folder / canonical(path)
            if len(sources) > 1 or not doc.is_file() or doc.is_symlink():
                job.discovery_hold = f"waiting for an unambiguous reviewed spec: {path}"
                continue
            contents = doc.read_bytes()
            spec = parse_spec(path, contents.decode())
            if (
                (
                    sources
                    and (
                        not sources[0].head
                        or sources[0].members[path].approved
                        != approved_digest(contents)
                    )
                )
                or first_status_word(spec.status) != "Approved"
                or not (spec.readiness or "").startswith("Engineering-ready")
            ):
                job.discovery_hold = (
                    f"waiting for approved engineering-ready spec: {path}"
                )
            for dep in spec.depends_on:
                if not job.discovery_hold:
                    require_spec(repo, job, dep, builds.get(dep))
        if not job.discovery_hold:
            for key in job.item.needs:
                producer = queue.jobs[key]
                if producer.phase == "complete" and (
                    missing := unbuilt_specs(repo.main, producer.item.specs)
                ):
                    job.discovery_hold = (
                        f"missing Built prerequisite on main: {', '.join(missing)}"
                    )
    hold_cycles(queue)
