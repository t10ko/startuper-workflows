"""Shared design record parser and status vocabulary for specs and decision notes.

Single owner of spec header/body record parsing (`Realizes`, `Depends on`,
`Related design` decisions, backticked file citations), top-level decision note
front-matter and `**D<n>` parsing, and in-place status rendering for `/implement`.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import takewhile
from typing import Literal

from agentic_workflows.frontmatter import parse_simple_yaml_mapping, split_front_matter

# Match any repo-relative code/config file path in backticks (excluding URLs,
# absolute/parent paths, and documentation/scratch/log trees).
CITATION_PATTERN = re.compile(
    r"`((?!(?:https?://|/|~|\.\.|docs/|tmp/|logs/|verify/))(?:\.?[A-Za-z0-9_][\w.-]*/)+[\w.-]+\.[A-Za-z0-9]+)(?::\d+)?`"
)
_LINE_SUFFIX = re.compile(r":\d+(?:-\d+)?$")
_SPEC_HEADER_FIELD = re.compile(
    r"^\**(Status|Readiness|Realizes|Depends on|Source):\**\s*(.+?)\s*$",
    re.MULTILINE,
)
_SPEC_STATUS_LINE = re.compile(r"^(\*\*Status:\*\*[ \t]*)(.+?)[ \t]*$", re.MULTILINE)
_DECISION_ID_TOKEN = re.compile(r"D\d+")
_NOTE_DECISION_ITEM = re.compile(
    r"^(?:\s*(?:-\s*)?\*\*|###[ \t]+)(D\d+)\b", re.MULTILINE
)
_FRONT_MATTER_BLOCK = re.compile(r"^---\r?\n(.*?)\r?\n---(?:\r?\n|$)", re.DOTALL)
_RELATED_DESIGN_HEADING = re.compile(
    r"^###\s+(?:D-\d+\s*[\u2014\u2013-]\s*)?Related design\s+`?([^`\n]+?)`?\s*$",
    re.MULTILINE,
)
_NEXT_HEADING = re.compile(r"^##?#?\s+", re.MULTILINE)
_DECISION_LINE = re.compile(
    r"^\s*(?:-\s*)?\*\*Decision:\*\*[ \t]*(.*?)[ \t]*$", re.MULTILINE
)

RelatedDesignKind = Literal["build_on", "amend", "not_build_on", "invalid"]
NoteStatus = Literal["built", "partly built", "accepted"]


@dataclass(frozen=True)
class RealizesTarget:
    """A decision note path and the decision IDs a spec fully realizes."""

    note_path: str
    decision_ids: tuple[str, ...]


@dataclass(frozen=True)
class RelatedDesignRecord:
    """How a spec relates to an unbuilt design in its area."""

    target_path: str
    kind: RelatedDesignKind
    amended_ids: tuple[str, ...]
    reason: str
    valid: bool


@dataclass(frozen=True)
class SpecRecord:
    """Parsed metadata and design links of a specification."""

    path: str
    title: str
    status: str | None
    readiness: str | None
    realizes: tuple[RealizesTarget, ...]
    depends_on: tuple[str, ...]
    related_designs: tuple[RelatedDesignRecord, ...]
    cited_files: frozenset[str]
    duplicate_fields: tuple[str, ...] = ()
    source: str | None = None

    @property
    def is_unbuilt(self) -> bool:
        return first_status_word(self.status) == "Approved"

    @property
    def is_built(self) -> bool:
        return first_status_word(self.status) == "Built"


@dataclass(frozen=True)
class NoteRecord:
    """Parsed metadata and decision inventory of a top-level decision note."""

    path: str
    title: str
    status: str | None
    related_files: tuple[str, ...]
    decision_ids: tuple[str, ...]
    built_decisions: tuple[str, ...] = ()
    not_planned: tuple[str, ...] = ()

    @property
    def unbuilt_decisions(self) -> tuple[str, ...]:
        excluded = set(self.built_decisions) | set(self.not_planned)
        return tuple(d for d in self.decision_ids if d not in excluded)

    @property
    def is_design(self) -> bool:
        return bool(self.decision_ids)

    @property
    def is_unbuilt(self) -> bool:
        return (
            self.is_design
            and self.status in ("accepted", "partly built")
            and bool(self.unbuilt_decisions)
        )


def _opt_str_field(mapping: dict[str, object], key: str) -> str | None:
    value = mapping.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{key} must be a string, got {type(value).__name__}")
    return value


def _opt_str_tuple_field(mapping: dict[str, object], key: str) -> tuple[str, ...]:
    value = mapping.get(key)
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"{key} must be a list of strings")
    return tuple(value)


def extract_spec_cited_files(text: str) -> frozenset[str]:
    """Return every distinct repo-relative path a spec's body cites in backticks."""
    return frozenset(CITATION_PATTERN.findall(text))


