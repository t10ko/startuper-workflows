"""Stateless progress-bar renderer for single-session `/lean` and `/implement --lean`."""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from agentic_workflows.implement_run.admission import ALIASES, MAX_SPECS
from agentic_workflows.implement_run.spec_checks import read_all_checks

BAR_WIDTH = 20
LEAN_PHASES = ("build", "review", "verify", "publish", "complete")
LeanPhase = Literal["build", "review", "verify", "publish", "complete"]
_DATED_STEM = re.compile(r"^(\d{4}-\d{2}-\d{2})-(.+)$")


@dataclass(frozen=True)
class LeanProgressInput:
    done: int
    total: int
    checks_passing: int
    checks_total: int
    manual_acs: int
    findings: int
    phase: LeanPhase
    finished: str
    blockers: str
    next_milestone: str


def configure_lean_progress(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--done",
        type=int,
        required=True,
        help="completed steps (>= 1 and <= --total; 0%% pre-work reports are refused)",
    )
    parser.add_argument(
        "--total",
        type=int,
        required=True,
        help="total post-Lock-In steps (S coding slices + 3 closing stages)",
    )
    parser.add_argument(
        "--checks-passing",
        type=int,
        required=True,
        help="runnable acceptance or planned test checks currently passing",
    )
    parser.add_argument(
        "--checks-total",
        type=int,
        default=None,
        help="total runnable checks (required without --spec; derived when --spec is given)",
    )
    parser.add_argument(
        "--manual-acs",
        type=int,
        default=None,
        help="manual acceptance criteria count (derived when --spec is given)",
    )
    parser.add_argument(
        "--spec",
        action="append",
        default=[],
        type=Path,
        help="approved spec path under --root; repeat once per spec (up to 3)",
    )
    parser.add_argument(
        "--findings",
        type=int,
        default=0,
        help="open in-session findings held for review or carried at close",
    )
    parser.add_argument(
        "--phase",
        choices=LEAN_PHASES,
        required=True,
        help="current lifecycle phase",
    )
    parser.add_argument(
        "--finished",
        required=True,
        help="one-line summary of the slice or stage just completed with evidence",
    )
    parser.add_argument(
        "--blockers",
        default="none",
        help="what blocks the next milestone, or 'none'",
    )
    parser.add_argument(
        "--next",
        dest="next_milestone",
        required=True,
        help="the next slice or stage, or 'none — complete' when the PR is open",
    )


def _date_and_stem(path: Path) -> tuple[str, str]:
    match = _DATED_STEM.match(path.stem)
    return (match.group(1), match.group(2)) if match else ("", path.stem)


def _single_line(value: str, label: str) -> str:
    cleaned = value.strip()
    if not cleaned or "\n" in cleaned or "\r" in cleaned:
        raise ValueError(f"{label} must be a non-empty single line")
    return cleaned


def _resolve_spec_counts(root: Path, specs: tuple[Path, ...]) -> tuple[int, int]:
    if len(specs) > MAX_SPECS:
        raise ValueError(
            f"{len(specs)} specs given; lean-progress takes at most {MAX_SPECS}"
        )
    resolved_root = root.resolve()
    rel_paths: list[Path] = []
    for spec in specs:
        try:
            rel = (root / spec).resolve().relative_to(resolved_root)
        except ValueError:
            raise ValueError(f"{spec.as_posix()} is outside the checkout") from None
        if not (root / rel).is_file():
            raise ValueError(f"{rel.as_posix()}: spec file does not exist")
        if rel in rel_paths:
            raise ValueError(f"{rel.as_posix()} is named more than once")
        rel_paths.append(rel)

    ordered = sorted(rel_paths, key=_date_and_stem)
    alias_texts = {
        ALIASES[index]: (root / path).read_text(encoding="utf-8")
        for index, path in enumerate(ordered)
    }
    checks = read_all_checks(alias_texts)
    runnable = sum(1 for check in checks.values() if not check.manual)
    manual = sum(1 for check in checks.values() if check.manual)
    return runnable, manual


