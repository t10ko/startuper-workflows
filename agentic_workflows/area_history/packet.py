"""Area history packet builder for `/spec` foundation checks."""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from agentic_workflows.carried_findings import LEDGER_DIR, read_ledger
from agentic_workflows.design_records import (
    NoteRecord,
    SpecRecord,
    first_status_word,
    parse_note,
    parse_spec,
    strip_line_suffix,
)

HISTORY_WINDOW_WEEKS = 12
_NUMSTAT_PARTS = 3
_FINDINGS_TABLE_COLS = 5
_OPEN_TOKEN = re.compile(r"\bOPEN\b", re.IGNORECASE)
_RESOLVED_TOKEN = re.compile(r"\bRESOLVED\b", re.IGNORECASE)
_TABLE_SPLIT = re.compile(r"(?<!\\)\|")


@dataclass(frozen=True)
class _FolderGrowth:
    folder: str
    commits: int
    added: int
    removed: int
    files: int


@dataclass(frozen=True)
class _UnbuiltDesignEntry:
    path: str
    title: str
    status_label: str
    cited_files: frozenset[str]


def _git_executable() -> str:
    git = shutil.which("git")
    if git is None:
        raise ValueError("git executable not found in PATH")
    return git


def _run_git(repo_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [_git_executable(), "-C", repo_root.as_posix(), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def _normalize_area_files(
    repo_root: Path, area_files: list[Path] | tuple[Path, ...]
) -> tuple[str, ...]:
    if not area_files:
        raise ValueError("At least one area file path is required")
    normalized: list[str] = []
    invalid: list[str] = []
    for raw in area_files:
        rel_posix = PurePosixPath(raw.as_posix()).as_posix()
        if rel_posix not in normalized:
            normalized.append(rel_posix)
        full = repo_root / rel_posix
        if not full.is_file():
            invalid.append(rel_posix)
            continue
        check = _run_git(repo_root, "ls-files", "--error-unmatch", "--", rel_posix)
        if check.returncode != 0:
            invalid.append(rel_posix)
    if invalid:
        raise ValueError(f"Missing or git-untracked area file(s): {', '.join(invalid)}")
    return tuple(normalized)


def _folder_growth(repo_root: Path, folder: str) -> _FolderGrowth:
    log_res = _run_git(
        repo_root,
        "log",
        f"--since={HISTORY_WINDOW_WEEKS} weeks ago",
        "--numstat",
        "--pretty=format:COMMIT:%H",
        "--",
        folder,
    )
    if log_res.returncode != 0:
        raise ValueError(f"git log failed for {folder}: {log_res.stderr.strip()}")
    commits = 0
    added = 0
    removed = 0
    for line in log_res.stdout.splitlines():
        if line.startswith("COMMIT:"):
            commits += 1
            continue
        parts = line.split("\t")
        if len(parts) == _NUMSTAT_PARTS:
            add_str, rem_str, _ = parts
            if add_str.isdigit():
                added += int(add_str)
            if rem_str.isdigit():
                removed += int(rem_str)
    ls_res = _run_git(repo_root, "ls-files", "--", folder)
    if ls_res.returncode != 0:
        raise ValueError(f"git ls-files failed for {folder}: {ls_res.stderr.strip()}")
    tracked_files = [line for line in ls_res.stdout.splitlines() if line.strip()]
    return _FolderGrowth(
        folder=folder,
        commits=commits,
        added=added,
        removed=removed,
        files=len(tracked_files),
    )


def _file_commits_in_window(repo_root: Path, rel_path: str) -> int:
    res = _run_git(
        repo_root,
        "log",
        f"--since={HISTORY_WINDOW_WEEKS} weeks ago",
        "--pretty=format:%H",
        "--",
        rel_path,
    )
    if res.returncode != 0:
        raise ValueError(f"git log failed for {rel_path}: {res.stderr.strip()}")
    return len([line for line in res.stdout.splitlines() if line.strip()])


def _render_growth_section(
    repo_root: Path,
    area_folders: list[str] | tuple[str, ...],
    area_files: list[str] | tuple[str, ...],
) -> str:
    growth_rows = [_folder_growth(repo_root, folder) for folder in area_folders]
    if sum(row.commits for row in growth_rows) == 0:
        return "none"
    lines = [
        f"- `{row.folder}`: {row.commits} commits, +{row.added} / -{row.removed} lines, {row.files} files"
        for row in growth_rows
    ]
    for rel_path in area_files:
        count = _file_commits_in_window(repo_root, rel_path)
        lines.append(f"- `{rel_path}`: {count} commits")
    return "\n".join(lines)


def _scan_carried_notes_dir(
    repo_root: Path, area_file_set: frozenset[str]
) -> list[str]:
    items: list[str] = []
    for note in read_ledger(repo_root):
        where_file = strip_line_suffix(note.where)
        cited = {strip_line_suffix(f) for f in note.related_files} | (
            {where_file} if where_file else set()
        )
        if cited & area_file_set:
            rel = f"{LEDGER_DIR.as_posix()}/{note.id}.md"
            items.append(
                f"- `{rel}` ({note.kind.value}): {note.title} (`{note.where}`)"
            )
    return items


def _scan_plan_runs(repo_root: Path, area_file_set: frozenset[str]) -> list[str]:
    plan_runs_dir = repo_root / "docs/runs/plan-runs"
    if not plan_runs_dir.is_dir():
        return []
    items: list[str] = []
    for path in sorted(plan_runs_dir.glob("*.md")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if "— carried —" not in line and "-- carried --" not in line:
                continue
            if any(area_file in line for area_file in area_file_set):
                cleaned = line.strip().removeprefix("- ").strip()
                items.append(f"- `docs/runs/plan-runs/{path.name}`: {cleaned}")
    return items


def _scan_build_runs(repo_root: Path, area_file_set: frozenset[str]) -> list[str]:
    build_runs_dir = repo_root / "docs/runs/build-runs"
    if not build_runs_dir.is_dir():
        return []
    items: list[str] = []
    for tasks_path in sorted(build_runs_dir.glob("*/tasks.md")):
        text = tasks_path.read_text(encoding="utf-8")
        if "## Findings" not in text:
            continue
        findings_part = text.split("## Findings", 1)[1].split("\n## ", 1)[0]
        for line in findings_part.splitlines():
            stripped = line.strip()
            if not stripped.startswith("|") or stripped.startswith("|---"):
                continue
            cells = [c.strip() for c in _TABLE_SPLIT.split(stripped[1:-1])]
            if len(cells) < _FINDINGS_TABLE_COLS or cells[0] == "ID":
                continue
            row_id, _source, where, ending, note_col = cells[:_FINDINGS_TABLE_COLS]
            if not ending.startswith("carried"):
                continue
            where_path = strip_line_suffix(where)
            if where_path in area_file_set or any(
                af in f"{where} {note_col}" for af in area_file_set
            ):
                rel = f"docs/runs/build-runs/{tasks_path.parent.name}/tasks.md"
                items.append(f"- `{rel}` ({row_id}): `{where}` — {ending} — {note_col}")
    return items


def _render_carried_findings_section(
    repo_root: Path, area_file_set: frozenset[str]
) -> str:
    items = [
        *_scan_carried_notes_dir(repo_root, area_file_set),
        *_scan_plan_runs(repo_root, area_file_set),
        *_scan_build_runs(repo_root, area_file_set),
    ]
    return "\n".join(items) if items else "none"


def _render_open_gaps_section(repo_root: Path, area_file_set: frozenset[str]) -> str:
    gaps_path = repo_root / ".agents/open-gaps.md"
    if not gaps_path.is_file():
        return "none"
    text = gaps_path.read_text(encoding="utf-8")
    items: list[str] = []

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|") or stripped.startswith("|---"):
            continue
        cells = [c.strip() for c in _TABLE_SPLIT.split(stripped[1:-1])]
        if not any(
            _OPEN_TOKEN.search(cell) and not _RESOLVED_TOKEN.search(cell)
            for cell in cells
        ):
            continue
        if any(af in stripped for af in area_file_set):
            items.append(f"- {stripped}")

    for match in re.finditer(
        r"^##\s+([^\n]+)\n(.*?)(?=^##\s+|\^#\s+|\Z)",
        text,
        re.MULTILINE | re.DOTALL,
    ):
        heading = match.group(1).strip()
        body = match.group(2)
        if _RESOLVED_TOKEN.search(heading):
            continue
        status_line = next(
            (ln for ln in body.splitlines() if ln.strip().startswith("**Status:**")),
            "",
        )
        if _RESOLVED_TOKEN.search(status_line):
            continue
        if not (_OPEN_TOKEN.search(heading) or _OPEN_TOKEN.search(status_line)):
            continue
        matched_files = sorted(af for af in area_file_set if af in body)
        if matched_files:
            cited_str = ", ".join(f"`{af}`" for af in matched_files)
            items.append(f"- {heading} (cites: {cited_str})")

    return "\n".join(items) if items else "none"


def _load_specs_and_notes(
    repo_root: Path,
) -> tuple[list[SpecRecord], list[NoteRecord]]:
    specs: list[SpecRecord] = []
    specs_dir = repo_root / "docs/specs"
    if specs_dir.is_dir():
        for path in sorted(specs_dir.glob("*.md")):
            if path.name.startswith("backfill-"):
                continue
            rel = f"docs/specs/{path.name}"
            specs.append(parse_spec(rel, path.read_text(encoding="utf-8")))

    notes: list[NoteRecord] = []
    notes_dir = repo_root / "docs/decision-notes"
    if notes_dir.is_dir():
        for path in sorted(notes_dir.glob("*.md")):
            rel = f"docs/decision-notes/{path.name}"
            notes.append(parse_note(rel, path.read_text(encoding="utf-8")))

    return specs, notes


def _collect_amendments(
    specs: list[SpecRecord],
) -> dict[str, list[tuple[str, tuple[str, ...]]]]:
    amendments: dict[str, list[tuple[str, tuple[str, ...]]]] = {}
    for spec in specs:
        if first_status_word(spec.status) not in ("Approved", "Built"):
            continue
        for rec in spec.related_designs:
            if rec.kind == "amend" and rec.valid and rec.amended_ids:
                amendments.setdefault(rec.target_path, []).append(
                    (spec.path, rec.amended_ids)
                )
    return amendments


def _unbuilt_entries(
    specs: list[SpecRecord], notes: list[NoteRecord]
) -> list[_UnbuiltDesignEntry]:
    entries = [
        _UnbuiltDesignEntry(
            path=spec.path,
            title=spec.title or Path(spec.path).stem,
            status_label="Approved",
            cited_files=spec.cited_files,
        )
        for spec in specs
        if spec.is_unbuilt
    ]
    for note in notes:
        if note.is_unbuilt:
            ids_str = ", ".join(note.unbuilt_decisions)
            entries.append(
                _UnbuiltDesignEntry(
                    path=note.path,
                    title=note.title or Path(note.path).stem,
                    status_label=f"{note.status} ({ids_str})",
                    cited_files=frozenset(note.related_files),
                )
            )
    return sorted(entries, key=lambda item: item.path)


def _format_amendment_suffix(
    target_path: str,
    amendments: dict[str, list[tuple[str, tuple[str, ...]]]],
) -> str:
    records = amendments.get(target_path, [])
    if not records:
        return ""
    clauses = [
        f"amended by `{spec_path}` ({', '.join(d_ids)})" for spec_path, d_ids in records
    ]
    return "; " + "; ".join(clauses)


def _format_title_line(
    entry: _UnbuiltDesignEntry,
    amendments: dict[str, list[tuple[str, tuple[str, ...]]]],
) -> str:
    folders = sorted(
        {PurePosixPath(path).parent.as_posix() for path in entry.cited_files}
    )
    folders_str = ", ".join(folders) if folders else "none"
    amend_str = _format_amendment_suffix(entry.path, amendments)
    return f"- `{entry.path}` — {entry.title} [{entry.status_label}] (folders: {folders_str}{amend_str})"


def build_area_history_packet(
    repo_root: Path, area_files: list[Path] | tuple[Path, ...]
) -> str:
    """Build the 5-section markdown area history packet for `area_files`."""
    normalized_files = _normalize_area_files(repo_root, area_files)
    area_file_set = frozenset(normalized_files)
    area_folders = sorted(
        {PurePosixPath(path).parent.as_posix() for path in normalized_files}
    )

    specs, notes = _load_specs_and_notes(repo_root)
    amendments = _collect_amendments(specs)
    unbuilt = _unbuilt_entries(specs, notes)

    overlapping_lines: list[str] = []
    for entry in unbuilt:
        shared = sorted(entry.cited_files & area_file_set)
        if not shared:
            continue
        shared_str = ", ".join(f"`{path}`" for path in shared)
        amend_str = _format_amendment_suffix(entry.path, amendments)
        overlapping_lines.append(
            f"- `{entry.path}` — {entry.title} [{entry.status_label}] (shared: {shared_str}{amend_str})"
        )

    title_lines = [_format_title_line(entry, amendments) for entry in unbuilt]

    sections = [
        "# Area History Packet",
        f"## Area growth ({HISTORY_WINDOW_WEEKS} weeks)\n"
        + _render_growth_section(repo_root, area_folders, normalized_files),
        "## Carried findings\n"
        + _render_carried_findings_section(repo_root, area_file_set),
        "## Open gaps\n" + _render_open_gaps_section(repo_root, area_file_set),
        "## Path-overlapping unbuilt designs\n"
        + ("\n".join(overlapping_lines) if overlapping_lines else "none"),
        "## Unbuilt designs title list\n"
        + ("\n".join(title_lines) if title_lines else "none"),
    ]
    return "\n\n".join(sections) + "\n"
