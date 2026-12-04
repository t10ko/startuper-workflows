"""Admit one to three approved specs as one build run."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from agentic_workflows.design_records import (
    SpecRecord,
    first_status_word,
    parse_note,
    parse_spec,
)
from agentic_workflows.implement_run.entry import (
    GRAMMAR,
    EntryError,
    EntryMissing,
    parse_entry,
)
from agentic_workflows.implement_run.spec_checks import criterion_lines
from agentic_workflows.implement_run.task_file import RUNS_DIR

MAX_SPECS = 3
ALIASES = "abc"
_DATED_STEM = re.compile(r"^(\d{4}-\d{2}-\d{2})-(.+)$")


class Refusal(Exception):
    """The group cannot start a run; the message names the spec or run and why."""


@dataclass(frozen=True)
class Admission:
    slug: str
    specs: dict[str, Path]

    @property
    def header(self) -> str:
        pairs = ", ".join(
            f"{alias}={path.as_posix()}" for alias, path in self.specs.items()
        )
        return f"Specs: {pairs}"


def _relative(root: Path, path: Path) -> Path:
    try:
        return (root / path).resolve().relative_to(root.resolve())
    except ValueError:
        raise Refusal(f"{path.as_posix()} is outside the checkout") from None


def _date_and_stem(path: Path) -> tuple[str, str]:
    match = _DATED_STEM.match(path.stem)
    return (match.group(1), match.group(2)) if match else ("", path.stem)


def _validate_links(root: Path, rel: str, spec: SpecRecord) -> None:
    for target in spec.realizes:
        note_file = root / target.note_path
        if not note_file.is_file():
            raise Refusal(f"{rel}: Realizes target note not found: {target.note_path}")
        note = parse_note(target.note_path, note_file.read_text(encoding="utf-8"))
        if note.status not in ("accepted", "partly built"):
            raise Refusal(
                f"{rel}: Realizes target note {target.note_path} has status "
                f"{note.status!r} (must be 'accepted' or 'partly built')"
            )
        for d_id in target.decision_ids:
            if d_id not in note.decision_ids:
                known = ", ".join(note.decision_ids) or "none"
                raise Refusal(
                    f"{rel}: Realizes target {target.note_path} has unknown "
                    f"decision id {d_id} (known: {known})"
                )

    for dep_path in spec.depends_on:
        dep_file = root / dep_path
        if not dep_file.is_file():
            raise Refusal(f"{rel}: Depends on spec not found: {dep_path}")
        dep_spec = parse_spec(dep_path, dep_file.read_text(encoding="utf-8"))
        if not dep_spec.is_built:
            raise Refusal(
                f"{rel}: Depends on unbuilt spec {dep_path} "
                f"(Status is {dep_spec.status!r}; must be Built)"
            )


def _require_ready(root: Path, path: Path, text: str) -> None:
    rel = path.as_posix()
    try:
        spec = parse_spec(rel, text)
    except ValueError as exc:
        raise Refusal(f"{rel}: invalid Realizes header — {exc}") from exc

    for field in spec.duplicate_fields:
        raise Refusal(f"{rel} has {field} twice in its header")

    if spec.is_built:
        raise Refusal(f"{rel} has Status: {spec.status} — spec is already built")
    if first_status_word(spec.status) != "Approved":
        held_status = spec.status or "no value"
        raise Refusal(f"{rel} has Status: {held_status}, not Approved")

    held_readiness = spec.readiness or "no value"
    if held_readiness.split()[:1] != ["Engineering-ready"]:
        raise Refusal(f"{rel} has Readiness: {held_readiness}, not Engineering-ready")

    _validate_links(root, rel, spec)


def _require_entries(path: Path, text: str) -> None:
    rel = path.as_posix()
    missing: list[str] = []
    malformed: list[str] = []
    for criterion, line in criterion_lines(text).items():
        try:
            parse_entry(line)
        except EntryMissing:
            missing.append(criterion)
        except EntryError as error:
            malformed.append(f"{criterion}: {error}")
    reasons: list[str] = []
    if malformed:
        reasons.append(f"{rel} {'; '.join(malformed)}; the grammar is {GRAMMAR}")
    if missing:
        reasons.append(
            f"{rel}: {', '.join(missing)} have no `Entry:` segment; return the "
            "spec through /spec so its ACs gain one"
        )
    if reasons:
        raise Refusal("\n".join(reasons))


def check_entries(root: Path, given: list[Path]) -> None:
    for path in given:
        rel = _relative(root, path)
        _require_entries(rel, (root / rel).read_text(encoding="utf-8"))


def _stored_specs(tasks: Path) -> set[str]:
    found: set[str] = set()
    for line in tasks.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            break
        label, _, value = line.partition(":")
        if label in ("Spec", "Specs"):
            found |= {
                word.split("=")[-1] for word in re.split(r"[\s,]+", value) if word
            }
    return found


def admit(root: Path, given: list[Path]) -> Admission:
    paths = [_relative(root, path) for path in given]
    if len(paths) > MAX_SPECS:
        raise Refusal(f"{len(paths)} specs given; a run takes at most {MAX_SPECS}")
    for path in paths:
        if paths.count(path) > 1:
            raise Refusal(f"{path.as_posix()} is named more than once")
    texts = {path: (root / path).read_text(encoding="utf-8") for path in paths}
    for path, text in texts.items():
        _require_ready(root, path, text)
        _require_entries(path, text)

    ordered = sorted(paths, key=_date_and_stem)
    first = _date_and_stem(ordered[0])[1]
    slug = first if len(ordered) == 1 else f"{first}-plus-{len(ordered) - 1}"
    held = {
        tasks.parent.name: _stored_specs(tasks)
        for tasks in sorted((root / RUNS_DIR).glob("*/tasks.md"))
    }
    for path in ordered:
        for run, specs in held.items():
            if run != slug and path.as_posix() in specs:
                raise Refusal(
                    f"{path.as_posix()} is already in run {run}: a spec builds in one run only"
                )
    group = {path.as_posix() for path in ordered}
    if slug in held and held[slug] != group:
        raise Refusal(
            f"run {slug} holds {', '.join(sorted(held[slug]))}, not this group's specs"
        )
    return Admission(
        slug=slug, specs={ALIASES[index]: path for index, path in enumerate(ordered)}
    )