def _validate_counts(
    *,
    root: Path,
    done: int,
    total: int,
    checks_passing: int,
    checks_total: int | None,
    manual_acs: int | None,
    specs: tuple[Path, ...],
    findings: int,
) -> tuple[int, int]:
    if total < 1:
        raise ValueError("total must be >= 1")
    if done < 1 or done > total:
        raise ValueError(
            "done must be between 1 and total; never emit a 0% pre-work report "
            "before a slice finishes"
        )
    if findings < 0:
        raise ValueError("findings must be >= 0")

    if specs:
        derived_total, derived_manual = _resolve_spec_counts(root, specs)
        if checks_total is not None and checks_total != derived_total:
            raise ValueError(
                f"checks-total ({checks_total}) disagrees with runnable spec "
                f"checks ({derived_total})"
            )
        if manual_acs is not None and manual_acs != derived_manual:
            raise ValueError(
                f"manual-acs ({manual_acs}) disagrees with manual spec ACs "
                f"({derived_manual})"
            )
        resolved_total, resolved_manual = derived_total, derived_manual
    else:
        if checks_total is None:
            raise ValueError("pass --spec or --checks-total")
        if checks_total < 0:
            raise ValueError("checks-total must be >= 0")
        resolved_manual = 0 if manual_acs is None else manual_acs
        if resolved_manual < 0:
            raise ValueError("manual-acs must be >= 0")
        resolved_total = checks_total

    if checks_passing < 0 or checks_passing > resolved_total:
        raise ValueError(
            f"checks-passing ({checks_passing}) must be between 0 and {resolved_total}"
        )
    return resolved_total, resolved_manual


def _format_findings(findings: int, phase: LeanPhase) -> str:
    if findings == 0:
        return "0"
    if phase in ("build", "review"):
        return f"{findings}, held for the review's one fix wave"
    return f"{findings}, carried to decision notes"


def render_lean_progress(
    root: Path,
    *,
    done: int,
    total: int,
    checks_passing: int,
    checks_total: int | None = None,
    manual_acs: int | None = None,
    specs: tuple[Path, ...] = (),
    findings: int = 0,
    phase: LeanPhase,
    finished: str,
    blockers: str = "none",
    next_milestone: str,
) -> str:
    resolved_total, resolved_manual = _validate_counts(
        root=root,
        done=done,
        total=total,
        checks_passing=checks_passing,
        checks_total=checks_total,
        manual_acs=manual_acs,
        specs=specs,
        findings=findings,
    )
    validated = LeanProgressInput(
        done=done,
        total=total,
        checks_passing=checks_passing,
        checks_total=resolved_total,
        manual_acs=resolved_manual,
        findings=findings,
        phase=phase,
        finished=_single_line(finished, "finished"),
        blockers=_single_line(blockers, "blockers"),
        next_milestone=_single_line(next_milestone, "next"),
    )
    pct = round((validated.done / validated.total) * 100)
    filled = round((pct / 100) * BAR_WIDTH)
    bar = ("█" * filled) + ("░" * (BAR_WIDTH - filled))

    lines = [
        f"Steps done    : [{bar}] {pct:3d}% ({validated.done}/{validated.total} steps done)",
        f"Acceptance    : {validated.checks_passing}/{validated.checks_total} checks passing",
    ]
    if validated.manual_acs > 0:
        lines.append(
            f"Manual ACs    : {validated.manual_acs} "
            "(no check; verified by the owner, never counted above)"
        )
    lines.extend(
        [
            f"Open findings : {_format_findings(validated.findings, validated.phase)}",
            f"Phase         : {validated.phase}",
            f"Finished      : {validated.finished}",
            f"Blockers      : {validated.blockers}",
            f"Next milestone: {validated.next_milestone}",
        ]
    )
    return "\n".join(lines)
