"""Persist the exact content the owner reviewed and each writer's path claims."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agentic_workflows.design_records import parse_spec


class BundleError(ValueError):
    pass


def approved_digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(value: str) -> Path:
    path = Path(value)
    if (
        path.is_absolute()
        or ".." in path.parts
        or not path.parts
        or path.as_posix() != value
    ):
        raise BundleError(f"Expected a checkout-relative path: {value}")
    return path


@dataclass
class Member:
    writer: str
    paths: list[str]
    reviewed: str = ""
    approved: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "writer": self.writer,
            "paths": list(self.paths),
            "reviewed": self.reviewed,
            "approved": self.approved,
        }

    @classmethod
    def from_payload(cls, data: object) -> Member:
        if not isinstance(data, dict):
            raise BundleError("Member must be a JSON object")
        writer = data.get("writer")
        paths = data.get("paths")
        reviewed = data.get("reviewed", "")
        approved = data.get("approved", "")
        if not isinstance(writer, str) or not isinstance(paths, list) or not all(
            isinstance(p, str) for p in paths
        ):
            raise BundleError("Malformed Member entry")
        if not isinstance(reviewed, str) or not isinstance(approved, str):
            raise BundleError("Malformed Member digests")
        return cls(
            writer=writer, paths=list(paths), reviewed=reviewed, approved=approved
        )


@dataclass
class Bundle:
    session: str
    branch: str
    repository: str
    members: dict[str, Member] = field(default_factory=dict)
    pr: int | None = None
    head: str = ""
    files: list[str] = field(default_factory=list)
    closed: bool = False

    def __post_init__(self) -> None:
        self._verify_stored_receipt()

    def _verify_stored_receipt(self) -> None:
        if self.closed and not self.head:
            raise BundleError("Closed authoring receipt has no sealed head")
        if self.head:
            if (
                not re.fullmatch("[0-9a-f]{40}", self.head)
                or not self.pr
                or not self.members
            ):
                raise BundleError("Incomplete sealed authoring receipt")
            self.validate_files(self.files)

    def to_json(self) -> str:
        return json.dumps(
            {
                "session": self.session,
                "branch": self.branch,
                "repository": self.repository,
                "members": {k: v.to_dict() for k, v in self.members.items()},
                "pr": self.pr,
                "head": self.head,
                "files": list(self.files),
                "closed": self.closed,
            }
        )

    @classmethod
    def from_json(cls, raw: bytes | str) -> Bundle:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise BundleError("Bundle receipt must be a JSON object")
        raw_members = data.get("members", {})
        if not isinstance(raw_members, dict):
            raise BundleError("Bundle members must be a JSON object")
        raw_files = data.get("files", [])
        if not isinstance(raw_files, list) or not all(
            isinstance(f, str) for f in raw_files
        ):
            raise BundleError("Bundle files must be a list of strings")
        pr = data.get("pr")
        if pr is not None and (isinstance(pr, bool) or not isinstance(pr, int)):
            raise BundleError("Bundle pr must be an integer or null")
        return cls(
            session=str(data["session"]),
            branch=str(data["branch"]),
            repository=str(data["repository"]),
            members={k: Member.from_payload(v) for k, v in raw_members.items()},
            pr=pr,
            head=str(data.get("head", "")),
            files=list(raw_files),
            closed=bool(data.get("closed", False)),
        )

    def claim(self, spec: str, paths: list[str], writer: str) -> None:
        if self.closed:
            raise BundleError("This publication has landed")
        document = canonical(spec)
        if document.parent != Path("docs/specs") or document.suffix != ".md":
            raise BundleError(f"Expected a spec document: {spec}")
        current = self.members.get(spec)
        if not writer.strip() or (current and current.writer != writer):
            raise BundleError(
                f"{spec}: missing writer identity or already assigned to another writer"
            )
        existing_paths = current.paths if current is not None else []
        wanted = sorted({spec, *paths}.union(existing_paths))
        for value in wanted:
            path = canonical(value)
            if (
                path.parts[0] not in {"docs", "tmp", "logs", "verify"}
                or path.parent == Path()
            ):
                raise BundleError(f"Not an authoring output: {path}")
            if path.parent == Path("docs/specs") and value != spec:
                raise BundleError(f"{value} requires its own spec approval")
            folded = Path(unicodedata.normalize("NFC", value).casefold())
            for other, member in self.members.items():
                if other == spec:
                    continue
                for owned_name in member.paths:
                    owned = Path(unicodedata.normalize("NFC", owned_name).casefold())
                    if folded.is_relative_to(owned) or owned.is_relative_to(folded):
                        raise BundleError(f"{value} conflicts with {other}'s {owned}")
        if current is not None and wanted == current.paths:
            return
        self.members[spec] = Member(writer=writer, paths=wanted)
        self.head = ""

    def document(self, root: Path, spec: str) -> bytes:
        if self.closed or spec not in self.members:
            raise BundleError(f"Not an active member: {spec}")
        path = root / canonical(spec)
        if path.resolve() != path.absolute():
            raise BundleError(f"Symlinked authoring path: {path}")
        return path.read_bytes()

    def review(self, root: Path, spec: str) -> None:
        data = self.document(root, spec)
        header = data.split(b"\n## ", 1)[0]
        status = re.compile(rb"(?m)^\*\*Status:\*\* (?:Draft|Ready for review)(?=\r?$)")
        if len(status.findall(header)) != 1:
            raise BundleError(f"{spec}: expected one draft or ready-for-review status")
        self.members[spec].reviewed = approved_digest(
            status.sub(b"**Status:** Approved", data, count=1)
        )
        self.members[spec].approved = self.head = ""

    def approve(self, root: Path, spec: str) -> None:
        data = self.document(root, spec)
        member = self.members[spec]
        if member.reviewed != approved_digest(data):
            raise BundleError(f"{spec}: content differs from the reviewed version")
        if (
            b"**Readiness:** Engineering-ready"
            not in data.split(b"\n## ", 1)[0].splitlines()
        ):
            raise BundleError(f"{spec}: engineering readiness is missing")
        for dependency in parse_spec(spec, data.decode("utf-8")).depends_on:
            if not (root / dependency).is_file():
                raise BundleError(
                    f"{spec}: Depends on names no spec file: {dependency}"
                )
        member.approved = member.reviewed

    def validate_files(self, files: list[str]) -> None:
        claimed = {path for member in self.members.values() for path in member.paths}
        for name in files:
            path = canonical(name)
            if path.parent == Path("docs/specs") and name not in self.members:
                raise BundleError(f"Missing spec approval for {name}")
            if name not in claimed or not (
                path.is_relative_to("docs/specs")
                or path.is_relative_to("docs/decision-notes")
            ):
                raise BundleError(
                    f"Publication has an unclaimed or non-spec file: {name}"
                )
        for spec, member in self.members.items():
            if not member.approved or spec not in files:
                raise BundleError(f"Pending approval or publication: {spec}")
