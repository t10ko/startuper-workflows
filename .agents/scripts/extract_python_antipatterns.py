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
        description="Extract Python antipatterns and suspicious optional-arg shims.",
    )
    parser.add_argument(
        "--scope",
        choices=["src", "src-tooling"],
        default="src-tooling",
        help="Scan scope for the extraction report.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Markdown file path to write.",
    )
    parser.add_argument(
        "--paths",
        nargs="*",
        type=Path,
        default=[],
        help="Specific files or directories to scan. Overrides --scope when present.",
    )
    return parser.parse_args()


def main() -> int:
    scanner_module = importlib.import_module(
        "agentic_workflows.python_antipattern_scanner"
    )
    args = _parse_args()
    if args.paths:
        try:
            operands = resolve_operand_paths(Path.cwd(), args.paths)
        except ScanPathError as exc:
            print(exc, file=sys.stderr)  # noqa: T201
            return 2
        not_python = [
            operand
            for operand in operands
            if operand.is_file() and operand.suffix != ".py"
        ]
        if not_python:
            print(  # noqa: T201
                "--paths operands are not Python files (pass .py files or "
                "directories): " + ", ".join(str(operand) for operand in not_python),
                file=sys.stderr,
            )
            return 2
        report = scanner_module.build_paths_antipattern_report(Path.cwd(), operands)
    else:
        report = scanner_module.build_repo_antipattern_report(
            Path.cwd(), scope=args.scope
        )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        scanner_module.render_markdown_report(report),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
