"""The queue owns outstanding work; Git and Desktop own the evidence that finishes it."""

from __future__ import annotations

import hashlib
import json
import re
import shlex
import unicodedata
from dataclasses import dataclass, field
from graphlib import CycleError, TopologicalSorter
from itertools import combinations
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from agentic_workflows.spec_workflow.bundle import canonical
from agentic_workflows.spec_workflow.handoff import select
from agentic_workflows.usage_guard import Verdict
from agentic_workflows.workflow_queue.desktop import Native, profiles
from agentic_workflows.workflow_queue.quota import Watch

KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,79}$")
Mode = Literal["implement", "lean", "spec"]
Phase = Literal[
    "waiting", "launching", "running", "paused", "open", "landing", "complete"
]
PHASES = frozenset(
    {"waiting", "launching", "running", "paused", "open", "landing", "complete"}
)
HANDOFFS = frozenset({"recommended", "implement", "lean", "spec-only"})

# Emoji icons, because the owner's sidebar draws them all at one size, unlike
# plain text symbols. A waiting job has a session only once its child is
# started early and parked.
STATUS_ICONS: dict[Phase, str] = {
    "waiting": "🅿️",
    "launching": "▶️",
    "running": "▶️",
    "paused": "⏸️",
    "open": "⬆️",
    "landing": "⬆️",
    "complete": "✅",
}


def check_payload_keys(
    raw: object, required: set[str], optional: set[str], name: str
) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError(f"{name} must be a JSON object")
    unknown = set(raw) - (required | optional)
    if unknown:
        raise ValueError(f"{name} has unexpected fields: {sorted(unknown)}")
    missing = required - set(raw)
    if missing:
        raise ValueError(f"{name} missing required fields: {sorted(missing)}")
    return raw


def check_key(value: object, label: str = "id") -> str:
    if not isinstance(value, str) or not KEY_RE.fullmatch(value):
        raise ValueError(f"{label} {value!r} does not match key pattern")
    return value


