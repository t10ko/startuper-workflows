"""Appendix Part H (`### H. Value-reader list`) table parser for `plan-check`."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from agentic_workflows.implement_run.spec_checks import repo_path

_MIN_TABLE_LINES = 2
_HEADING_PART_H = re.compile(r"^###\s+H\.\s+Value-reader list\b", re.IGNORECASE)
_ANY_HEADING = re.compile(r"^#{1,3}\s+")
_CELL_SPLIT = re.compile(r"(?<!\\)\|")
_BACKTICKED = re.compile(r"`([^`]+)`")
_BRACE = re.compile(r"^(?P<pre>[^{}]*)\{(?P<alts>[^{}]+)\}(?P<post>[^{}]*)$")
_NONE_PROVING = re.compile(r"^none\b", re.IGNORECASE)
_RANGE_NORMALIZE = re.compile(
    r"\b(?:(?P<alias>[a-z]):)?AC-(?P<first>\d+)\s*(?:\.\.|to)\s*(?:[a-z]:)?AC-(?P<last>\d+)\b",
    re.IGNORECASE,
)
_AC_TOKEN = re.compile(r"(?:\b([a-z]):)?AC-(\d+)(?:\.\.(\d+))?")
_KNOWN_FILE_SUFFIX = re.compile(
    r"\.(?:py|ts|tsx|js|jsx|go|rs|java|kt|rb|md|toml|json|ya?ml|sh|sql|css|html)$"
)

_COMMON_TOP_DIRS = frozenset(
    {
        "src",
        "lib",
        "app",
        "pkg",
        "cmd",
        "internal",
        "packages",
        "scripts",
        "tests",
        "test",
        "tools",
        "docs",
        ".agents",
        ".claude",
        ".codex",
        ".omp",
        "agentic_workflows",
    }
)
_REPO_TOP_FILES = frozenset(
    {
        "Makefile",
        "pyproject.toml",
        "package.json",
        "Cargo.toml",
        "go.mod",
        "settings.toml",
        "AGENTS.md",
        "GEMINI.md",
        "CLAUDE.md",
    }
)


@dataclass(frozen=True)
class PartHRow:
    alias: str
    changed_set: str
    reader_paths: tuple[str, ...]
    share: str
    proving_acs: tuple[str, ...]
    none_proving: bool


def explicit_repo_path(path: str, root: Path | None = None) -> bool:
    """Whether `path` begins at a repository root directory or top-level file
    rather than naming only a shortened trailing suffix."""
    if path in _REPO_TOP_FILES:
        return True
    if "/" not in path:
        return False
    head = path.split("/", 1)[0]
    if head in _COMMON_TOP_DIRS:
        return True
    return root is not None and (root / head).is_dir()


def _split_cells(line: str) -> list[str]:
    return [cell.strip() for cell in _CELL_SPLIT.split(line.strip()[1:-1])]


def _is_separator(cells: list[str]) -> bool:
    return bool(cells) and all(set(cell) <= {"-", ":", " "} for cell in cells)


def _expand_braces(token: str) -> list[str]:
    match = _BRACE.match(token)
    if match is None:
        return [token]
    pre, alts, post = match.group("pre"), match.group("alts"), match.group("post")
    return [f"{pre}{alt.strip()}{post}" for alt in alts.split(",") if alt.strip()]


def _extract_reader_paths(alias: str, cell: str) -> tuple[tuple[str, ...], list[str]]:
    raw_tokens = _BACKTICKED.findall(cell) or re.split(r"[\s,;]+", cell.strip())
    paths: list[str] = []
    problems: list[str] = []
    for raw in raw_tokens:
        for expanded in _expand_braces(raw.strip()):
            candidate = expanded.split("::", 1)[0].split(":", 1)[0].strip()
            if not candidate or " " in candidate:
                continue
            if "/" not in candidate and not _KNOWN_FILE_SUFFIX.search(candidate):
                continue
            try:
                paths.append(repo_path(candidate, f"spec {alias} Part H reader"))
            except ValueError as error:
                problems.append(str(error))
    return tuple(dict.fromkeys(paths)), problems


def _extract_proving_acs(
    alias: str, changed_set: str, cell: str
) -> tuple[tuple[str, ...], bool, list[str]]:
    cleaned = cell.strip().strip("`").strip()
    if cleaned in ("", "-", "—") or _NONE_PROVING.match(cleaned):
        return (), True, []
    normalized = _RANGE_NORMALIZE.sub(
        lambda m: (
            f"{m.group('alias') + ':' if m.group('alias') else ''}"
            f"AC-{m.group('first')}..{m.group('last')}"
        ),
        cell,
    )
    matches = list(_AC_TOKEN.finditer(normalized))
    if not matches:
        return (
            (),
            False,
            [
                f"spec {alias} Part H row '{changed_set}' has invalid Proving AC "
                f"'{cell}'; write AC-nnn or none: <reason>"
            ],
        )
    ids: list[str] = []
    problems: list[str] = []
    for match in matches:
        row_alias = match.group(1) or alias
        first, last = match.group(2), match.group(3)
        if int(last or first) < int(first):
            problems.append(
                f"spec {alias} Part H row '{changed_set}' has inverted Proving AC "
                f"range '{cell}'"
            )
            continue
        ids.extend(
            f"{row_alias}:AC-{num:0{len(first)}d}"
            for num in range(int(first), int(last or first) + 1)
        )
    return tuple(dict.fromkeys(ids)), False, problems


def _part_h_lines(spec_text: str) -> list[str]:
    lines = spec_text.splitlines()
    for idx, line in enumerate(lines):
        if _HEADING_PART_H.match(line.strip()):
            collected: list[str] = []
            for tail in lines[idx + 1 :]:
                if _ANY_HEADING.match(tail.strip()):
                    break
                collected.append(tail)
            return collected
    return []


def _column_index(headers: list[str], keyword: str) -> int | None:
    return next(
        (idx for idx, name in enumerate(headers) if keyword in name.lower()), None
    )


def _parse_spec_part_h(alias: str, spec_text: str) -> tuple[list[PartHRow], list[str]]:
    section = _part_h_lines(spec_text)
    table_lines = [line for line in section if line.strip().startswith("|")]
    if len(table_lines) < _MIN_TABLE_LINES:
        return [], []
    headers = _split_cells(table_lines[0])
    reader_idx = _column_index(headers, "reader")
    proving_idx = _column_index(headers, "proving")
    if reader_idx is None or proving_idx is None:
        return [], []
    changed_idx = _column_index(headers, "changed")
    share_idx = _column_index(headers, "share")
    rows: list[PartHRow] = []
    problems: list[str] = []
    for line in table_lines[1:]:
        cells = _split_cells(line)
        if _is_separator(cells) or len(cells) != len(headers):
            continue
        changed_set = cells[changed_idx] if changed_idx is not None else cells[0]
        share = cells[share_idx] if share_idx is not None else ""
        readers, reader_problems = _extract_reader_paths(alias, cells[reader_idx])
        acs, none_proving, ac_problems = _extract_proving_acs(
            alias, changed_set, cells[proving_idx]
        )
        problems.extend(reader_problems)
        problems.extend(ac_problems)
        rows.append(
            PartHRow(
                alias=alias,
                changed_set=changed_set,
                reader_paths=readers,
                share=share,
                proving_acs=acs,
                none_proving=none_proving,
            )
        )
    return rows, problems


def parse_part_h(specs: dict[str, str]) -> tuple[list[PartHRow], list[str]]:
    rows: list[PartHRow] = []
    problems: list[str] = []
    for alias, text in specs.items():
        spec_rows, spec_problems = _parse_spec_part_h(alias, text)
        rows.extend(spec_rows)
        problems.extend(spec_problems)
    return rows, problems


def part_h_readers_by_ac(rows: list[PartHRow]) -> dict[str, set[str]]:
    by_ac: dict[str, set[str]] = {}
    for row in rows:
        for ac in row.proving_acs:
            by_ac.setdefault(ac, set()).update(row.reader_paths)
    return by_ac
