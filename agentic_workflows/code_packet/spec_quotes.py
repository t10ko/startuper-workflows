"""Quote, from a spec, what a task's acceptance lines rest on."""

from __future__ import annotations

import re
from pathlib import Path

from agentic_workflows.code_packet.packet import Section

_HEADING = re.compile(r"^(#{1,6}) ")
_ID_HEADING = re.compile(r"^#{2,6} ((?:REQ|D)-\d+)\b")
_ACCEPTANCE = re.compile(r"^\s*- \*\*(AC-\d+):\*\*")
_DECISION = re.compile(r"\bD-\d+\b")


def _level(line: str) -> int:
    match = _HEADING.match(line)
    return len(match.group(1)) if match else 0


def _span(lines: list[str], start: int) -> range:
    level = _level(lines[start])
    end = next(
        (i for i in range(start + 1, len(lines)) if 0 < _level(lines[i]) <= level),
        len(lines),
    )
    return range(start, end)


def _section(spec: Path, alias: str, lines: list[str], span: range) -> Section:
    body = "\n".join(lines[span.start : span.stop]).rstrip()
    title = f"{alias}: {spec.as_posix()} lines {span.start + 1}-{span.stop}"
    return Section(title, f"## Spec {title}\n```markdown\n{body}\n```")


def _acceptance_span(spec: Path, lines: list[str], wanted: str) -> range:
    found = [
        i
        for i, row in enumerate(lines)
        if (m := _ACCEPTANCE.match(row)) and m.group(1) == wanted
    ]
    if not found:
        raise ValueError(f"{spec.as_posix()} has no acceptance line {wanted}")
    line = found[0]
    heading = next((i for i in range(line, -1, -1) if _level(lines[i])), None)
    if heading is None or not _ID_HEADING.match(lines[heading]):
        return range(line, line + 1)
    return _span(lines, heading)


def cited_sections(
    spec: Path, alias: str, text: str, acceptance: list[str]
) -> list[Section]:
    """The requirement holding each acceptance line, then each decision those cite."""
    lines = text.splitlines()
    spans = [_acceptance_span(spec, lines, w) for w in dict.fromkeys(acceptance)]
    defined = {
        m.group(1): i for i, row in enumerate(lines) if (m := _ID_HEADING.match(row))
    }
    cited = [
        found
        for span in spans
        for row in lines[span.start : span.stop]
        for found in _DECISION.findall(row)
    ]
    spans += [_span(lines, defined[d]) for d in dict.fromkeys(cited) if d in defined]
    return [_section(spec, alias, lines, span) for span in dict.fromkeys(spans)]
