"""Minimal stdlib-only YAML front-matter parser for workflow markdown records.

Design notes (`docs/decision-notes/*.md`) and carried findings
(`docs/decision-notes/carried/*.md`) store flat YAML front matter containing
scalar fields and simple block/inline lists. Keeping parsing stdlib-only avoids
pulling PyYAML into a runtime that installs into arbitrary-language repos.
"""

from __future__ import annotations

import json
import re
from datetime import date

_FRONT_MATTER_BLOCK = re.compile(r"^---\r?\n(.*?)\r?\n---(?:\r?\n|$)", re.DOTALL)
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_KEY_LINE = re.compile(r"^([A-Za-z0-9_-]+)\s*:(.*)$")
_LIST_ITEM = re.compile(r"^\s+-\s+(.*)$")


def split_front_matter(text: str) -> tuple[str | None, str]:
    """Return ``(raw_front_matter, body)``; ``raw_front_matter`` is None if absent."""
    match = _FRONT_MATTER_BLOCK.match(text)
    if match is None:
        return None, text
    return match.group(1), text[match.end() :]


def _parse_scalar(raw: str) -> str | bool | int | date | None:
    value = raw.strip()
    if not value or value in ("null", "Null", "NULL", "~"):
        return None
    if value in ("true", "True", "TRUE"):
        return True
    if value in ("false", "False", "FALSE"):
        return False
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        parsed = json.loads(value)
        if not isinstance(parsed, str):
            raise ValueError(f"Expected string scalar, got {type(parsed).__name__}")
        return parsed
    if len(value) >= 2 and value[0] == "'" and value[-1] == "'":
        return value[1:-1].replace("''", "'")
    if _ISO_DATE.fullmatch(value):
        return date.fromisoformat(value)
    if re.fullmatch(r"-?\d+", value):
        return int(value)
    return value


def _parse_inline_list(raw: str) -> list[str | bool | int | date | None]:
    inner = raw.strip()[1:-1].strip()
    if not inner:
        return []
    # Try strict JSON array first (handles quoted strings with commas cleanly).
    try:
        loaded = json.loads(raw.strip())
    except json.JSONDecodeError:
        loaded = None
    if isinstance(loaded, list):
        return [
            _parse_scalar(item) if isinstance(item, str) else item
            for item in loaded
        ]
    items: list[str | bool | int | date | None] = []
    current: list[str] = []
    quote: str | None = None
    escaped = False
    for ch in inner:
        if escaped:
            current.append(ch)
            escaped = False
            continue
        if quote == '"' and ch == "\\":
            current.append(ch)
            escaped = True
            continue
        if quote is not None:
            current.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in ('"', "'"):
            quote = ch
            current.append(ch)
            continue
        if ch == ",":
            items.append(_parse_scalar("".join(current)))
            current = []
            continue
        current.append(ch)
    if quote is not None:
        raise ValueError(f"Unterminated quote in inline YAML list: {raw!r}")
    if current:
        items.append(_parse_scalar("".join(current)))
    return items


def parse_simple_yaml_mapping(raw: str) -> dict[str, object]:
    """Parse a flat YAML mapping of scalars and lists of scalars."""
    result: dict[str, object] = {}
    lines = raw.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            index += 1
            continue
        if line[0].isspace():
            raise ValueError(f"Unexpected indented YAML line: {line!r}")
        match = _KEY_LINE.match(line)
        if match is None:
            raise ValueError(f"Expected YAML key: value line, got {line!r}")
        key = match.group(1)
        rest = match.group(2).strip()
        if rest:
            if rest.startswith("[") and rest.endswith("]"):
                result[key] = _parse_inline_list(rest)
            else:
                result[key] = _parse_scalar(rest)
            index += 1
            continue
        # Look ahead for block list items under this key.
        items: list[object] = []
        look = index + 1
        while look < len(lines):
            sub = lines[look]
            sub_stripped = sub.strip()
            if not sub_stripped or sub_stripped.startswith("#"):
                look += 1
                continue
            item_match = _LIST_ITEM.match(sub)
            if item_match is not None:
                items.append(_parse_scalar(item_match.group(1)))
                look += 1
                continue
            if sub[0].isspace():
                raise ValueError(f"Unsupported nested YAML block under {key!r}: {sub!r}")
            break
        result[key] = items if items else None
        index = look
    return result
