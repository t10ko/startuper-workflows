"""Reserve before calling Desktop; an unacknowledged call can already have a live child."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from agentic_workflows.workflow_queue.desktop import checkout, requested
from agentic_workflows.workflow_queue.publication import Work, get_job, standalone_slug
from agentic_workflows.workflow_queue.state import (
    Decision,
    Job,
    Queue,
    check_nonempty_str,
    check_payload_keys,
    digest,
)

_CHILD_RE = re.compile(r"^local_[A-Za-z0-9-]+$")
_ACCOUNT_RE = re.compile(r"^[a-f0-9]{64}$")


@dataclass(frozen=True)
class Absence(Work):
    inventory_complete: bool
    call_settled: bool

    def __post_init__(self) -> None:
        super().__post_init__()
        if not isinstance(self.inventory_complete, bool) or not isinstance(
            self.call_settled, bool
        ):
            raise ValueError("inventory_complete and call_settled must be booleans")

    @classmethod
    def from_payload(cls, raw: object) -> Absence:
        data = check_payload_keys(
            raw, {"id", "intent", "inventory_complete", "call_settled"}, set(), "Absence"
        )
        return cls(
            id=data["id"],
            intent=data["intent"],
            inventory_complete=data["inventory_complete"],
            call_settled=data["call_settled"],
        )


@dataclass(frozen=True)
class Child(Work):
    child: str

    def __post_init__(self) -> None:
        super().__post_init__()
        if not isinstance(self.child, str) or not _CHILD_RE.fullmatch(self.child):
            raise ValueError(f"Invalid child session id {self.child!r}")

    @classmethod
    def from_payload(cls, raw: object) -> Child:
        data = check_payload_keys(raw, {"id", "intent", "child"}, set(), "Child")
        return cls(id=data["id"], intent=data["intent"], child=data["child"])


@dataclass(frozen=True)
class Receipt(Child):
    parent: str
    name: str
    account: str
    model: str
    effort: str
    cwd: Path
    permission: str
    specialists_available: bool

    def __post_init__(self) -> None:
        super().__post_init__()
        if not isinstance(self.account, str) or not _ACCOUNT_RE.fullmatch(self.account):
            raise ValueError("Receipt.account must be a 64-character lowercase hex digest")
        check_nonempty_str(self.model, "model")
        check_nonempty_str(self.effort, "effort")
        if isinstance(self.cwd, str):
            object.__setattr__(self, "cwd", Path(self.cwd))
        if not isinstance(self.specialists_available, bool):
            raise ValueError("specialists_available must be a boolean")

    @classmethod
    def from_payload(cls, raw: object) -> Receipt:
        data = check_payload_keys(
            raw,
            {
                "id",
                "intent",
                "child",
                "parent",
                "name",
                "account",
                "model",
                "effort",
                "cwd",
                "permission",
                "specialists_available",
            },
            set(),
            "Receipt",
        )
        return cls(
            id=data["id"],
            intent=data["intent"],
            child=data["child"],
            parent=data["parent"],
            name=data["name"],
            account=data["account"],
            model=data["model"],
            effort=data["effort"],
            cwd=Path(data["cwd"]),
            permission=data["permission"],
            specialists_available=data["specialists_available"],
        )


@dataclass(frozen=True)
class Pause(Child):
    quiescent: bool
    reason: str

    def __post_init__(self) -> None:
        super().__post_init__()
        if not isinstance(self.quiescent, bool):
            raise ValueError("quiescent must be a boolean")
        check_nonempty_str(self.reason, "reason")

    @classmethod
    def from_payload(cls, raw: object) -> Pause:
        data = check_payload_keys(
            raw, {"id", "intent", "child", "quiescent", "reason"}, set(), "Pause"
        )
        return cls(
            id=data["id"],
            intent=data["intent"],
            child=data["child"],
            quiescent=data["quiescent"],
            reason=data["reason"],
        )


@dataclass(frozen=True)
class Question(Child):
    question: str
    revision: str
    quiescent: bool

    def __post_init__(self) -> None:
        super().__post_init__()
        check_nonempty_str(self.question, "question")
        check_nonempty_str(self.revision, "revision")
        if not isinstance(self.quiescent, bool):
            raise ValueError("quiescent must be a boolean")

    @classmethod
    def from_payload(cls, raw: object) -> Question:
        data = check_payload_keys(
            raw,
            {"id", "intent", "child", "question", "revision", "quiescent"},
            set(),
            "Question",
        )
        return cls(
            id=data["id"],
            intent=data["intent"],
            child=data["child"],
            question=data["question"],
            revision=data["revision"],
            quiescent=data["quiescent"],
        )


@dataclass(frozen=True)
class Answer(Child):
    revision: str
    answer: str

    def __post_init__(self) -> None:
        super().__post_init__()
        if not isinstance(self.revision, str):
            raise ValueError("revision must be a string")
        check_nonempty_str(self.answer, "answer")

    @classmethod
    def from_payload(cls, raw: object) -> Answer:
        data = check_payload_keys(
            raw, {"id", "intent", "child", "revision", "answer"}, set(), "Answer"
        )
        return cls(
            id=data["id"],
            intent=data["intent"],
            child=data["child"],
            revision=data["revision"],
            answer=data["answer"],
        )


def handle_name(queue: Queue, job: Job) -> str:
    return "oq-" + digest(f"{queue.parent}/{job.item.id}")[:18]


def dispatch(root: Path, queue: Queue, data: object) -> dict[str, object]:
    request = Work.from_payload(data)
    job = get_job(queue, request)
    if job.phase != "launching" or job.issued:
        return {"action": "reconcile", "id": job.item.id, "child": job.child}
    job.issued = True
    model, effort = requested(queue.native, job.item.mode, root)
    if job.child:
        if (model, effort) != (job.model, job.effort):
            raise ValueError("Restore the child's original profile before resuming")
        return {
            "action": "send_message",
            "session_id": job.child,
            "intent": job.intent,
            "message": "Report your effective settings and wait for the parent to rebind before resuming.",
        }
    job.model, job.effort = model, effort
    job.cwd = str(checkout(root, queue.parent, job.item.mode))
    name = handle_name(queue, job)
    background = (
        f"The owner submitted this repository workflow in parent {queue.parent}. "
        "The parent schedules dependencies and records only decisions explicitly answered by the owner. "
        "Use the repository workflow and its own named specialists. Report questions and every output to the parent."
    )
    command = job.item.command + (" --no-land" if job.item.auto_land else "")
    prompt = (
        f"Job {job.item.id}, launch {job.intent}. Wait for the parent to confirm your native identity "
        f"before writing. Then execute the exact command: {command}\n"
        f"Assigned paths: {job.item.writes}. Build admission owner: {queue.parent}/{job.item.id}. "
        "Read the child handoff in .agents/workflows/orchestrate.md."
    )
    if job.item.mode == "lean" and not job.item.specs:
        prompt += f" For standalone /lean, use the reserved run slug {standalone_slug(queue, job)}."
    return {
        "action": "start_session",
        "arguments": {
            "name": name,
            "title": job.title,
            "prompt": prompt,
            "background": background,
            "initiation": "user_asked",
            "context": "fresh",
            "target": "local",
            "cwd": job.cwd,
            "use_worktree": False,
            "wake_when_done": True,
            "model": job.model,
            "effort": job.effort,
        },
    }


def absent(queue: Queue, data: object) -> dict[str, object]:
    absence = Absence.from_payload(data)
    job = get_job(queue, absence)
    if (
        job.phase != "launching"
        or job.child
        or not (absence.inventory_complete and absence.call_settled)
    ):
        raise ValueError("No definitive absence for the unresolved launch")
    job.phase = "waiting"
    job.issued = False
    job.early = False
    return {"state": job.phase, "child": job.child}


def bind(queue: Queue, data: object) -> dict[str, object]:
    receipt = Receipt.from_payload(data)
    job = get_job(queue, receipt)
    if (
        job.phase not in {"launching", "running"}
        or not job.issued
        or (
            receipt.parent != queue.parent
            or receipt.name != handle_name(queue, job)
            or receipt.child == queue.parent
            or (job.child and job.child != receipt.child)
            or any(
                other is not job and other.child == receipt.child
                for other in queue.jobs.values()
            )
        )
    ):
        raise ValueError(
            "Native parent, handle, or child identity differs from the launch"
        )
    if (queue.native.account, job.model, job.effort, Path(job.cwd)) != (
        receipt.account,
        receipt.model,
        receipt.effort,
        receipt.cwd,
    ):
        raise ValueError("Effective profile or principal changed on resume")
    if (
        receipt.permission != queue.native.permission
        or not receipt.specialists_available
    ):
        raise ValueError("Child permissions or required specialist tools differ")
    job.child = receipt.child
    if job.early:
        job.phase, job.issued = "waiting", False
    else:
        job.phase = "running"
    job.pause_reason = ""
    return {"state": job.phase, "child": job.child}


def question(queue: Queue, data: object) -> dict[str, object]:
    entry = Question.from_payload(data)
    job = get_job(queue, entry)
    if job.child != entry.child or job.phase not in {"running", "paused"}:
        raise ValueError("Question must come from this job's bound child")
    if job.decision and job.decision.revision == entry.revision:
        if job.decision.question != entry.question:
            raise ValueError("A changed question needs a new revision")
    else:
        if entry.revision in job.superseded:
            raise ValueError("Revision has already been superseded")
        if job.decision:
            job.superseded.add(job.decision.revision)
        job.decision = Decision(question=entry.question, revision=entry.revision)
    if entry.quiescent:
        job.phase, job.pause_reason = "paused", "owner decision"
    return {"state": job.phase, "child": job.child}


def answer(queue: Queue, data: object) -> dict[str, object]:
    entry = Answer.from_payload(data)
    job = get_job(queue, entry)
    decision = job.decision
    if (
        job.child != entry.child
        or not decision
        or decision.revision != entry.revision
        or not entry.answer.strip()
        or (decision.answer and decision.answer != entry.answer)
    ):
        raise ValueError(
            "An explicit answer must match the outstanding child and revision"
        )
    decision.answer = entry.answer
    if job.phase == "paused" and job.pause_reason == "owner decision":
        job.phase, job.issued, job.pause_reason = "waiting", False, ""
    return {"state": job.phase, "child": job.child}


def paused(queue: Queue, data: object) -> dict[str, object]:
    pause = Pause.from_payload(data)
    job = get_job(queue, pause)
    if (
        not pause.quiescent
        or job.child != pause.child
        or job.phase not in {"running", "launching", "paused"}
    ):
        raise ValueError("The exact child must be quiescent before releasing its slot")
    job.phase, job.pause_reason = "paused", pause.reason
    return {"state": job.phase, "child": job.child}


def resume(queue: Queue, data: object) -> dict[str, object]:
    entry = Child.from_payload(data)
    job = get_job(queue, entry)
    if (
        job.child != entry.child
        or job.phase != "paused"
        or job.returned
        or (job.decision and not job.decision.answer)
    ):
        raise ValueError("Resume requires the existing paused child")
    job.phase, job.issued, job.pause_reason = "waiting", False, ""
    return {"state": job.phase, "child": job.child}


def session_event(
    root: Path, queue: Queue, action: str, data: object
) -> dict[str, object]:
    if action == "dispatch":
        return dispatch(root, queue, data)
    handlers = {
        "absent": absent,
        "bind": bind,
        "question": question,
        "answer": answer,
        "paused": paused,
        "resume": resume,
    }
    return handlers[action](queue, data)
