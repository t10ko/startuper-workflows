"""Mark landed specs `Built` and update realized decision notes on the run branch."""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from agentic_workflows.design_records import (
    RealizesTarget,
    first_status_word,
    parse_note,
    parse_spec,
    render_note_realized,
    render_spec_built,
)
from agentic_workflows.git_checkout_resolution import (
    AGENT_WORKTREE_ROOT,
    main_checkout_root,
)
from agentic_workflows.implement_run.task_file import TaskFile

_RUN_SLUG_RE = re.compile(r"[a-z0-9][a-z0-9-]*")


@dataclass(frozen=True)
class MarkBuiltResult:
    updated_specs: tuple[str, ...]
    updated_notes: tuple[str, ...]
    committed: bool


def _resolve_target_tree(root: Path, run_slug: str) -> Path:
    worktree_candidate = root / AGENT_WORKTREE_ROOT / run_slug
    if (worktree_candidate / "docs").is_dir():
        return worktree_candidate
    return root


def _carried_unbuilt_specs(tasks: TaskFile) -> set[str]:
    if "## Findings" not in tasks.lines:
        return set()
    spec_map = {alias: path.as_posix() for alias, path in tasks.specs().items()}
    unbuilt: set[str] = set()
    for row in tasks.rows("Findings"):
        ending = row.cells.get("Ending", "").strip()
        if not ending.startswith("carried"):
            continue
        combined = f"{row.cells.get('Where', '')} {row.cells.get('Batch or note', '')}"
        for alias, spec_posix in spec_map.items():
            if f"{alias}:REQ-" in combined or spec_posix in combined:
                unbuilt.add(spec_posix)
    return unbuilt


