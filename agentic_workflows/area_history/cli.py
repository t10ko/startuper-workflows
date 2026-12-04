"""CLI for the area history packet generator (`.agents/scripts/area_history.py`)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from agentic_workflows.area_history.packet import build_area_history_packet
from agentic_workflows.carried_findings import LedgerError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="area_history",
        description="Build the deterministic area history packet for /spec.",
    )
    parser.add_argument(
        "area_files",
        nargs="+",
        type=Path,
        help="One or more repository-relative area file paths.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Optional output markdown file path (prints to stdout when omitted).",
    )
    parser.add_argument(
        "--repo-root",
        "--root",
        dest="repo_root",
        type=Path,
        default=Path(),
        help="Repository checkout root (defaults to current working directory).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    repo_root: Path = args.repo_root
    try:
        packet = build_area_history_packet(repo_root, args.area_files)
    except (ValueError, OSError, LedgerError) as exc:
        sys.stderr.write(f"area_history: {exc}\n")
        return 1
    out_path: Path | None = args.out
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(packet, encoding="utf-8")
    else:
        sys.stdout.write(packet)
    return 0
