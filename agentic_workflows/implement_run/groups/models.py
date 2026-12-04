"""Canonical evidence keeps source availability separate from verified completion."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal

WORKFLOW_VERSION = 1
WORKFLOW_HEADER = "Workflow: groups-v1"
WORKFLOW_SECTION = "## Workflow state"

_REVISION_RE = re.compile(r"^[0-9a-f]{40}$")
_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
_RUN_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_TASK_ID_RE = re.compile(r"^[A-Z]-[A-Za-z0-9]+$")
_GROUP_ID_RE = re.compile(r"^G-[A-Za-z0-9-]+$")
_SOURCE_REF_RE = re.compile(r"^refs/[A-Za-z0-9_./-]+$")


def _check_regex(value: object, pattern: re.Pattern[str], label: str) -> str:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ValueError(f"{label} {value!r} does not match expected format")
    return value


def _check_label(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value.strip()


def _check_relative_path(value: object) -> Path:
    path = Path(value) if isinstance(value, str) else value
    if not isinstance(path, Path):
        raise ValueError(f"expected path, got {type(value).__name__}")
    if path.is_absolute() or ".." in path.parts or path == Path():
        raise ValueError("evidence and owned paths must be nonempty relative paths")
    return path


def _check_source_ref(value: object) -> str:
    text = _check_regex(value, _SOURCE_REF_RE, "ref")
    if any(
        part in {"", ".", ".."} or part.endswith((".lock", "."))
        for part in text.split("/")
    ):
        raise ValueError("source ref must be a safe fully qualified Git ref")
    return text


def _check_keys(data: object, required: set[str], optional: set[str], name: str) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError(f"{name} must be a JSON object")
    allowed = required | optional
    unknown = set(data) - allowed
    if unknown:
        raise ValueError(f"{name} has unknown fields: {sorted(unknown)}")
    missing = required - set(data)
    if missing:
        raise ValueError(f"{name} missing required fields: {sorted(missing)}")
    return data


def _require_list(value: object, label: str) -> list[Any]:
    if not isinstance(value, list):
        raise ValueError(f"{label} must be a list")
    return value


@dataclass(frozen=True)
class CheckSpec:
    check_id: str
    command: tuple[str, ...]
    paths: tuple[Path, ...]
    owner: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "check_id", _check_label(self.check_id, "check_id"))
        if not self.command:
            raise ValueError("CheckSpec.command must be non-empty")
        object.__setattr__(
            self,
            "command",
            tuple(_check_label(part, "command") for part in self.command),
        )
        object.__setattr__(
            self, "paths", tuple(_check_relative_path(p) for p in self.paths)
        )
        if self.owner is not None:
            _check_regex(self.owner, _TASK_ID_RE, "owner")

    def to_dict(self) -> dict[str, Any]:
        return {
            "check_id": self.check_id,
            "command": list(self.command),
            "paths": [p.as_posix() for p in self.paths],
            "owner": self.owner,
        }

    @classmethod
    def from_payload(cls, raw: object) -> CheckSpec:
        data = _check_keys(raw, {"check_id", "command", "paths"}, {"owner"}, "CheckSpec")
        return cls(
            check_id=data["check_id"],
            command=tuple(_require_list(data["command"], "command")),
            paths=tuple(_require_list(data["paths"], "paths")),
            owner=data.get("owner"),
        )


@dataclass(frozen=True)
class CheckOutcome:
    check_id: str
    status: Literal["pass", "fail", "collection-failed", "not-run"]
    returncode: int | None
    log: Path

    def __post_init__(self) -> None:
        object.__setattr__(self, "check_id", _check_label(self.check_id, "check_id"))
        if self.status not in ("pass", "fail", "collection-failed", "not-run"):
            raise ValueError(f"unknown check status: {self.status!r}")
        if self.returncode is not None and (
            isinstance(self.returncode, bool) or not isinstance(self.returncode, int)
        ):
            raise ValueError("returncode must be an integer or None")
        object.__setattr__(self, "log", _check_relative_path(self.log))
        if self.status == "not-run":
            valid = self.returncode is None
        elif self.status == "pass":
            valid = self.returncode == 0
        else:
            valid = self.returncode is not None and self.returncode != 0
        if not valid:
            raise ValueError("check status contradicts its recorded exit outcome")

    def to_dict(self) -> dict[str, Any]:
        return {
            "check_id": self.check_id,
            "status": self.status,
            "returncode": self.returncode,
            "log": self.log.as_posix(),
        }

    @classmethod
    def from_payload(cls, raw: object) -> CheckOutcome:
        data = _check_keys(
            raw, {"check_id", "status", "returncode", "log"}, set(), "CheckOutcome"
        )
        return cls(
            check_id=data["check_id"],
            status=data["status"],
            returncode=data["returncode"],
            log=Path(data["log"]),
        )


@dataclass(frozen=True)
class CheckEvidence:
    population: tuple[CheckSpec, ...]
    outcomes: tuple[CheckOutcome, ...]

    def __post_init__(self) -> None:
        expected = [check.check_id for check in self.population]
        actual = [outcome.check_id for outcome in self.outcomes]
        if len(set(expected)) != len(expected) or len(set(actual)) != len(actual):
            raise ValueError(
                "check population and outcomes require unique check identities"
            )
        if set(actual) != set(expected):
            raise ValueError("check outcomes must cover the exact declared population")

    @property
    def passing(self) -> bool:
        return bool(self.population) and all(
            row.status == "pass" for row in self.outcomes
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "population": [c.to_dict() for c in self.population],
            "outcomes": [o.to_dict() for o in self.outcomes],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict())

    @classmethod
    def from_payload(cls, raw: object) -> CheckEvidence:
        data = _check_keys(raw, {"population", "outcomes"}, set(), "CheckEvidence")
        return cls(
            population=tuple(
                CheckSpec.from_payload(c)
                for c in _require_list(data["population"], "population")
            ),
            outcomes=tuple(
                CheckOutcome.from_payload(o)
                for o in _require_list(data["outcomes"], "outcomes")
            ),
        )


@dataclass(frozen=True)
class SourceNeed:
    task_id: str
    kind: Literal["source"] = "source"

    def __post_init__(self) -> None:
        if self.kind != "source":
            raise ValueError("SourceNeed.kind must be 'source'")
        _check_regex(self.task_id, _TASK_ID_RE, "task_id")

    def to_dict(self) -> dict[str, Any]:
        return {"kind": "source", "task_id": self.task_id}

    def to_json(self) -> str:
        return json.dumps(self.to_dict())


@dataclass(frozen=True)
class PublicationNeed:
    group_id: str
    kind: Literal["publication"] = "publication"

    def __post_init__(self) -> None:
        if self.kind != "publication":
            raise ValueError("PublicationNeed.kind must be 'publication'")
        _check_regex(self.group_id, _GROUP_ID_RE, "group_id")

    def to_dict(self) -> dict[str, Any]:
        return {"kind": "publication", "group_id": self.group_id}

    def to_json(self) -> str:
        return json.dumps(self.to_dict())


type Prerequisite = SourceNeed | PublicationNeed


def _prerequisite_from_payload(raw: object) -> Prerequisite:
    if not isinstance(raw, dict):
        raise ValueError("Prerequisite must be a JSON object")
    kind = raw.get("kind")
    if kind == "source":
        data = _check_keys(raw, {"kind", "task_id"}, set(), "SourceNeed")
        return SourceNeed(task_id=data["task_id"])
    if kind == "publication":
        data = _check_keys(raw, {"kind", "group_id"}, set(), "PublicationNeed")
        return PublicationNeed(group_id=data["group_id"])
    raise ValueError(f"Unknown prerequisite kind: {kind!r}")


@dataclass(frozen=True)
class SourcePin:
    run: str
    task_id: str
    revision: str

    def __post_init__(self) -> None:
        _check_regex(self.run, _RUN_ID_RE, "run")
        _check_regex(self.task_id, _TASK_ID_RE, "task_id")
        _check_regex(self.revision, _REVISION_RE, "revision")

    def to_dict(self) -> dict[str, Any]:
        return {"run": self.run, "task_id": self.task_id, "revision": self.revision}

    def to_json(self) -> str:
        return json.dumps(self.to_dict())

    @classmethod
    def from_payload(cls, raw: object) -> SourcePin:
        data = _check_keys(raw, {"run", "task_id", "revision"}, set(), "SourcePin")
        return cls(run=data["run"], task_id=data["task_id"], revision=data["revision"])


@dataclass(frozen=True)
class PublicationPin:
    run: str
    group_id: str
    revision: str

    def __post_init__(self) -> None:
        _check_regex(self.run, _RUN_ID_RE, "run")
        _check_regex(self.group_id, _GROUP_ID_RE, "group_id")
        _check_regex(self.revision, _REVISION_RE, "revision")

    def to_dict(self) -> dict[str, Any]:
        return {"run": self.run, "group_id": self.group_id, "revision": self.revision}

    def to_json(self) -> str:
        return json.dumps(self.to_dict())

    @classmethod
    def from_payload(cls, raw: object) -> PublicationPin:
        data = _check_keys(
            raw, {"run", "group_id", "revision"}, set(), "PublicationPin"
        )
        return cls(
            run=data["run"], group_id=data["group_id"], revision=data["revision"]
        )


@dataclass(frozen=True)
class Start:
    base: str
    revision: str
    sources: tuple[SourcePin, ...] = ()
    publications: tuple[PublicationPin, ...] = ()

    def __post_init__(self) -> None:
        _check_regex(self.base, _REVISION_RE, "base")
        _check_regex(self.revision, _REVISION_RE, "revision")

    def to_dict(self) -> dict[str, Any]:
        return {
            "base": self.base,
            "revision": self.revision,
            "sources": [s.to_dict() for s in self.sources],
            "publications": [p.to_dict() for p in self.publications],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict())

    @classmethod
    def from_payload(cls, raw: object) -> Start:
        data = _check_keys(
            raw, {"base", "revision"}, {"sources", "publications"}, "Start"
        )
        return cls(
            base=data["base"],
            revision=data["revision"],
            sources=tuple(
                SourcePin.from_payload(s)
                for s in _require_list(data.get("sources", []), "sources")
            ),
            publications=tuple(
                PublicationPin.from_payload(p)
                for p in _require_list(data.get("publications", []), "publications")
            ),
        )


@dataclass(frozen=True)
class PreparedSource:
    run: str
    start: str
    revision: str
    ref: str
    checks: CheckEvidence

    def __post_init__(self) -> None:
        _check_regex(self.run, _RUN_ID_RE, "run")
        _check_regex(self.start, _REVISION_RE, "start")
        _check_regex(self.revision, _REVISION_RE, "revision")
        _check_source_ref(self.ref)

    def to_dict(self) -> dict[str, Any]:
        return {
            "run": self.run,
            "start": self.start,
            "revision": self.revision,
            "ref": self.ref,
            "checks": self.checks.to_dict(),
        }

    @classmethod
    def from_payload(cls, raw: object) -> PreparedSource:
        data = _check_keys(
            raw, {"run", "start", "revision", "ref", "checks"}, set(), "PreparedSource"
        )
        return cls(
            run=data["run"],
            start=data["start"],
            revision=data["revision"],
            ref=data["ref"],
            checks=CheckEvidence.from_payload(data["checks"]),
        )


@dataclass(frozen=True)
class Assignment:
    task_id: str
    group_id: str
    needs: tuple[Prerequisite, ...] = ()
    state: Literal["waiting", "ready", "building", "source-prepared", "blocked"] = (
        "waiting"
    )
    start: Start | None = None
    source: PreparedSource | None = None
    refusal: str | None = None

    def __post_init__(self) -> None:
        _check_regex(self.task_id, _TASK_ID_RE, "task_id")
        _check_regex(self.group_id, _GROUP_ID_RE, "group_id")
        if self.state not in (
            "waiting",
            "ready",
            "building",
            "source-prepared",
            "blocked",
        ):
            raise ValueError(f"unknown assignment state: {self.state!r}")
        if self.refusal is not None:
            object.__setattr__(self, "refusal", _check_label(self.refusal, "refusal"))
        if self.state == "building" and self.start is None:
            raise ValueError("building assignment requires its exact start")
        if self.source is not None and (
            self.start is None or self.source.start != self.start.revision
        ):
            raise ValueError("prepared source must bind the assignment's exact start")
        if self.state == "source-prepared" and self.source is None:
            raise ValueError(
                "source-prepared assignment requires durable source evidence"
            )

    def pin_population_error(self) -> str | None:
        if self.start is None:
            return None
        sources = [pin.task_id for pin in self.start.sources]
        publications = [pin.group_id for pin in self.start.publications]
        if len(sources) != len(set(sources)) or len(publications) != len(
            set(publications)
        ):
            return "duplicate input pins"
        if set(sources) != {
            need.task_id for need in self.needs if need.kind == "source"
        } or set(publications) != {
            need.group_id for need in self.needs if need.kind == "publication"
        }:
            return "exact prerequisite pin population required; explicitly repair retained inputs"
        return None

    def with_updates(self, **kwargs: Any) -> Assignment:
        return replace(self, **kwargs)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "group_id": self.group_id,
            "needs": [n.to_dict() for n in self.needs],
            "state": self.state,
            "start": self.start.to_dict() if self.start is not None else None,
            "source": self.source.to_dict() if self.source is not None else None,
            "refusal": self.refusal,
        }

    @classmethod
    def from_payload(cls, raw: object) -> Assignment:
        data = _check_keys(
            raw,
            {"task_id", "group_id"},
            {"needs", "state", "start", "source", "refusal"},
            "Assignment",
        )
        raw_start = data.get("start")
        raw_source = data.get("source")
        return cls(
            task_id=data["task_id"],
            group_id=data["group_id"],
            needs=tuple(
                _prerequisite_from_payload(n)
                for n in _require_list(data.get("needs", []), "needs")
            ),
            state=data.get("state", "waiting"),
            start=Start.from_payload(raw_start) if raw_start is not None else None,
            source=(
                PreparedSource.from_payload(raw_source)
                if raw_source is not None
                else None
            ),
            refusal=data.get("refusal"),
        )


@dataclass(frozen=True)
class MemberPin:
    assignment: Assignment
    definition: str

    def __post_init__(self) -> None:
        _check_regex(self.definition, _DIGEST_RE, "definition")
        if self.assignment.start is None or self.assignment.source is None:
            raise ValueError("candidate member requires exact prepared assignment")
        problem = self.assignment.pin_population_error()
        if problem:
            raise ValueError(f"{self.assignment.task_id}: {problem}")

    @property
    def task_id(self) -> str:
        return self.assignment.task_id

    @property
    def start(self) -> str:
        if self.assignment.start is None:
            raise ValueError("candidate member lacks its validated start")
        return self.assignment.start.revision

    @property
    def source(self) -> str:
        if self.assignment.source is None:
            raise ValueError("candidate member lacks its validated source")
        return self.assignment.source.revision

    def to_dict(self) -> dict[str, Any]:
        return {
            "assignment": self.assignment.to_dict(),
            "definition": self.definition,
        }

    @classmethod
    def from_payload(cls, raw: object) -> MemberPin:
        data = _check_keys(raw, {"assignment", "definition"}, set(), "MemberPin")
        return cls(
            assignment=Assignment.from_payload(data["assignment"]),
            definition=data["definition"],
        )


@dataclass(frozen=True)
class CandidateIdentity:
    run: str
    group_id: str
    expected_tip: str
    run_base: str
    main_base: str
    plan_revision: str
    candidate: str
    members: tuple[MemberPin, ...]
    check_population: tuple[CheckSpec, ...]

    def __post_init__(self) -> None:
        _check_regex(self.run, _RUN_ID_RE, "run")
        _check_regex(self.group_id, _GROUP_ID_RE, "group_id")
        for label, value in (
            ("expected_tip", self.expected_tip),
            ("run_base", self.run_base),
            ("main_base", self.main_base),
            ("candidate", self.candidate),
        ):
            _check_regex(value, _REVISION_RE, label)
        _check_regex(self.plan_revision, _DIGEST_RE, "plan_revision")
        if not self.members:
            raise ValueError("CandidateIdentity.members must be non-empty")
        if not self.check_population:
            raise ValueError("CandidateIdentity.check_population must be non-empty")
        ids = [member.task_id for member in self.members]
        if len(ids) != len(set(ids)):
            raise ValueError("candidate members must have unique assignment identities")

    def to_dict(self) -> dict[str, Any]:
        return {
            "run": self.run,
            "group_id": self.group_id,
            "expected_tip": self.expected_tip,
            "run_base": self.run_base,
            "main_base": self.main_base,
            "plan_revision": self.plan_revision,
            "candidate": self.candidate,
            "members": [m.to_dict() for m in self.members],
            "check_population": [c.to_dict() for c in self.check_population],
        }

    @classmethod
    def from_payload(cls, raw: object) -> CandidateIdentity:
        data = _check_keys(
            raw,
            {
                "run",
                "group_id",
                "expected_tip",
                "run_base",
                "main_base",
                "plan_revision",
                "candidate",
                "members",
                "check_population",
            },
            set(),
            "CandidateIdentity",
        )
        return cls(
            run=data["run"],
            group_id=data["group_id"],
            expected_tip=data["expected_tip"],
            run_base=data["run_base"],
            main_base=data["main_base"],
            plan_revision=data["plan_revision"],
            candidate=data["candidate"],
            members=tuple(
                MemberPin.from_payload(m)
                for m in _require_list(data["members"], "members")
            ),
            check_population=tuple(
                CheckSpec.from_payload(c)
                for c in _require_list(data["check_population"], "check_population")
            ),
        )


@dataclass(frozen=True)
class CandidateEvidence:
    identity: CandidateIdentity
    checks: CheckEvidence

    def __post_init__(self) -> None:
        if self.checks.population != self.identity.check_population:
            raise ValueError("candidate outcomes must bind its exact check population")

    def to_dict(self) -> dict[str, Any]:
        return {
            "identity": self.identity.to_dict(),
            "checks": self.checks.to_dict(),
        }

    def to_json(self, *, indent: int | None = None) -> str:
        return json.dumps(self.to_dict(), indent=indent)

    @classmethod
    def from_payload(cls, raw: object) -> CandidateEvidence:
        data = _check_keys(raw, {"identity", "checks"}, set(), "CandidateEvidence")
        return cls(
            identity=CandidateIdentity.from_payload(data["identity"]),
            checks=CheckEvidence.from_payload(data["checks"]),
        )


@dataclass(frozen=True)
class Unpublished:
    attempt: CandidateEvidence | None = None
    kind: Literal["unpublished"] = "unpublished"

    def __post_init__(self) -> None:
        if self.kind != "unpublished":
            raise ValueError("Unpublished.kind must be 'unpublished'")

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "unpublished",
            "attempt": self.attempt.to_dict() if self.attempt is not None else None,
        }


@dataclass(frozen=True)
class PublicationIntent:
    identity: CandidateIdentity
    checks: CheckEvidence
    kind: Literal["intent"] = "intent"

    def __post_init__(self) -> None:
        if self.kind != "intent":
            raise ValueError("PublicationIntent.kind must be 'intent'")
        if self.checks.population != self.identity.check_population:
            raise ValueError("candidate outcomes must bind its exact check population")
        if not self.checks.passing:
            raise ValueError(
                "publication intent requires complete passing candidate checks"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "intent",
            "identity": self.identity.to_dict(),
            "checks": self.checks.to_dict(),
        }


@dataclass(frozen=True)
class VerifiedPublication:
    identity: CandidateIdentity
    checks: CheckEvidence
    accounted: bool = False
    cleaned: bool = False
    kind: Literal["published"] = "published"

    def __post_init__(self) -> None:
        if self.kind != "published":
            raise ValueError("VerifiedPublication.kind must be 'published'")
        if self.checks.population != self.identity.check_population:
            raise ValueError("candidate outcomes must bind its exact check population")
        if not self.checks.passing:
            raise ValueError(
                "publication receipt requires complete passing candidate checks"
            )
        if self.cleaned and not self.accounted:
            raise ValueError("publication cleanup requires durable accounting first")

    def with_updates(self, **kwargs: Any) -> VerifiedPublication:
        return replace(self, **kwargs)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "published",
            "identity": self.identity.to_dict(),
            "checks": self.checks.to_dict(),
            "accounted": self.accounted,
            "cleaned": self.cleaned,
        }


@dataclass(frozen=True)
class MigratedPublication:
    """Preserve a verified old fact without inventing a newly checked candidate."""

    revision: str
    provenance: Path
    record_digest: str
    acceptance: tuple[str, ...]
    kind: Literal["legacy-verified"] = "legacy-verified"

    def __post_init__(self) -> None:
        if self.kind != "legacy-verified":
            raise ValueError("MigratedPublication.kind must be 'legacy-verified'")
        _check_regex(self.revision, _REVISION_RE, "revision")
        object.__setattr__(self, "provenance", _check_relative_path(self.provenance))
        _check_regex(self.record_digest, _DIGEST_RE, "record_digest")
        object.__setattr__(
            self,
            "acceptance",
            tuple(_check_label(item, "acceptance") for item in self.acceptance),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "legacy-verified",
            "revision": self.revision,
            "provenance": self.provenance.as_posix(),
            "record_digest": self.record_digest,
            "acceptance": list(self.acceptance),
        }


type Publication = (
    Unpublished | PublicationIntent | VerifiedPublication | MigratedPublication
)


def _publication_from_payload(raw: object) -> Publication:
    if not isinstance(raw, dict):
        raise ValueError("Publication must be a JSON object")
    kind = raw.get("kind")
    if kind == "unpublished":
        data = _check_keys(raw, {"kind"}, {"attempt"}, "Unpublished")
        attempt = data.get("attempt")
        return Unpublished(
            attempt=(
                CandidateEvidence.from_payload(attempt) if attempt is not None else None
            )
        )
    if kind == "intent":
        data = _check_keys(raw, {"kind", "identity", "checks"}, set(), "PublicationIntent")
        return PublicationIntent(
            identity=CandidateIdentity.from_payload(data["identity"]),
            checks=CheckEvidence.from_payload(data["checks"]),
        )
    if kind == "published":
        data = _check_keys(
            raw,
            {"kind", "identity", "checks"},
            {"accounted", "cleaned"},
            "VerifiedPublication",
        )
        return VerifiedPublication(
            identity=CandidateIdentity.from_payload(data["identity"]),
            checks=CheckEvidence.from_payload(data["checks"]),
            accounted=bool(data.get("accounted", False)),
            cleaned=bool(data.get("cleaned", False)),
        )
    if kind == "legacy-verified":
        data = _check_keys(
            raw,
            {"kind", "revision", "provenance", "record_digest", "acceptance"},
            set(),
            "MigratedPublication",
        )
        return MigratedPublication(
            revision=data["revision"],
            provenance=Path(data["provenance"]),
            record_digest=data["record_digest"],
            acceptance=tuple(_require_list(data["acceptance"], "acceptance")),
        )
    raise ValueError(f"Unknown publication kind: {kind!r}")


@dataclass(frozen=True)
class Group:
    group_id: str
    reason: str
    publication: Publication = Unpublished()

    def __post_init__(self) -> None:
        _check_regex(self.group_id, _GROUP_ID_RE, "group_id")
        object.__setattr__(self, "reason", _check_label(self.reason, "reason"))

    def with_updates(self, **kwargs: Any) -> Group:
        return replace(self, **kwargs)

    def to_dict(self) -> dict[str, Any]:
        return {
            "group_id": self.group_id,
            "reason": self.reason,
            "publication": self.publication.to_dict(),
        }

    @classmethod
    def from_payload(cls, raw: object) -> Group:
        data = _check_keys(raw, {"group_id", "reason"}, {"publication"}, "Group")
        pub = data.get("publication")
        return cls(
            group_id=data["group_id"],
            reason=data["reason"],
            publication=(
                _publication_from_payload(pub) if pub is not None else Unpublished()
            ),
        )


@dataclass(frozen=True)
class WorkflowState:
    run: str
    plan_revision: str
    run_base: str
    main_base: str
    assignments: tuple[Assignment, ...]
    groups: tuple[Group, ...]
    version: Literal[1] = WORKFLOW_VERSION

    def __post_init__(self) -> None:
        if self.version != WORKFLOW_VERSION:
            raise ValueError(f"unsupported workflow version: {self.version!r}")
        _check_regex(self.run, _RUN_ID_RE, "run")
        _check_regex(self.plan_revision, _DIGEST_RE, "plan_revision")
        _check_regex(self.run_base, _REVISION_RE, "run_base")
        _check_regex(self.main_base, _REVISION_RE, "main_base")
        tasks = {task.task_id: task for task in self.assignments}
        groups = {group.group_id: group for group in self.groups}
        if len(tasks) != len(self.assignments) or len(groups) != len(self.groups):
            raise ValueError(
                "assignment and group identities must be unique within the run"
            )
        used_groups = {task.group_id for task in self.assignments}
        if used_groups != set(groups):
            raise ValueError(
                "each assignment needs one existing group and each group needs a member"
            )
        for task in self.assignments:
            self._check_assignment(task, tasks, set(groups))
        for group in self.groups:
            publication = group.publication
            if publication.kind == "legacy-verified":
                continue
            evidence = (
                publication.attempt
                if publication.kind == "unpublished"
                else publication
            )
            if evidence is not None:
                if (
                    evidence.identity.run != self.run
                    or evidence.identity.group_id != group.group_id
                ):
                    raise ValueError(
                        f"{group.group_id}: candidate belongs to a foreign run/group"
                    )
                if any(pin.task_id not in tasks for pin in evidence.identity.members):
                    raise ValueError(
                        f"{group.group_id}: candidate names an unknown member"
                    )
                if publication.kind in ("intent", "published"):
                    members = {
                        task.task_id: task
                        for task in self.assignments
                        if task.group_id == group.group_id
                    }
                    snapshots = {
                        pin.task_id: pin.assignment for pin in evidence.identity.members
                    }
                    if members != snapshots:
                        raise ValueError(
                            f"{group.group_id}: verified member assignments differ from receipt"
                        )

    def _check_assignment(
        self, task: Assignment, tasks: dict[str, Assignment], groups: set[str]
    ) -> None:
        if task.source is not None and task.source.run != self.run:
            raise ValueError(f"{task.task_id}: source belongs to a foreign run")
        for need in task.needs:
            if need.kind == "source":
                if need.task_id not in tasks or need.task_id == task.task_id:
                    raise ValueError(
                        f"{task.task_id}: unknown or self source prerequisite "
                        f"{need.task_id}; owner: run coordinator; recovery: name "
                        "an existing different assignment in this group"
                    )
                if tasks[need.task_id].group_id != task.group_id:
                    raise ValueError(
                        f"{task.task_id}: source prerequisite must share its group"
                    )
            elif need.group_id not in groups or need.group_id == task.group_id:
                raise ValueError(
                    f"{task.task_id}: unknown or self publication prerequisite "
                    f"{need.group_id}; owner: run coordinator; recovery: name "
                    "a different existing group"
                )
        if task.start is None:
            return
        problem = task.pin_population_error()
        if problem and task.state in ("building", "source-prepared"):
            raise ValueError(f"{task.task_id}: {problem}")
        for pin in task.start.sources:
            if pin.run != self.run or pin.task_id not in tasks:
                raise ValueError(f"{task.task_id}: foreign or unknown source pin")
        for publication_pin in task.start.publications:
            if (
                publication_pin.run != self.run
                or publication_pin.group_id not in groups
            ):
                raise ValueError(f"{task.task_id}: foreign or unknown publication pin")

    def with_updates(self, **kwargs: Any) -> WorkflowState:
        return replace(self, **kwargs)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "run": self.run,
            "plan_revision": self.plan_revision,
            "run_base": self.run_base,
            "main_base": self.main_base,
            "assignments": [a.to_dict() for a in self.assignments],
            "groups": [g.to_dict() for g in self.groups],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, indent=2)

    @classmethod
    def from_json(cls, value: str) -> WorkflowState:
        raw = json.loads(value)
        data = _check_keys(
            raw,
            {"run", "plan_revision", "run_base", "main_base", "assignments", "groups"},
            {"version"},
            "WorkflowState",
        )
        return cls(
            version=data.get("version", WORKFLOW_VERSION),
            run=data["run"],
            plan_revision=data["plan_revision"],
            run_base=data["run_base"],
            main_base=data["main_base"],
            assignments=tuple(
                Assignment.from_payload(a)
                for a in _require_list(data["assignments"], "assignments")
            ),
            groups=tuple(
                Group.from_payload(g)
                for g in _require_list(data["groups"], "groups")
            ),
        )
