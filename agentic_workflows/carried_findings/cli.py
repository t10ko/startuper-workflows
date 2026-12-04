"""The ledger's command line: `/implement` and `/spec` list the notes near the
files their work changes, add one note per finding they leave unfixed, and
remove each note they fix or refuse. Run it as
`python3 .agents/scripts/carried_findings.py [--root <checkout>] <command>`.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from agentic_workflows.carried_findings.ledger import (
    closest,
    nearby,
    read_ledger,
    render_note,
)
from agentic_workflows.carried_findings.models import (
    LEDGER_DIR,
    CarriedKind,
    CarriedNote,
)
from agentic_workflows.time import utc_now


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="carried_findings")
    parser.add_argument("--root", type=Path, default=Path())
    commands = parser.add_subparsers(dest="command", required=True)

    near = commands.add_parser("near", help="notes in a changed file's folder")
    near.add_argument("--files", nargs="+", required=True)

    nearest = commands.add_parser(
        "closest", help="defect notes nearest the changed files, outside their folders"
    )
    nearest.add_argument("--files", nargs="+", required=True)
    nearest.add_argument("--count", type=int, required=True)

    add = commands.add_parser("add", help="write one note")
    add.add_argument("--id", required=True)
    add.add_argument(
        "--kind", choices=[kind.value for kind in CarriedKind], required=True
    )
    add.add_argument("--files", nargs="+", required=True)
    for field in ("where", "found-by", "title", "what", "severity", "why-not-fixed"):
        add.add_argument(f"--{field}", required=True)

    remove = commands.add_parser("remove", help="delete one fixed or refused note")
    remove.add_argument("--id", required=True)
    return parser


def _near(root: Path, files: tuple[str, ...]) -> int:
    _write_rows(nearby(read_ledger(root), changed=files))
    return 0


def _closest(root: Path, files: tuple[str, ...], count: int) -> int:
    _write_rows(closest(read_ledger(root), changed=files, count=count))
    return 0


def _write_rows(notes: tuple[CarriedNote, ...]) -> None:
    for note in notes:
        sys.stdout.write(f"{note.id}\t{note.kind.value}\t{note.where}\t{note.title}\n")


def _add(root: Path, args: argparse.Namespace) -> int:
    note = CarriedNote(
        id=args.id,
        recorded_on=utc_now().date(),
        kind=CarriedKind(args.kind),
        related_files=tuple(args.files),
        where=args.where,
        found_by=args.found_by,
        title=args.title,
    )
    path = root / LEDGER_DIR / f"{note.id}.md"
    if path.exists():
        sys.stderr.write(f"{path.as_posix()} already exists; pick another id\n")
        return 1
    path.parent.mkdir(parents=True, exist_ok=True)
    text = render_note(
        note, what=args.what, severity=args.severity, why_not_fixed=args.why_not_fixed
    )
    path.write_text(text, encoding="utf-8")
    sys.stdout.write(f"{path.as_posix()}\n")
    return 0


def _remove(root: Path, note_id: str) -> int:
    path = root / LEDGER_DIR / f"{note_id}.md"
    if not path.is_file():
        sys.stderr.write(f"{path.as_posix()} does not exist\n")
        return 1
    path.unlink()
    sys.stdout.write(f"removed {path.as_posix()}\n")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root: Path = args.root
    if args.command == "near":
        return _near(root, tuple(args.files))
    if args.command == "closest":
        return _closest(root, tuple(args.files), args.count)
    if args.command == "add":
        return _add(root, args)
    return _remove(root, args.id)