def check_nonempty_str(value: object, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{label} must be a non-empty string")
    return value


def check_str_list(value: object, label: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError(f"{label} must be a list of strings")
    return list(value)


@dataclass
class Item:
    id: str
    command: str
    writes: list[str] = field(default_factory=list)
    after: list[str] = field(default_factory=list)
    needs: list[str] = field(default_factory=list)
    handoff: Literal["recommended", "implement", "lean", "spec-only"] = "recommended"

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        check_key(self.id, "id")
        check_nonempty_str(self.command, "command")
        if self.handoff not in HANDOFFS:
            raise ValueError(f"Unsupported handoff mode {self.handoff!r}")
        for key in (*self.after, *self.needs):
            check_key(key, "predecessor")
        _ = self.mode
        args = shlex.split(self.command)
        if args[0] == "/implement":
            invalid = {p for p in args[1:] if p.startswith("--")} - {
                "--lean",
                "--no-land",
                "--allow-stop",
                "--allow-ask",
                "--allow-defer",
            }
            if invalid:
                raise ValueError(f"Unknown /implement option: {sorted(invalid)}")
            select(self.specs, [])
        for path in self.writes:
            canonical(path)

    @property
    def mode(self) -> Mode:
        parts = shlex.split(self.command)
        if not parts[1:] or parts[0] not in {"/spec", "/lean", "/implement"}:
            raise ValueError(
                f"{self.id}: expected /spec, /lean or /implement and its arguments"
            )
        if parts[0] == "/spec":
            return "spec"
        if parts[0] == "/lean" or "--lean" in parts[1:]:
            return "lean"
        return "implement"

    @property
    def specs(self) -> list[str]:
        parts = shlex.split(self.command)
        if parts[0] != "/implement":
            return []
        return [
            canonical(arg).as_posix() for arg in parts[1:] if not arg.startswith("--")
        ]

    @property
    def auto_land(self) -> bool:
        return self.mode != "spec" and "--no-land" not in shlex.split(self.command)[1:]

    @property
    def name(self) -> str:
        """The work in plain words: each spec's file name without its date, else the command's words."""
        if self.specs:
            text = " + ".join(
                Path(spec).stem.split("-", 3)[-1].replace("-", " ")
                if Path(spec).stem[:4].isdigit()
                else Path(spec).stem.replace("-", " ")
                for spec in self.specs
            )
        else:
            args = shlex.split(self.command)[1:]
            text = " ".join(arg for arg in args if not arg.startswith("--"))
        text = text or self.id
        return text[:1].upper() + text[1:]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "command": self.command,
            "writes": list(self.writes),
            "after": list(self.after),
            "needs": list(self.needs),
            "handoff": self.handoff,
        }

    @classmethod
    def from_payload(cls, raw: object) -> Item:
        data = check_payload_keys(
            raw,
            {"id", "command"},
            {"writes", "after", "needs", "handoff"},
            "Item",
        )
        return cls(
            id=data["id"],
            command=data["command"],
            writes=check_str_list(data.get("writes", []), "writes"),
            after=check_str_list(data.get("after", []), "after"),
            needs=check_str_list(data.get("needs", []), "needs"),
            handoff=data.get("handoff", "recommended"),
        )


@dataclass
class Plan:
    native: Native
    items: list[Item]

    def __post_init__(self) -> None:
        if not self.items:
            raise ValueError("Plan.items must be non-empty")
        keys = {item.id for item in self.items}
        if len(keys) != len(self.items):
            raise ValueError("Duplicate job ID")
        authors = {i.id for i in self.items if i.mode == "spec"}
        specs: set[str] = set()
        graph: TopologicalSorter[str] = TopologicalSorter()
        for item in self.items:
            edges = {*item.after, *item.needs}
            if other := edges - keys:
                raise ValueError(f"{item.id}: unknown predecessor {sorted(other)}")
            if authors.intersection(item.needs):
                raise ValueError(
                    f"{item.id}: needs requires a code-producing predecessor; use after for an author"
                )
            if specs.intersection(item.specs):
                raise ValueError(
                    f"{item.id}: conflicting explicit implementation group"
                )
            specs.update(item.specs)
            graph.add(item.id, *edges)
        try:
            graph.prepare()
        except CycleError as exc:
            raise ValueError(f"Dependency cycle: {exc.args[1]}") from exc

    def submission_json(self) -> str:
        return json.dumps(
            {"items": [item.to_dict() for item in self.items]},
            sort_keys=True,
        )

    @classmethod
    def from_payload(cls, raw: object) -> Plan:
        data = check_payload_keys(raw, {"native", "items"}, set(), "Plan")
        raw_items = data["items"]
        if not isinstance(raw_items, list):
            raise ValueError("Plan.items must be a list")
        return cls(
            native=Native.from_payload(data["native"]),
            items=[Item.from_payload(item) for item in raw_items],
        )


@dataclass
class Decision:
    question: str
    revision: str
    answer: str = ""

    def __post_init__(self) -> None:
        check_nonempty_str(self.question, "question")
        check_nonempty_str(self.revision, "revision")

    def to_dict(self) -> dict[str, Any]:
        return {
            "question": self.question,
            "revision": self.revision,
            "answer": self.answer,
        }

    @classmethod
    def from_payload(cls, raw: object) -> Decision:
        data = check_payload_keys(
            raw, {"question", "revision"}, {"answer"}, "Decision"
        )
        return cls(
            question=data["question"],
            revision=data["revision"],
            answer=str(data.get("answer", "")),
        )


@dataclass
class Job:
    item: Item
    phase: Phase = "waiting"
    intent: str = ""
    issued: bool = False
    child: str = ""
    cwd: str = ""
    profile_hold: str = ""
    model: str = ""
    effort: str = ""
    pause_reason: str = ""
    artifacts: dict[str, str] = field(default_factory=dict)
    returned: bool = False
    recommendation: dict[str, Literal["lean", "implement"]] = field(default_factory=dict)
    decision: Decision | None = None
    superseded: set[str] = field(default_factory=set)
    discovered_needs: set[str] = field(default_factory=set)
    publication: str = ""
    branch: str = ""
    pr: int = 0
    head: str = ""
    landing_hold: str = ""
    discovery_hold: str = ""
    # A child started before its job was ready: it holds no slot or write
    # scope, and its bind parks it until `next` relaunches it.
    early: bool = False

    def __post_init__(self) -> None:
        if self.phase not in PHASES:
            raise ValueError(f"Unknown phase {self.phase!r}")

    @property
    def needs(self) -> set[str]:
        return self.discovered_needs.union(self.item.needs)

    @property
    def title(self) -> str:
        """The child's session title, so the owner's sidebar shows each job's state."""
        open_question = self.decision and not self.decision.answer
        icon = "⚠️" if open_question else STATUS_ICONS[self.phase]
        return f"{icon} {self.item.name}"[:60]

    @property
    def holds_slot(self) -> bool:
        return self.phase in {"launching", "running"} and not self.early

    @property
    def landing_due(self) -> bool:
        return (
            self.phase in {"open", "landing"}
            and self.item.auto_land
            and not self.landing_hold
        )

    @property
    def manual_closeout_reason(self) -> str:
        if self.phase == "landing" and not self.item.auto_land:
            return f"waiting for the completed manual /land-pr report for {self.publication} at {self.head}"
        return ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "item": self.item.to_dict(),
            "phase": self.phase,
            "intent": self.intent,
            "issued": self.issued,
            "child": self.child,
            "cwd": self.cwd,
            "profile_hold": self.profile_hold,
            "model": self.model,
            "effort": self.effort,
            "pause_reason": self.pause_reason,
            "artifacts": dict(self.artifacts),
            "returned": self.returned,
            "recommendation": dict(self.recommendation),
            "decision": self.decision.to_dict() if self.decision else None,
            "superseded": sorted(self.superseded),
            "discovered_needs": sorted(self.discovered_needs),
            "publication": self.publication,
            "branch": self.branch,
            "pr": self.pr,
            "head": self.head,
            "landing_hold": self.landing_hold,
            "discovery_hold": self.discovery_hold,
            "early": self.early,
        }

    @classmethod
    def from_payload(cls, raw: object) -> Job:
        data = check_payload_keys(
            raw,
            {"item"},
            {
                "phase",
                "intent",
                "issued",
                "child",
                "cwd",
                "profile_hold",
                "model",
                "effort",
                "pause_reason",
                "artifacts",
                "returned",
                "recommendation",
                "decision",
                "superseded",
                "discovered_needs",
                "publication",
                "branch",
                "pr",
                "head",
                "landing_hold",
                "discovery_hold",
                "early",
            },
            "Job",
        )
        raw_decision = data.get("decision")
        return cls(
            item=Item.from_payload(data["item"]),
            phase=data.get("phase", "waiting"),
            intent=str(data.get("intent", "")),
            issued=bool(data.get("issued", False)),
            child=str(data.get("child", "")),
            cwd=str(data.get("cwd", "")),
            profile_hold=str(data.get("profile_hold", "")),
            model=str(data.get("model", "")),
            effort=str(data.get("effort", "")),
            pause_reason=str(data.get("pause_reason", "")),
            artifacts=dict(data.get("artifacts", {})),
            returned=bool(data.get("returned", False)),
            recommendation=dict(data.get("recommendation", {})),
            decision=(
                Decision.from_payload(raw_decision)
                if raw_decision is not None
                else None
            ),
            superseded=set(data.get("superseded", [])),
            discovered_needs=set(data.get("discovered_needs", [])),
            publication=str(data.get("publication", "")),
            branch=str(data.get("branch", "")),
            pr=int(data.get("pr", 0)),
            head=str(data.get("head", "")),
            landing_hold=str(data.get("landing_hold", "")),
            discovery_hold=str(data.get("discovery_hold", "")),
            early=bool(data.get("early", False)),
        )


