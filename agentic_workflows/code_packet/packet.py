"""Assemble a code packet cut to a character budget."""

from __future__ import annotations

import ast
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from agentic_workflows.code_packet.python_source import (
    Definition,
    SourceFile,
    Symbol,
    signature,
    summary,
)

WHOLE_FILE_LINES = 120
MAX_CALLERS = 12
MAX_TESTS = 10
MAX_METHODS = 12
MAX_TEST_BODIES = 3


@dataclass(frozen=True)
class Section:
    title: str
    text: str


def _rg(root: Path, *args: str) -> list[str]:
    rg = shutil.which("rg")
    if rg is None:
        raise ValueError("ripgrep (rg) not found in PATH")
    result = subprocess.run(
        [rg, *args], cwd=root, capture_output=True, text=True, check=False
    )
    if result.returncode > 1:
        raise ValueError(f"rg {' '.join(args)}: {result.stderr.strip()}")
    return result.stdout.splitlines()


def _public_methods(node: Definition) -> list[str]:
    if not isinstance(node, ast.ClassDef):
        return []
    methods = [
        f"  - {item.lineno} `{signature(item)}`"
        for item in node.body
        if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef)
        and (item.name == "__init__" or not item.name.startswith("_"))
    ]
    return methods[:MAX_METHODS]


def _module_name(path: Path) -> str:
    parts = (
        path.parent.parts if path.name == "__init__.py" else path.with_suffix("").parts
    )
    return ".".join(parts)


def _numbered(source: SourceFile, node: ast.stmt) -> str:
    decorators = node.decorator_list if isinstance(node, Definition) else []
    first = min([node.lineno, *(item.lineno for item in decorators)])
    if node.end_lineno is None:
        raise ValueError(f"{source.path.as_posix()}:{node.lineno} has no end line")
    rows = [f"{n:>5}  {source.lines[n - 1]}" for n in range(first, node.end_lineno + 1)]
    return "```python\n" + "\n".join(rows) + "\n```"


def _nested(outer: Symbol, symbols: list[Symbol]) -> list[Symbol]:
    return [
        s
        for s in symbols
        if s != outer
        and outer.first_line <= s.first_line <= s.last_line <= outer.last_line
    ]