def _commit_changes(target_tree: Path, run_slug: str, changed_files: list[str]) -> bool:
    if not (target_tree / ".git").exists():
        raise ValueError(
            f"Cannot commit mark-built changes: {target_tree} is not a git repository or worktree"
        )
    git = shutil.which("git")
    if git is None:
        raise ValueError("git executable not found in PATH")
    add_res = subprocess.run(
        [git, "-C", target_tree.as_posix(), "add", "--", *changed_files],
        capture_output=True,
        text=True,
        check=False,
    )
    if add_res.returncode != 0:
        raise ValueError(f"git add failed: {add_res.stderr.strip()}")
    commit_res = subprocess.run(
        [
            git,
            "-C",
            target_tree.as_posix(),
            "commit",
            "-m",
            f"chore(implement): mark specs built for {run_slug}",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if commit_res.returncode != 0:
        raise ValueError(f"git commit failed: {commit_res.stderr.strip()}")
    return True


def _confine_to_tree(target_tree: Path, path: Path) -> str:
    cleaned = Path(path.as_posix().strip())
    try:
        rel = (target_tree / cleaned).resolve().relative_to(target_tree.resolve())
    except ValueError:
        raise ValueError(f"{path.as_posix()} is outside {target_tree}") from None
    return rel.as_posix()


def _validate_realizes_target(
    target_tree: Path,
    spec_rel: str,
    target: RealizesTarget,
    note_texts: dict[str, str],
    realized_by_note: dict[str, list[str]],
) -> None:
    note_rel = _confine_to_tree(target_tree, Path(target.note_path))
    note_file = target_tree / note_rel
    if not note_file.is_file():
        raise ValueError(
            f"{spec_rel}: Realizes target note not found: {target.note_path}"
        )
    raw_note = note_texts.get(note_rel)
    if raw_note is None:
        raw_note = note_file.read_text(encoding="utf-8")
        note_texts[note_rel] = raw_note
    note = parse_note(note_rel, raw_note)
    done_ids = set(note.built_decisions) | set(note.not_planned)
    idempotent_built = note.status == "built" and all(
        d_id in done_ids for d_id in target.decision_ids
    )
    if note.status not in ("accepted", "partly built") and not idempotent_built:
        raise ValueError(
            f"{spec_rel}: Realizes target note {target.note_path} has status "
            f"{note.status!r} (must be 'accepted' or 'partly built')"
        )
    for d_id in target.decision_ids:
        if d_id not in note.decision_ids:
            known = ", ".join(note.decision_ids) or "none"
            raise ValueError(
                f"{spec_rel}: Realizes target {target.note_path} has unknown "
                f"decision id {d_id} (known: {known})"
            )
    _ = render_note_realized(raw_note, target.decision_ids)
    bucket = realized_by_note.setdefault(note_rel, [])
    for d_id in target.decision_ids:
        if d_id not in bucket:
            bucket.append(d_id)


def _ensure_no_task_file_exists(root: Path, run_slug: str) -> None:
    check_roots = [root]
    main_root = main_checkout_root(root)
    if main_root is not None and main_root not in check_roots:
        check_roots.append(main_root)
    for check_root in check_roots:
        tasks_path = check_root / "docs" / "runs" / "build-runs" / run_slug / "tasks.md"
        if tasks_path.exists():
            raise ValueError(
                f"Cannot pass --spec when {tasks_path} exists; tasks.md owns the run's specs"
            )


def _resolve_landed_specs(
    root: Path,
    *,
    target_tree: Path,
    run_slug: str,
    specs: list[Path] | tuple[Path, ...],
    unbuilt_specs: list[Path] | tuple[Path, ...],
) -> list[str]:
    if specs:
        _ensure_no_task_file_exists(root, run_slug)
        ordered_specs = list(
            dict.fromkeys(_confine_to_tree(target_tree, p) for p in specs)
        )
        carried_excluded: set[str] = set()
    else:
        tasks = TaskFile(root, run_slug)
        ordered_specs = [
            _confine_to_tree(target_tree, p) for p in tasks.specs().values()
        ]
        carried_excluded = _carried_unbuilt_specs(tasks)

    known_spec_paths = set(ordered_specs)
    normalized_unbuilt: set[str] = set()
    for p in unbuilt_specs:
        norm = _confine_to_tree(target_tree, p)
        if norm not in known_spec_paths:
            raise ValueError(
                f"Unknown --unbuilt-spec path {norm!r} (known specs: {sorted(known_spec_paths)})"
            )
        normalized_unbuilt.add(norm)
    excluded = normalized_unbuilt | carried_excluded
    return [spec_rel for spec_rel in ordered_specs if spec_rel not in excluded]


def mark_built(
    root: Path,
    *,
    run_slug: str,
    specs: list[Path] | tuple[Path, ...] = (),
    unbuilt_specs: list[Path] | tuple[Path, ...] = (),
    no_commit: bool = False,
) -> MarkBuiltResult:
    if not _RUN_SLUG_RE.fullmatch(run_slug):
        raise ValueError("run owner: invalid run identity; use the owning run slug")
    target_tree = _resolve_target_tree(root, run_slug)
    landed_specs = _resolve_landed_specs(
        root,
        target_tree=target_tree,
        run_slug=run_slug,
        specs=specs,
        unbuilt_specs=unbuilt_specs,
    )

    spec_texts: dict[str, str] = {}
    note_texts: dict[str, str] = {}
    realized_by_note: dict[str, list[str]] = {}

    for spec_rel in landed_specs:
        spec_file = target_tree / spec_rel
        if not spec_file.is_file():
            raise ValueError(f"Spec not found: {spec_rel}")
        raw_spec = spec_file.read_text(encoding="utf-8")
        spec = parse_spec(spec_rel, raw_spec)
        if first_status_word(spec.status) not in ("Approved", "Built"):
            raise ValueError(
                f"{spec_rel}: cannot mark built from Status {spec.status!r} (must be Approved)"
            )
        _ = render_spec_built(raw_spec, run_slug)
        spec_texts[spec_rel] = raw_spec
        for target in spec.realizes:
            _validate_realizes_target(
                target_tree, spec_rel, target, note_texts, realized_by_note
            )

    changed_files: list[str] = []
    updated_specs: list[str] = []
    updated_notes: list[str] = []

    for spec_rel, raw_spec in spec_texts.items():
        new_spec = render_spec_built(raw_spec, run_slug)
        if new_spec != raw_spec:
            (target_tree / spec_rel).write_text(new_spec, encoding="utf-8")
            changed_files.append(spec_rel)
        updated_specs.append(spec_rel)

    for note_rel, union_ids in realized_by_note.items():
        raw_note = note_texts[note_rel]
        new_note = render_note_realized(raw_note, union_ids)
        if new_note != raw_note:
            (target_tree / note_rel).write_text(new_note, encoding="utf-8")
            changed_files.append(note_rel)
        updated_notes.append(note_rel)

    committed = False
    if changed_files and not no_commit:
        committed = _commit_changes(target_tree, run_slug, changed_files)

    return MarkBuiltResult(
        updated_specs=tuple(updated_specs),
        updated_notes=tuple(updated_notes),
        committed=committed,
    )
