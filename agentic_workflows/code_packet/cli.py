"""The code-packet command line: write the code an agent works on and relies on.

Run as `python3 .agents/scripts/code_packet.py --root <checkout> ...`.
"""

from __future__ import annotations

import argparse
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from agentic_workflows.code_packet.packet import Packet, Section, fit
from agentic_workflows.code_packet.python_source import Symbol

_RENAME_PATHS = 2
_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")

_HEADER_TEMPLATE = """# Code packet

Do not re-read a file or spec section this packet already covers; open source only for a name it does not define.

It holds, cut to function level, what this work needs: the spec requirements and decisions a task's acceptance lines cite, quoted; each named function's full body with line numbers, the signatures of the repository code it uses, and where it is called from; an outline of each file the work owns or changed; and the tests that call each function, with the helpers, constants, and fixtures those tests use. Line numbers are as of the packet's writing; after an edit they shift. A section the budget left out is named at the end.

To gather more, follow `.agents/references/context-gathering.md`. Rebuild or extend this packet with:

`{command}`"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="code_packet")
    parser.add_argument("--root", type=Path, default=Path())
    parser.add_argument(
        "--symbol",
        action="append",
        default=[],
        help="a function to include in full: path/to/file.py::name or ::Class.method",
    )
    parser.add_argument(
        "--file",
        action="append",
        default=[],
        type=Path,
        help="a file the work owns: Python gets an outline, other text in full",
    )
    parser.add_argument(
        "--diff", metavar="BASE", help="every function changed since BASE"
    )
    parser.add_argument(
        "--scope",
        action="append",
        default=[],
        help="limit --diff to these paths; a renamed file's other path is added",
    )
    parser.add_argument(
        "--diff-out",
        type=Path,
        help="also write the --scope-limited diff text here (a fixer batch's diff)",
    )
    parser.add_argument("--max-chars", type=int, default=60_000)
    parser.add_argument(
        "--out", type=Path, help="write here instead of standard output"
    )
    return parser


def _git(root: Path, *args: str) -> str:
    git = shutil.which("git")
    if git is None:
        raise ValueError("git executable not found in PATH")
    result = subprocess.run(
        [git, *args], cwd=root, capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        raise ValueError(f"git {' '.join(args)}: {result.stderr.strip()}")
    return result.stdout


def changed_lines(root: Path, base: str, scope: list[str]) -> dict[Path, list[int]]:
    diff = _git(
        root,
        "diff",
        "-U0",
        "--no-color",
        "--src-prefix=a/",
        "--dst-prefix=b/",
        base,
        "--",
        *scope,
    )
    changed: dict[Path, list[int]] = {}
    current: Path | None = None
    for row in diff.splitlines():
        if row.startswith("+++ "):
            current = (
                None if row == "+++ /dev/null" else Path(row.removeprefix("+++ b/"))
            )
        elif current is not None and (match := _HUNK.match(row)):
            start = int(match.group(1))
            count = 1 if match.group(2) is None else int(match.group(2))
            changed.setdefault(current, []).extend(
                range(start, start + count) if count else [max(start, 1)]
            )
    untracked = _git(root, "ls-files", "--others", "--exclude-standard", "--", *scope)
    for name in untracked.splitlines():
        target = root / name
        if not target.is_file():
            continue
        try:
            lines = target.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        changed[Path(name)] = list(range(1, len(lines) + 1))
    return changed


def scope_with_renames(root: Path, base: str, scope: list[str]) -> list[str]:
    status = _git(root, "diff", "--name-status", "-M", "--no-color", base)
    partner: dict[str, str] = {}
    for row in status.splitlines():
        kind, *paths = row.split("\t")
        if kind.startswith("R") and len(paths) == _RENAME_PATHS:
            partner[paths[0]], partner[paths[1]] = paths[1], paths[0]
    return list(
        dict.fromkeys([*scope, *(partner[name] for name in scope if name in partner)])
    )


def scoped_diff(root: Path, base: str, scope: list[str]) -> str:
    return _git(root, "diff", "-M", "--no-color", base, "--", *scope)


def _diff_targets(
    packet: Packet, base: str, scope: list[str]
) -> tuple[list[Symbol], list[Path]]:
    found: list[Symbol] = []
    other_files: list[Path] = []
    for path, lines in changed_lines(packet.root, base, scope).items():
        if not (packet.root / path).is_file():
            continue
        if path.suffix != ".py":
            other_files.append(path)
            continue
        source = packet.source(path)
        found.extend(s for line in lines if (s := source.enclosing(line)) is not None)
    return list(dict.fromkeys(found)), list(dict.fromkeys(other_files))


def _named_symbols(
    packet: Packet, addresses: list[str]
) -> tuple[list[Symbol], list[Path]]:
    symbols: list[Symbol] = []
    other_files: list[Path] = []
    for address in addresses:
        path, separator, name = address.partition("::")
        if not separator or not name:
            raise ValueError(f"{address}: expected path/to/file::name")
        target = Path(path)
        if not (packet.root / target).is_file():
            raise ValueError(f"{address}: no such file under {packet.root}")
        if target.suffix != ".py":
            other_files.append(target)
            continue
        symbols.append(packet.source(target).find(name))
    return symbols, list(dict.fromkeys(other_files))


def _command(argv: list[str]) -> str:
    kept: list[str] = []
    skip = False
    for item in argv:
        if skip:
            skip = False
        elif item == "--out":
            skip = True
        elif not item.startswith("--out="):
            kept.append(item)
    return shlex.join(["python3", ".agents/scripts/code_packet.py", *kept])


def render_packet(
    root: Path,
    symbols: list[str],
    files: list[Path],
    diff: str | None,
    scope: list[str],
    max_chars: int,
    command: str,
    quotes: list[Section],
    consumes: list[str],
    whole_files: bool,
    *,
    full_consumes: list[str] | None = None,
) -> tuple[str, int, int]:
    packet = Packet(root)
    named, named_other = _named_symbols(packet, symbols)
    in_run, in_run_other = _named_symbols(packet, full_consumes or [])
    changed, diff_other = _diff_targets(packet, diff, scope) if diff else ([], [])
    found = list(dict.fromkeys(named + changed))
    outlined = {symbol.path for symbol in changed}
    if not whole_files:
        outlined |= {path for path in files if path.suffix == ".py"}
    code = packet.symbol_sections(found, outlined)
    covered = {section.title for section in code}
    extra_files = list(dict.fromkeys([*files, *named_other, *in_run_other, *diff_other]))
    code.extend(
        packet.file_section(path, whole=whole_files)
        for path in extra_files
        if path.as_posix() not in covered
    )
    sections: list[Section] = [
        *quotes,
        *packet.signature_sections(consumes),
        *packet.symbol_sections(in_run, set()),
        *code,
        *packet.test_sections(found),
    ]
    header = _HEADER_TEMPLATE.format(command=command)
    text, left_out = fit(header.strip(), sections, max_chars)
    return text, len(sections) - len(left_out), len(left_out)


def write_packet(args: argparse.Namespace, argv: list[str]) -> str:
    if not (args.symbol or args.file or args.diff):
        raise ValueError("name at least one --symbol, --file, or --diff BASE")
    if args.diff_out is not None and not (args.diff and args.scope):
        raise ValueError("--diff-out needs --diff BASE and at least one --scope")
    scope = (
        scope_with_renames(args.root, args.diff, args.scope)
        if args.diff and args.scope
        else args.scope
    )
    if args.diff_out is not None:
        args.diff_out.parent.mkdir(parents=True, exist_ok=True)
        args.diff_out.write_text(
            scoped_diff(args.root, args.diff, scope), encoding="utf-8"
        )
    text, written, left_out = render_packet(
        args.root,
        args.symbol,
        args.file,
        args.diff,
        scope,
        args.max_chars,
        _command(argv),
        quotes=[],
        consumes=[],
        whole_files=False,
    )
    if args.out is None:
        sys.stdout.write(text)
        return ""
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    return (
        f"{args.out.as_posix()}: {len(text)} chars, "
        f"{written} sections, {left_out} left out"
    )


def run(argv: list[str]) -> int:
    args = build_parser().parse_args(argv)
    try:
        summary_line = write_packet(args, argv)
    except (ValueError, OSError) as error:
        sys.stderr.write(f"code_packet: {error}\n")
        return 2
    if summary_line:
        sys.stdout.write(summary_line + "\n")
    return 0


def main(argv: list[str] | None = None) -> int:
    return run(sys.argv[1:] if argv is None else argv)