class Packet:
    """Builds sections over one checkout, parsing each file once."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self._parsed: dict[Path, SourceFile] = {}

    def source(self, path: Path) -> SourceFile:
        if path not in self._parsed:
            self._parsed[path] = SourceFile(self.root, path)
        return self._parsed[path]

    def module_file(self, dotted: str) -> Path | None:
        base = Path(*dotted.split("."))
        for path in (base.with_suffix(".py"), base / "__init__.py"):
            if dotted and (self.root / path).is_file():
                return path
        return None

    def symbol_sections(
        self, symbols: list[Symbol], outlined: set[Path]
    ) -> list[Section]:
        sections: list[Section] = []
        for path in dict.fromkeys(symbol.path for symbol in symbols):
            if path in outlined:
                sections.append(self._outline(path))
            in_file = [symbol for symbol in symbols if symbol.path == path]
            sections.extend(
                self._symbol(symbol, _nested(symbol, in_file)) for symbol in in_file
            )
        return sections

    def signature_sections(self, entries: list[str]) -> list[Section]:
        return [self._signature(entry) for entry in entries]

    def _signature(self, entry: str) -> Section:
        path, separator, name = entry.partition("::")
        if not separator or not path or not name:
            raise ValueError(f"{entry}: expected <repo-relative path>::<dotted name>")
        target = Path(path)
        full = self.root / target
        if not full.is_file():
            raise ValueError(f"{entry}: no such file under {self.root}")
        if target.suffix != ".py":
            return self._text_signature(entry, target, name)
        source = self.source(target)
        try:
            symbol = source.find(name)
        except ValueError:
            raise ValueError(f"{entry}: no def or class of that name") from None
        node = symbol.node
        first_body = node.body[0].lineno
        header = (
            source.lines[symbol.first_line - 1 : first_body - 1]
            if first_body > node.lineno
            else [signature(node)]
        )
        doc = ast.get_docstring(node)
        indent = " " * (node.col_offset + 4)
        shown = [*header, f'{indent}"""{doc.splitlines()[0]}"""'] if doc else header
        text = "\n".join(
            [
                f"## {entry} — signature, line {symbol.first_line}",
                "```python",
                *shown,
                "```",
            ]
        )
        return Section(f"{entry} signature", text)

    def _text_signature(self, entry: str, target: Path, name: str) -> Section:
        """Non-Python signature fallback: locate the first declaration line matching `name`."""
        lines = (self.root / target).read_text(encoding="utf-8", errors="replace").splitlines()
        leaf = name.rsplit(".", 1)[-1]
        hit = next(
            (idx for idx, line in enumerate(lines, 1) if leaf in line),
            None,
        )
        if hit is None:
            return self.file_section(target, whole=False)
        end = min(len(lines), hit + 5)
        snippet = "\n".join(f"{n:>5}  {lines[n - 1]}" for n in range(hit, end + 1))
        text = f"## {entry} — lines {hit}-{end}\n```\n{snippet}\n```"
        return Section(f"{entry} signature", text)

    def file_section(self, path: Path, *, whole: bool) -> Section:
        title = path.as_posix()
        full = self.root / path
        if not full.is_file():
            return Section(title, f"## {title} — new file")
        if whole:
            lines = full.read_text(encoding="utf-8").splitlines()
            numbered = "\n".join(f"{n:>5}  {line}" for n, line in enumerate(lines, 1))
            return Section(
                title, f"## {title} — {len(lines)} lines\n```\n{numbered}\n```"
            )
        if path.suffix == ".py":
            return self._outline(path)
        lines = full.read_text(encoding="utf-8").splitlines()
        if len(lines) <= WHOLE_FILE_LINES:
            numbered = "\n".join(f"{n:>5}  {line}" for n, line in enumerate(lines, 1))
            return Section(title, f"## {title}\n```\n{numbered}\n```")
        headings = [
            f"- {n} {line}" for n, line in enumerate(lines, 1) if line.startswith("#")
        ]
        outline = "\n".join(headings) or "(no headings; read the range you need)"
        return Section(title, f"## {title} — {len(lines)} lines, headings\n{outline}")

    def _outline(self, path: Path) -> Section:
        source = self.source(path)
        dotted = _module_name(path)
        tests = (
            _rg(self.root, "-l", "-w", "-F", "--", dotted, "tests")
            if (self.root / "tests").is_dir()
            else []
        )
        lines = [
            f"## {path.as_posix()} — {len(source.lines)} lines, outline",
            *source.outline(),
            f"Tests that import `{dotted}`: "
            + (", ".join(sorted(tests)[:MAX_TESTS]) or "none"),
        ]
        return Section(path.as_posix(), "\n".join(lines))

    def _symbol(self, symbol: Symbol, shown_apart: list[Symbol]) -> Section:
        source = self.source(symbol.path)
        lines = [
            f"## {symbol.address} — lines {symbol.first_line}-{symbol.last_line}",
            "```python",
            source.body(symbol, shown_apart),
            "```",
            "Relies on:",
            *(
                self._dependencies(source, symbol, shown_apart)
                or ["- nothing else in the repository"]
            ),
            *self._callers(symbol),
        ]
        return Section(symbol.address, "\n".join(lines))

    def _dependencies(
        self, source: SourceFile, symbol: Symbol, shown_apart: list[Symbol]
    ) -> list[str]:
        found: dict[tuple[Path, str], ast.stmt] = {}
        own = symbol.name.split(".")[0]
        for name, attribute in source.used_names(symbol, shown_apart):
            for path, defined in self._resolve(source, own, name, attribute):
                node = self._definition(path, defined)
                if node is not None and (path, defined) != (symbol.path, symbol.name):
                    found[(path, defined)] = node
        return [self._describe(path, node) for (path, _), node in found.items()]

    def _resolve(
        self, source: SourceFile, own: str, name: str, attribute: str | None
    ) -> list[tuple[Path, str]]:
        if name in ("self", "cls") and attribute is not None:
            return [(source.path, f"{own}.{attribute}")]
        if name in source.imports:
            module, imported = source.imports[name]
            if attribute is None and imported is not None:
                target = self.module_file(module)
                return [(target, imported)] if target else []
            dotted = module if imported is None else f"{module}.{imported}"
            target = self.module_file(dotted)
            return [(target, attribute)] if target and attribute else []
        if attribute is None and name in source.top and name != own:
            return [(source.path, name)]
        return []

    def _definition(self, path: Path, name: str) -> ast.stmt | None:
        source = self.source(path)
        if "." in name:
            matches = [s.node for s in source.symbols if s.name == name]
            return matches[0] if matches else None
        return source.top.get(name)

    def _describe(self, path: Path, node: ast.stmt) -> str:
        where = f"- {path.as_posix()}:{node.lineno}"
        if isinstance(node, Definition):
            about = summary(node)
            line = f"{where} `{signature(node)}`" + (f" — {about}" if about else "")
            return "\n".join([line, *_public_methods(node)])
        first = self.source(path).lines[node.lineno - 1].strip()
        return f"{where} `{first[:160]}`"

    def _callers(self, symbol: Symbol) -> list[str]:
        owner, _, name = symbol.name.rpartition(".")
        if name == "__init__":
            owner, name = "", owner
        if owner:
            pattern = ["-F", f".{name}("]
            files = ["."]
        else:
            leaf = _module_name(symbol.path).rsplit(".", 1)[-1]
            named = _rg(self.root, "-l", "-w", "-F", "--glob", "*.py", "--", leaf, ".")
            pattern = ["-w", "-F", name]
            files = sorted(
                {Path(p).as_posix() for p in named} | {symbol.path.as_posix()}
            )
        rows: list[str] = []
        for row in _rg(self.root, "-n", "-H", "--glob", "*.py", *pattern, "--", *files):
            raw_path, line, text = row.split(":", 2)
            path = Path(raw_path)
            inside = (
                path == symbol.path
                and symbol.first_line <= int(line) <= symbol.last_line
            )
            if not inside and not text.lstrip().startswith(("from ", "import ")):
                rows.append(f"- {path.as_posix()}:{line} `{text.strip()[:160]}`")
        shown = sorted(rows)[:MAX_CALLERS]
        more = len(rows) - len(shown)
        tail = [f"- and {more} more: `rg -n {' '.join(pattern)}`"] if more else []
        return [f"Called from ({len(rows)}):", *shown, *tail]

    def test_sections(self, symbols: list[Symbol]) -> list[Section]:
        sections: list[Section] = []
        for symbol in symbols:
            tests = self._calling_tests(symbol)
            if tests:
                sections.append(self._tests_section(symbol, tests))
        return sections

    def _calling_tests(self, symbol: Symbol) -> list[Symbol]:
        if not (self.root / "tests").is_dir():
            return []
        owner, _, name = symbol.name.rpartition(".")
        leaf = owner if name == "__init__" else name
        dotted = _module_name(symbol.path)
        files = _rg(
            self.root, "-l", "-w", "-F", "--glob", "*.py", "--", dotted, "tests"
        )
        found: list[Symbol] = []
        for path in sorted(Path(item) for item in files):
            source = self.source(path)
            found.extend(
                test
                for test in source.symbols
                if test.name.rpartition(".")[2].startswith("test_")
                and any(leaf in used for used in source.used_names(test, []))
            )
        return found

    def _tests_section(self, symbol: Symbol, tests: list[Symbol]) -> Section:
        shown = tests[:MAX_TEST_BODIES]
        lines = [f"## Tests calling {symbol.address} — {len(shown)} of {len(tests)}"]
        uses: dict[str, tuple[SourceFile, ast.stmt]] = {}
        for test in shown:
            source = self.source(test.path)
            lines += [f"### {test.address}", _numbered(source, test.node)]
            uses.update(self._test_uses(source, test))
        lines += [
            f"- {test.path.as_posix()}:{test.first_line} `{test.name}`"
            for test in tests[MAX_TEST_BODIES:MAX_TESTS]
        ]
        for address, (source, node) in uses.items():
            lines += [f"### {address}", _numbered(source, node)]
        return Section(f"{symbol.address} tests", "\n".join(lines))

    def _test_uses(
        self, source: SourceFile, test: Symbol
    ) -> dict[str, tuple[SourceFile, ast.stmt]]:
        found: dict[str, tuple[SourceFile, ast.stmt]] = {}
        for name, attribute in source.used_names(test, []):
            node = source.top.get(name)
            if attribute is None and node is not None and not name.startswith("test_"):
                found[f"{source.path.as_posix()}::{name}"] = (source, node)
        if not isinstance(test.node, ast.FunctionDef | ast.AsyncFunctionDef):
            return found
        for argument in test.node.args.args + test.node.args.kwonlyargs:
            holder = self._fixture_file(source, argument.arg)
            if holder is not None:
                found[f"{holder.path.as_posix()}::{argument.arg}"] = (
                    holder,
                    holder.top[argument.arg],
                )
        return found

    def _fixture_file(self, source: SourceFile, name: str) -> SourceFile | None:
        if name in source.top:
            return source
        for folder in source.path.parents:
            conftest = folder / "conftest.py"
            if (self.root / conftest).is_file() and name in self.source(conftest).top:
                return self.source(conftest)
        return None


def fit(header: str, sections: list[Section], max_chars: int) -> tuple[str, list[str]]:
    """Keep sections in order while they fit; name every one left out."""
    parts = [header]
    left_out: list[str] = []
    used = len(header)
    for section in sections:
        if used + len(section.text) + 2 <= max_chars:
            parts.append(section.text)
            used += len(section.text) + 2
        else:
            left_out.append(section.title)
    if left_out:
        parts.append("Left out, over the budget: " + ", ".join(left_out))
    return "\n\n".join(parts) + "\n", left_out
