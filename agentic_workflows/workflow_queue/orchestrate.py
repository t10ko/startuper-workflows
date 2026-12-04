"""Run repository workflows in native Claude Desktop child sessions."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from agentic_workflows.file_io import write_text_atomic
from agentic_workflows.github_client import GithubPrClient, GithubPrClientError
from agentic_workflows.spec_workflow.repository import Repository
from agentic_workflows.usage_guard import Verdict
from agentic_workflows.workflow_queue.desktop import (
    Native,
    profiles,
    requested,
    require_inbound_messages,
)
from agentic_workflows.workflow_queue.handoff import (
    Outputs,
    author_pr,
    refresh_builds,
    sync_outputs,
)
from agentic_workflows.workflow_queue.publication import (
    Work,
    get_job,
    next_landing,
    observe,
)
from agentic_workflows.workflow_queue.quota import DesktopReading
from agentic_workflows.workflow_queue.sessions import Child, handle_name, session_event
from agentic_workflows.workflow_queue.state import (
    Item,
    Job,
    Plan,
    Queue,
    check_key,
    check_payload_keys,
    check_str_list,
    digest,
)
from agentic_workflows.workflow_queue.timer import DesktopTimer, Driver
from agentic_workflows.workflow_queue.wake import listen, tick
from agentic_workflows.worktree_capacity import (
    capacity_lock,
    load_max_concurrent_worktrees,
    resolve_config_path,
)


@dataclass(frozen=True)
class Scope:
    id: str
    writes: list[str]

    def __post_init__(self) -> None:
        check_key(self.id, "id")
        if not self.writes:
            raise ValueError("Scope.writes must be non-empty")

    @classmethod
    def from_payload(cls, raw: object) -> Scope:
        data = check_payload_keys(raw, {"id", "writes"}, set(), "Scope")
        return cls(
            id=data["id"],
            writes=check_str_list(data["writes"], "writes"),
        )


def _parse_hook_session_id(raw: bytes) -> str:
    data = json.loads(raw)
    if not isinstance(data, dict) or not isinstance(data.get("session_id"), str):
        raise ValueError("Hook payload requires string 'session_id'")
    return data["session_id"]


@dataclass(frozen=True)
class Runtime:
    root: Path
    directory: Path
    parent: str
    transcript: str
    host: str
    client: GithubPrClient | None = None
    driver: Driver | None = None
    home: Path = field(default_factory=Path.home)

    @property
    def timer(self) -> Driver:
        return self.driver or DesktopTimer(self.root)

    @property
    def file(self) -> Path:
        return self.directory / f"{digest(self.parent)}.json"

    def validate_scope(self, item: Item) -> None:
        for value in [*item.writes, *item.specs]:
            target = (self.root / value).resolve()
            if (
                not target.is_relative_to(self.root.resolve())
                or target != self.root.resolve() / value
            ):
                raise ValueError(
                    f"{item.id}: use the actual in-checkout path for {value}"
                )


def wake(runtime: Runtime) -> dict[str, object]:
    return tick(runtime.file, runtime.timer)


def control_timer(
    runtime: Runtime, queue: Queue, action: str, data: object
) -> dict[str, object]:
    timer = runtime.timer
    if action == "arm":
        timer.install(queue.parent)
        queue.watch.armed = True
        return {"state": queue.watch.reason}
    if action == "usage":
        if not queue.watch.armed:
            raise ValueError("Arm the workflow alarm first")
        try:
            reading = DesktopReading.from_payload(data)
        except ValueError as exc:
            queue.watch.refuse(
                f"Unreadable Desktop usage reading ({exc}); read get_usage again",
                timer.clock(),
            )
        else:
            queue.watch.read(reading, timer.clock())
        due = queue.watch.due
        return {"state": queue.watch.reason, "due": due.isoformat() if due else None}
    if any(
        job.phase != "complete" and not (job.phase == "open" and not job.item.auto_land)
        for job in queue.jobs.values()
    ):
        raise ValueError("The queue still owns unfinished work")
    runtime.timer.remove(queue.parent)
    queue.watch.armed = False
    return {"state": "complete"}


def refresh_profiles(queue: Queue, root: Path | None = None) -> None:
    for candidate in queue.jobs.values():
        if candidate.phase == "waiting":
            try:
                requested(queue.native, candidate.item.mode, root)
                candidate.profile_hold = ""
            except ValueError as exc:
                candidate.profile_hold = str(exc)


def launch(job: Job) -> dict[str, object]:
    return {
        "action": "launch",
        "id": job.item.id,
        "intent": job.intent,
        "command": job.item.command,
        "mode": job.item.mode,
        "child": job.child,
    }


def next_action(runtime: Runtime, queue: Queue) -> dict[str, object]:
    queue.watch.signal = None
    refresh_profiles(queue, runtime.root)
    capacity = load_max_concurrent_worktrees(resolve_config_path(runtime.root))
    job = queue.next_job(capacity)
    return launch(job) if job else next_landing(queue, reserve=True)


def early_action(queue: Queue, root: Path | None = None) -> dict[str, object]:
    refresh_profiles(queue, root)
    job = queue.early_job()
    return launch(job) if job else {"action": "wait", "reason": "no job to start early"}


def assign_scope(runtime: Runtime, queue: Queue, data: object) -> dict[str, object]:
    assignment = Scope.from_payload(data)
    job = queue.jobs[assignment.id]
    if job.phase != "waiting" or job.child or job.issued:
        raise ValueError("Scope is already in use")
    previous = list(job.item.writes)
    job.item.writes = assignment.writes
    try:
        job.item.validate()
        runtime.validate_scope(job.item)
    except ValueError:
        job.item.writes = previous
        raise
    return {"id": assignment.id}


def status(queue: Queue) -> dict[str, object]:
    return {
        "parent": queue.parent,
        "usage": queue.watch.to_dict(),
        "next_landing": next_landing(queue),
        "jobs": {
            k: {
                "command": v.item.command,
                "state": v.phase,
                "title": v.title,
                "waiting_for": queue.reason(v),
                "artifacts": v.artifacts,
                "pr": v.publication,
                "head": v.head,
                "model": v.model,
                "effort": v.effort,
                "landing_hold": v.landing_hold,
                "decision": v.decision.to_dict() if v.decision else None,
                "name": handle_name(queue, v),
                "intent": v.intent,
                "issued": v.issued,
                "child": v.child,
                "branch": v.branch,
            }
            for k, v in queue.jobs.items()
        },
    }


def admission_gate(
    runtime: Runtime, queue: Queue, action: str, data: object
) -> dict[str, object] | None:
    if action not in {"next", "early", "dispatch", "resume", "authorize"}:
        return None
    if action == "dispatch":
        require_inbound_messages(runtime.root, runtime.home)
    if stopped := queue.stop_jobs():
        return {
            "action": "stop",
            "children": [j.child or handle_name(queue, j) for j in stopped],
            "reason": (
                queue.watch.reason
                if queue.watch.verdict == Verdict.STOP
                else "model subscription window exhausted"
            ),
        }
    if not queue.watch.allowed(runtime.timer.clock()):
        reason = queue.watch.reason
        if queue.watch.verdict == Verdict.OK:
            reason = "Usage reading is stale; read Desktop's get_usage and submit it with usage"
        return {"action": "wait", "reason": reason}
    families = profiles(runtime.root)
    if action not in {"next", "early"}:
        target = (
            Work.from_payload(data)
            if action == "dispatch"
            else Child.from_payload(data)
        )
        job = get_job(queue, target)
        if queue.watch.model_verdict(families[job.item.mode][0]) != Verdict.OK:
            return {"action": "wait", "reason": "model subscription window"}
    return None


def route(
    runtime: Runtime, queue: Queue, action: str, data: object
) -> dict[str, object]:
    if action in {"arm", "usage", "finish"}:
        return control_timer(runtime, queue, action, data)
    if action == "host":
        evidence = Native.from_payload(data)
        if (evidence.account, evidence.permission) != (
            queue.native.account,
            queue.native.permission,
        ):
            raise ValueError(
                "Restore the original authorized account and permission mode"
            )
        queue.native = evidence
        return {"parent": queue.parent}
    if hold := admission_gate(runtime, queue, action, data):
        return hold
    if action == "authorize":
        receipt = Child.from_payload(data)
        job = get_job(queue, receipt)
        if (
            job.child != receipt.child
            or job.phase != "running"
            or (job.decision and not job.decision.answer)
        ):
            raise ValueError(
                "Bind and resolve the exact child's outstanding decision before work"
            )
        return {"action": "begin", "child": job.child}
    if action in {"next", "early"}:
        return (
            next_action(runtime, queue)
            if action == "next"
            else early_action(queue, runtime.root)
        )
    if action in {
        "dispatch",
        "absent",
        "bind",
        "paused",
        "resume",
        "question",
        "answer",
    }:
        return session_event(runtime.root, queue, action, data)
    if action in {"checkpoint", "publish", "landed", "landing-hold", "retry-landing"}:
        return observe(runtime.root, queue, action, data, runtime.client)
    if action == "author-pr":
        return author_pr(Repository(runtime.root), queue, data, runtime.client)
    if action == "outputs":
        return {
            "outputs": {k: v.artifacts for k, v in queue.jobs.items() if v.artifacts}
        }
    if action == "scope":
        return assign_scope(runtime, queue, data)
    raise ValueError(f"Unknown queue action {action}")


def load_queue(runtime: Runtime, plan: Plan | None) -> Queue:
    if runtime.file.exists():
        queue = Queue.from_json(runtime.file.read_bytes())
        if (queue.parent, queue.transcript) != (runtime.parent, runtime.transcript):
            raise ValueError("The queue belongs to a different Desktop session")
    elif plan:
        queue = Queue(
            parent=runtime.parent,
            transcript=runtime.transcript,
            native=plan.native,
            submission=digest(plan.submission_json()),
            jobs={i.id: Job(item=i) for i in plan.items},
        )
    else:
        raise ValueError("No saved queue for this parent")
    return queue


def execute(runtime: Runtime, action: str, data: object) -> dict[str, object]:
    if (
        runtime.host != "claude-desktop"
        or not re.fullmatch(r"local_[A-Za-z0-9-]{1,64}", runtime.parent)
        or not runtime.transcript
    ):
        raise ValueError(
            "Open /orchestrate in a local Claude Code Desktop parent with native child sessions"
        )
    plan = Plan.from_payload(data) if action == "submit" else None
    if plan:
        for item in plan.items:
            runtime.validate_scope(item)
    runtime.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    with capacity_lock(runtime.directory / "queue.lock"):
        queue = load_queue(runtime, plan)
        if action in {"next", "status", "outputs"}:
            for current in queue.jobs.values():
                if current.phase == "waiting":
                    current.discovered_needs.clear()
        if action in {"outputs", "next", "status"} and (
            action == "outputs" or any(job.artifacts for job in queue.jobs.values())
        ):
            sync_outputs(
                Repository(runtime.root),
                queue,
                Outputs.from_payload(data) if action == "outputs" else None,
            )
        if action in {"next", "status"}:
            refresh_builds(Repository(runtime.root), queue)
        if plan:
            if (
                queue.native.account != plan.native.account
                or queue.submission != digest(plan.submission_json())
            ):
                raise ValueError(
                    "This parent already owns a different submission or account"
                )
            result: dict[str, object] = {"parent": queue.parent}
        elif action == "status":
            return status(queue)
        else:
            result = route(runtime, queue, action, data)
        write_text_atomic(runtime.file, queue.to_json())
        return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action")
    parser.add_argument("--parent", default="")
    parser.add_argument(
        "--input", type=Path, help="JSON request in a local scratch file"
    )
    args = parser.parse_args(argv)
    if (
        args.action == "listen"
        and os.environ.get("CLAUDE_CODE_ENTRYPOINT") != "claude-desktop"
    ):
        return 0
    try:
        repo = Repository(Path.cwd())
        runtime = Runtime(
            repo.main,
            repo.state.parent / "workflow-queues",
            args.parent,
            os.environ.get("CLAUDE_CODE_SESSION_ID", ""),
            os.environ.get("CLAUDE_CODE_ENTRYPOINT", ""),
        )
        if args.action == "listen":
            return listen(
                runtime.directory,
                _parse_hook_session_id(sys.stdin.buffer.read()),
            )
        data = json.loads(args.input.read_bytes()) if args.input else {}
        result = (
            wake(runtime)
            if args.action == "wake"
            else execute(runtime, args.action, data)
        )
        sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
        return 0
    except (
        OSError,
        ValueError,
        GithubPrClientError,
        subprocess.SubprocessError,
    ) as exc:
        sys.stderr.write(f"{exc}\n")
        return 1