@dataclass
class Queue:
    native: Native
    parent: str
    transcript: str
    jobs: dict[str, Job]
    submission: str
    watch: Watch = field(default_factory=Watch)

    def stop_jobs(self) -> list[Job]:
        return [
            j
            for j in self.jobs.values()
            if j.holds_slot
            and (
                self.watch.verdict == Verdict.STOP
                or self.watch.model_verdict(profiles()[j.item.mode][0]) == Verdict.STOP
            )
        ]

    def reason(self, job: Job) -> str:
        return self.admission_reason(job) or self.order_reason(job)

    def admission_reason(self, job: Job) -> str:
        """Why the job could not start a child at all, ignoring other jobs' progress."""
        if job.decision and not job.decision.answer:
            return (
                f"Owner decision for {job.decision.revision}: {job.decision.question}"
            )
        if hold := job.profile_hold or job.discovery_hold:
            return hold
        if job.phase != "waiting":
            return job.pause_reason or job.manual_closeout_reason or job.phase
        family_name = profiles()[job.item.mode][0]
        if self.watch.model_verdict(family_name) != Verdict.OK:
            return f"{family_name} usage hold until {self.watch.models[family_name].reset}"
        if not job.item.writes:
            return "write scope unknown"
        return ""

    def order_reason(self, job: Job) -> str:
        """Why the job waits on other jobs: their code, their output or their write scope."""
        for key in sorted(job.needs):
            predecessor = self.jobs[key]
            if (
                predecessor.phase in {"open", "landing"}
                and not predecessor.item.auto_land
            ):
                return predecessor.manual_closeout_reason or (
                    f"waiting for manual /land-pr on {predecessor.publication} at {predecessor.head}"
                )
            if predecessor.phase != "complete":
                return f"needs code on main: {key}"
        for key in job.item.after:
            preceding = self.jobs[key]
            if preceding.phase not in {"open", "landing", "complete"} and not (
                preceding.item.mode == "spec" and preceding.returned
            ):
                return f"after {key}"
        for other in self.jobs.values():
            if (
                other is not job
                and (
                    other.holds_slot
                    or other.phase == "paused"
                    or (other.child and other.phase == "waiting" and not other.early)
                )
                and overlaps(job, other)
            ):
                return f"write scope held by {other.item.id}"
        return ""

    def next_job(self, capacity: int) -> Job | None:
        free = capacity - sum(job.holds_slot for job in self.jobs.values())
        if free <= 0:
            return None
        ready = [job for job in self.jobs.values() if not self.reason(job)]
        for count in range(min(free, len(ready)), 0, -1):
            for group in combinations(ready, count):
                if all(not overlaps(a, b) for a, b in combinations(group, 2)):
                    job = group[0]
                    job.phase = "launching"
                    job.intent = uuid4().hex
                    job.early = False
                    return job
        return None

    def early_job(self) -> Job | None:
        """Reserve a child for a job that waits only on other jobs.

        Desktop starts a session only on a turn the owner typed, never on a
        turn a child's report starts, so the parent starts such a child while
        it has an owner turn and parks it until the job is ready.
        """
        for job in self.jobs.values():
            if (
                not job.child
                and not self.admission_reason(job)
                and self.order_reason(job)
            ):
                job.phase = "launching"
                job.intent = uuid4().hex
                job.early = True
                return job
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "watch": self.watch.to_dict(),
            "native": self.native.to_dict(),
            "parent": self.parent,
            "transcript": self.transcript,
            "jobs": {k: v.to_dict() for k, v in self.jobs.items()},
            "submission": self.submission,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict())

    @classmethod
    def from_json(cls, raw: bytes | str) -> Queue:
        data = check_payload_keys(
            json.loads(raw),
            {"native", "parent", "transcript", "jobs", "submission"},
            {"watch"},
            "Queue",
        )
        raw_jobs = data["jobs"]
        if not isinstance(raw_jobs, dict):
            raise ValueError("Queue.jobs must be an object")
        return cls(
            watch=(
                Watch.from_payload(data["watch"])
                if data.get("watch") is not None
                else Watch()
            ),
            native=Native.from_payload(data["native"]),
            parent=str(data["parent"]),
            transcript=str(data["transcript"]),
            jobs={k: Job.from_payload(v) for k, v in raw_jobs.items()},
            submission=str(data["submission"]),
        )


def overlaps(left: Job, right: Job) -> bool:
    def folded(value: str) -> Path:
        return Path(unicodedata.normalize("NFC", value).casefold())

    return any(
        a.is_relative_to(b) or b.is_relative_to(a)
        for a in map(folded, left.item.writes)
        for b in map(folded, right.item.writes)
    )


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()