def strip_line_suffix(entry: str) -> str:
    """Strip a trailing `:line` or `:start-end` suffix from a related_files entry."""
    return _LINE_SUFFIX.sub("", entry.strip().strip("`"))


def first_status_word(status_value: str | None) -> str:
    """Return the first whitespace token of a Status field with any trailing comma stripped."""
    if not status_value:
        return ""
    words = status_value.split()
    return words[0].rstrip(",") if words else ""


def parse_realizes(raw: str) -> tuple[RealizesTarget, ...]:
    """Parse a `**Realizes:** <note path> D1, D3; <note path> D2` header value."""
    cleaned = raw.strip().strip("`").strip()
    if cleaned.lower() in ("", "none"):
        return ()
    targets: list[RealizesTarget] = []
    for clause_raw in raw.split(";"):
        clause = clause_raw.strip()
        if not clause:
            raise ValueError(f"Empty clause in Realizes header: {raw!r}")
        path_part, _, ids_part = " ".join(clause.split()).partition(" ")
        if not ids_part:
            raise ValueError(f"Realizes clause missing decision IDs: {clause!r}")
        note_path = path_part.strip("`")
        if not note_path.endswith(".md"):
            raise ValueError(f"Invalid note path in Realizes clause: {clause!r}")
        raw_ids = [token.strip().strip("`") for token in ids_part.split(",")]
        if not raw_ids or any(
            not _DECISION_ID_TOKEN.fullmatch(token) for token in raw_ids
        ):
            raise ValueError(f"Invalid decision IDs in Realizes clause: {clause!r}")
        targets.append(
            RealizesTarget(
                note_path=note_path,
                decision_ids=tuple(dict.fromkeys(raw_ids)),
            )
        )
    return tuple(targets)


def parse_depends_on(raw: str) -> tuple[str, ...]:
    """Parse comma, semicolon, or whitespace-separated spec paths from `**Depends on:**`."""
    cleaned = raw.strip().strip("`").strip()
    if cleaned.lower() in ("", "none"):
        return ()
    punct = "`'\",.;()"
    tokens = [
        token.strip(punct) for token in re.split(r"[,;\s]+", raw) if token.strip(punct)
    ]
    return tuple(dict.fromkeys(tokens))


def _classify_related_decision(target_path: str, section: str) -> RelatedDesignRecord:
    decision_match = _DECISION_LINE.search(section)
    if decision_match is None:
        return RelatedDesignRecord(target_path, "invalid", (), "", False)
    val = decision_match.group(1).strip().strip("`").strip()
    if val == "build on":
        return RelatedDesignRecord(target_path, "build_on", (), "", True)
    if val == "amend" or val.startswith("amend "):
        rest = val.removeprefix("amend").strip()
        parts = [p.strip().strip("`") for p in rest.split(",") if p.strip()]
        if parts and all(_DECISION_ID_TOKEN.fullmatch(p) for p in parts):
            return RelatedDesignRecord(
                target_path, "amend", tuple(dict.fromkeys(parts)), "", True
            )
        return RelatedDesignRecord(target_path, "invalid", (), "", False)
    if val == "not build on" or val.startswith("not build on:"):
        reason = val.partition(":")[2].strip() if ":" in val else ""
        return RelatedDesignRecord(
            target_path, "not_build_on", (), reason, bool(reason)
        )
    return RelatedDesignRecord(target_path, "invalid", (), "", False)


def parse_related_designs(text: str) -> tuple[RelatedDesignRecord, ...]:
    """Extract all `Related design <path>` decision records from a spec body."""
    records: list[RelatedDesignRecord] = []
    for match in _RELATED_DESIGN_HEADING.finditer(text):
        target_path = match.group(1).strip().strip("`")
        section_start = match.end()
        next_h = _NEXT_HEADING.search(text, section_start)
        section = text[section_start : next_h.start() if next_h else len(text)]
        records.append(_classify_related_decision(target_path, section))
    return tuple(records)


def _extract_title(text: str) -> str:
    for line in text.splitlines():
        if line.startswith("# "):
            heading = line.removeprefix("# ").strip()
            if heading.startswith("Task Specification:"):
                return heading.removeprefix("Task Specification:").strip()
            return heading
    return ""


def parse_spec(path: str, text: str) -> SpecRecord:
    """Parse a specification markdown file into a `SpecRecord`."""
    header = "\n".join(
        takewhile(lambda line: not line.startswith("## "), text.splitlines())
    )
    fields = _SPEC_HEADER_FIELD.findall(header)
    counts = Counter(name for name, _ in fields)
    duplicates = tuple(dict.fromkeys(name for name, _ in fields if counts[name] > 1))
    first_val: dict[str, str] = {}
    for name, value in fields:
        first_val.setdefault(name, value)
    realizes_raw = first_val.get("Realizes", "")
    depends_raw = first_val.get("Depends on", "")
    return SpecRecord(
        path=path,
        title=_extract_title(text),
        status=first_val.get("Status"),
        readiness=first_val.get("Readiness"),
        realizes=parse_realizes(realizes_raw) if realizes_raw else (),
        depends_on=parse_depends_on(depends_raw) if depends_raw else (),
        related_designs=parse_related_designs(text),
        cited_files=extract_spec_cited_files(text),
        duplicate_fields=duplicates,
        source=first_val.get("Source"),
    )


