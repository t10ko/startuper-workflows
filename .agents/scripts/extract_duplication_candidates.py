from __future__ import annotations


# --- standalone bootstrap -------------------------------------------------
def _bootstrap() -> None:
    import sys as _sys
    from pathlib import Path as _Path

    here = _Path(__file__).resolve().parent
    for candidate in (here, *here.parents):
        if (candidate / "agentic_workflows" / "__init__.py").is_file():
            _sys.path.insert(0, str(candidate))
            break
    if str(here) not in _sys.path:
        _sys.path.insert(0, str(here))


_bootstrap()
# --------------------------------------------------------------------------

import argparse
import importlib
import sys
from pathlib import Path

from agentic_workflows.scan_path_inputs import ScanPathError, resolve_operand_paths


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Scan the current diff's touched paths (plus bounded "
            "same-directory siblings) for duplication via jscpd, "
            "and write a markdown candidate report for the duplication review."
        ),
    )
    parser.add_argument(
        "--paths",
        nargs="+",
        type=Path,
        required=True,
        help="Touched file paths from the scoped diff.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Markdown file path to write.",
    )
    parser.add_argument(
        "--min-tokens",
        type=int,
        default=None,
        help="Override jscpd's --min-tokens threshold.",
    )
    parser.add_argument(
        "--min-lines",
        type=int,
        default=None,
        help="Override jscpd's --min-lines threshold.",
    )
    return parser.parse_args()


def main() -> int:
    scanner_module = importlib.import_module("agentic_workflows.duplication_scanner")
    args = _parse_args()
    project_root = Path.cwd()

    try:
        operands = resolve_operand_paths(project_root, args.paths)
    except ScanPathError as exc:
        print(exc, file=sys.stderr)  # noqa: T201
        return 2
    scannable = [
        operand
        for operand in operands
        if scanner_module.is_supported_scannable_path(operand)
    ]
    if not scannable:
        report = scanner_module.DuplicationReport(
            scope="code-review-fix-loop",
            scanned_paths=[],
            candidates=[],
            skipped_reason="No supported source files in --paths operands.",
        )
    else:
        kwargs: dict[str, int] = {}
        if args.min_tokens is not None:
            kwargs["min_tokens"] = args.min_tokens
        if args.min_lines is not None:
            kwargs["min_lines"] = args.min_lines

        report = scanner_module.build_duplication_report(
            project_root=project_root,
            touched_paths=scannable,
            jscpd_output_dir=project_root / "verify" / "duplication_reports" / "_jscpd_raw",
            **kwargs,
        )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        scanner_module.render_markdown_report(report),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
