"""The `Entry:` segment of a spec's AC line: grammar and path-shape validator."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePosixPath

from agentic_workflows.implement_run.spec_checks import (
    Check,
    criterion_lines,
    read_all_checks,
)

_MARKER = re.compile(r"Entry:")
_SEGMENT = re.compile(
    r"^(?P<kind>[a-z][a-z-]*) `(?P<target>[^`]*)`(?: via `(?P<via>[^`]*)`)?$"
)
_NONE = re.compile(r"^none — (?P<reason>\S.*)$")


class EntryKind(StrEnum):
    """The closed set of entry-point kinds."""

    COMMAND = "command"
    ROUTE = "route"
    JOB = "job"
    NODE = "node"
    HOOK = "hook"
    LOADED_FILE = "loaded-file"


GRAMMAR = (
    "Entry: <kind> `<repo-relative path>::<name>` [via `<repo-relative path>::<name>`] "
    f"or Entry: none — <reason>, with <kind> one of {', '.join(EntryKind)}"
)


class EntryError(ValueError):
    """The AC line's `Entry:` segment is present and does not match the grammar."""


class EntryMissing(EntryError):
    """The AC line has no `Entry:` segment."""


@dataclass(frozen=True)
class Target:
    path: str
    name: str


@dataclass(frozen=True)
class Entry:
    kind: EntryKind
    target: Target
    via: Target | None = None


@dataclass(frozen=True)
class NoEntry:
    reason: str


def _target(text: str, label: str) -> Target:
    path, separator, name = text.partition("::")
    if not separator or not path or not name.strip():
        raise EntryError(f"{label} '{text}' is not `<path>::<name>`")
    posix = PurePosixPath(path)
    if posix.is_absolute() or "\\" in path or ":" in path:
        raise EntryError(f"{label} path '{path}' is not repo-relative")
    if ".." in posix.parts:
        raise EntryError(f"{label} path '{path}' holds '..'")
    return Target(path=posix.as_posix(), name=name.strip())


def _segment_after(criterion_text: str) -> str:
    body = criterion_text.rsplit(" Check:", 1)[0]
    outside = [
        match.end()
        for match in _MARKER.finditer(body)
        if body.count("`", 0, match.start()) % 2 == 0
    ]
    if not outside:
        raise EntryMissing("has no `Entry:` segment")
    return body[outside[-1] :].strip().rstrip(".").strip()


def parse_entry(criterion_text: str) -> Entry | NoEntry:
    segment = _segment_after(criterion_text)
    none = _NONE.match(segment)
    if none:
        return NoEntry(reason=none.group("reason").strip())
    match = _SEGMENT.match(segment)
    if match is None:
        raise EntryError(f"'Entry: {segment}' does not match the grammar")
    try:
        kind = EntryKind(match.group("kind"))
    except ValueError:
        raise EntryError(
            f"unknown entry kind '{match.group('kind')}'; the kinds are "
            f"{', '.join(EntryKind)}"
        ) from None
    via = match.group("via")
    return Entry(
        kind=kind,
        target=_target(match.group("target"), "entry"),
        via=_target(via, "via") if via is not None else None,
    )


@dataclass(frozen=True)
class Goal:
    entry: Entry | NoEntry
    check: Check


def spec_goals(texts: dict[str, str]) -> tuple[dict[str, Goal], list[str]]:
    try:
        checks = read_all_checks(texts)
    except ValueError as error:
        return {}, [str(error)]
    goals: dict[str, Goal] = {}
    problems: list[str] = []
    for alias, text in texts.items():
        for criterion, line in criterion_lines(text).items():
            qualified = f"{alias}:{criterion}"
            try:
                entry = parse_entry(line)
            except EntryError as error:
                problems.append(f"{qualified} {error}")
                continue
            if qualified in checks:
                goals[qualified] = Goal(entry, checks[qualified])
            else:
                problems.append(f"{qualified} has no `Check:` line")
    return goals, problems
