"""Reading, writing and matching carried notes."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path, PurePosixPath

from agentic_workflows.carried_findings.models import (
    LEDGER_DIR,
    CarriedKind,
    CarriedNote,
    LedgerError,
)
from agentic_workflows.frontmatter import parse_simple_yaml_mapping

_FRONT_MATTER_FENCE = "---"
_TITLE_PREFIX = "# "
_NOTE_PARTS = 3

_WHO_PICKS_IT_UP = (
    "The next `/implement` run or `/spec` whose work changes a file in the same "
    "folder as one of the related files above re-checks this note, then fixes "
    "it or closes it (`.agents/skills/implement/references/finding-admission.md`)."
)

_ALLOWED_FRONT_KEYS = frozenset(
    {"status", "date", "topic", "kind", "related_files", "where", "found_by"}
)


def read_ledger(root: Path) -> tuple[CarriedNote, ...]:
    """Every note under *root*'s ledger, ordered by id; empty when absent."""
    folder = root / LEDGER_DIR
    if not folder.is_dir():
        return ()
    return tuple(_read_note(path) for path in sorted(folder.glob("*.md")))


def nearby(
    notes: tuple[CarriedNote, ...], *, changed: tuple[str, ...]
) -> tuple[CarriedNote, ...]:
    """The notes with a related path in the same folder as a changed one."""
    changed_folders = {_folder(path) for path in changed}
    return tuple(
        note
        for note in notes
        if any(_folder(path) in changed_folders for path in note.related_files)
    )


def closest(
    notes: tuple[CarriedNote, ...], *, changed: tuple[str, ...], count: int
) -> tuple[CarriedNote, ...]:
    """The *count* defect notes nearest the changed files that `nearby` leaves out."""
    picked_up = set(nearby(notes, changed=changed))
    changed_folders = [_folder(path) for path in changed]

    def shared_depth(note: CarriedNote) -> int:
        return max(
            _shared_parts(_folder(related), folder)
            for related in note.related_files
            for folder in changed_folders
        )

    candidates = [
        note
        for note in notes
        if note.kind is CarriedKind.DEFECT and note not in picked_up
    ]
    candidates.sort(key=lambda note: (-shared_depth(note), note.recorded_on, note.id))
    return tuple(candidates[:count])


def _shared_parts(first: PurePosixPath, second: PurePosixPath) -> int:
    shared = 0
    for left, right in zip(first.parts, second.parts, strict=False):
        if left != right:
            break
        shared += 1
    return shared


def _folder(path: str) -> PurePosixPath:
    if path.endswith("/"):
        return PurePosixPath(path)
    return PurePosixPath(path).parent


def render_note(
    note: CarriedNote, *, what: str, severity: str, why_not_fixed: str
) -> str:
    """The note's full text, which `read_ledger` reads back as *note*."""
    front_matter = [
        _FRONT_MATTER_FENCE,
        "status: open",
        f"date: {note.recorded_on.isoformat()}",
        f"topic: {note.id}",
        f"kind: {note.kind.value}",
        "related_files:",
        *(f"  - {json.dumps(path)}" for path in note.related_files),
        f"where: {json.dumps(note.where)}",
        f"found_by: {json.dumps(note.found_by)}",
        _FRONT_MATTER_FENCE,
    ]
    body = [
        f"{_TITLE_PREFIX}{note.title}",
        f"**What is wrong:** {what}",
        f"**Where:** `{note.where}`",
        f"**Severity:** {severity}",
        f"**Why it was not fixed:** {why_not_fixed}",
        f"**Who picks it up:** {_WHO_PICKS_IT_UP}",
    ]
    text = "\n".join(front_matter) + "\n\n" + "\n\n".join(body)
    return "\n".join(line.rstrip() for line in text.split("\n")).rstrip("\n") + "\n"


def _read_note(path: Path) -> CarriedNote:
    text = path.read_text(encoding="utf-8")
    parts = text.split(f"{_FRONT_MATTER_FENCE}\n", 2)
    if len(parts) != _NOTE_PARTS or parts[0] != "":
        raise LedgerError(f"{path.name}: no front matter between --- lines")
    title = next(
        (
            line.removeprefix(_TITLE_PREFIX).strip()
            for line in parts[2].splitlines()
            if line.startswith(_TITLE_PREFIX)
        ),
        "",
    )
    try:
        raw = parse_simple_yaml_mapping(parts[1])
        unknown = set(raw) - _ALLOWED_FRONT_KEYS
        if unknown:
            raise ValueError(f"unknown front-matter fields: {sorted(unknown)}")
        missing = _ALLOWED_FRONT_KEYS - set(raw)
        if missing:
            raise ValueError(f"missing front-matter fields: {sorted(missing)}")
        if raw["status"] != "open":
            raise ValueError(f"status must be 'open', got {raw['status']!r}")
        recorded_on = raw["date"]
        if not isinstance(recorded_on, date):
            raise ValueError(f"date must be an unquoted YYYY-MM-DD date, got {recorded_on!r}")
        topic = raw["topic"]
        if not isinstance(topic, str):
            raise ValueError(f"topic must be a string, got {topic!r}")
        raw_kind = raw["kind"]
        if not isinstance(raw_kind, str):
            raise ValueError(f"kind must be a string, got {raw_kind!r}")
        kind = CarriedKind(raw_kind)
        related_files = raw["related_files"]
        if not isinstance(related_files, list) or not all(
            isinstance(item, str) for item in related_files
        ):
            raise ValueError("related_files must be a list of strings")
        where = raw["where"]
        found_by = raw["found_by"]
        if not isinstance(where, str) or not isinstance(found_by, str):
            raise ValueError("where and found_by must be strings")
        note = CarriedNote(
            id=path.stem,
            recorded_on=recorded_on,
            kind=kind,
            related_files=tuple(related_files),
            where=where,
            found_by=found_by,
            title=title,
        )
    except ValueError as error:
        raise LedgerError(f"{path.name}: {error}") from error
    if topic != path.stem:
        raise LedgerError(f"{path.name}: topic does not match the file name")
    return note