def compute_note_status(
    decision_ids: tuple[str, ...],
    built_decisions: tuple[str, ...],
    not_planned: tuple[str, ...] = (),
) -> NoteStatus:
    """Compute a decision note's status from its decisions and realized/not-planned sets."""
    built_set = set(built_decisions)
    done_set = built_set | set(not_planned)
    if decision_ids and all(d in done_set for d in decision_ids):
        return "built"
    if any(d in built_set for d in decision_ids):
        return "partly built"
    return "accepted"


def parse_note(path: str, text: str) -> NoteRecord:
    """Parse a top-level decision note into a `NoteRecord`."""
    front_raw, body = split_front_matter(text)
    if front_raw is not None:
        try:
            loaded = parse_simple_yaml_mapping(front_raw)
            status = _opt_str_field(loaded, "status")
            raw_related = _opt_str_tuple_field(loaded, "related_files")
            built = _opt_str_tuple_field(loaded, "built_decisions")
            not_planned = _opt_str_tuple_field(loaded, "not_planned")
        except ValueError as exc:
            raise ValueError(
                f"Invalid YAML front matter in {path or '<note>'}: {exc}"
            ) from exc
    else:
        status = None
        raw_related = ()
        built = ()
        not_planned = ()

    related = tuple(
        dict.fromkeys(
            strip_line_suffix(item)
            for item in raw_related
            if strip_line_suffix(item)
        )
    )
    decision_ids = tuple(dict.fromkeys(_NOTE_DECISION_ITEM.findall(body)))
    return NoteRecord(
        path=path,
        title=_extract_title(body),
        status=status,
        related_files=related,
        decision_ids=decision_ids,
        built_decisions=tuple(dict.fromkeys(built)),
        not_planned=tuple(dict.fromkeys(not_planned)),
    )


def render_spec_built(text: str, run_slug: str) -> str:
    """Rewrite a spec's header `**Status:**` line to `Built (run <run_slug>); was: <old>`."""
    h2_match = re.search(r"^## ", text, re.MULTILINE)
    header_end = h2_match.start() if h2_match else len(text)
    header = text[:header_end]
    status_match = _SPEC_STATUS_LINE.search(header)
    if status_match is None:
        raise ValueError("Spec has no header **Status:** line")
    old_status = status_match.group(2).strip()
    if first_status_word(old_status) == "Built":
        return text
    new_line = f"{status_match.group(1)}Built (run {run_slug}); was: {old_status}"
    new_header = (
        header[: status_match.start()] + new_line + header[status_match.end() :]
    )
    return new_header + text[header_end:]


def render_note_realized(text: str, realized_ids: Iterable[str]) -> str:
    """Add realized decision IDs to a note's `built_decisions` and update its `status`."""
    fm_match = _FRONT_MATTER_BLOCK.match(text)
    if fm_match is None:
        raise ValueError("Decision note has no YAML front matter")
    note = parse_note("", text)
    merged_raw = tuple(dict.fromkeys([*note.built_decisions, *realized_ids]))
    ordered_built = tuple(
        dict.fromkeys([*(d for d in note.decision_ids if d in merged_raw), *merged_raw])
    )
    new_status = compute_note_status(note.decision_ids, ordered_built, note.not_planned)
    built_lines = ["built_decisions:", *(f"  - {d}" for d in ordered_built)]

    front_lines = fm_match.group(1).splitlines()
    out_lines: list[str] = []
    status_written = False
    built_written = False
    i = 0
    while i < len(front_lines):
        line = front_lines[i]
        if re.match(r"^status:\s*", line):
            out_lines.append(f"status: {new_status}")
            status_written = True
            i += 1
        elif re.match(r"^built_decisions:\s*", line):
            if ordered_built:
                out_lines.extend(built_lines)
            built_written = True
            i += 1
            while i < len(front_lines) and re.match(r"^\s*-\s+", front_lines[i]):
                i += 1
        else:
            out_lines.append(line)
            i += 1

    if not status_written:
        out_lines.insert(0, f"status: {new_status}")
    if not built_written and ordered_built:
        out_lines.extend(built_lines)

    closing_and_body = text[fm_match.start(1) + len(fm_match.group(1)) :]
    return text[: fm_match.start(1)] + "\n".join(out_lines) + closing_and_body
