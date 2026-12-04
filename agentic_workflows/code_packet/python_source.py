"""Function-level reading of one Python file."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

Definition = ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef


@dataclass(frozen=True)
class Symbol:
    """A function, a class, or a method (`Class.method`) and its lines."""

    path: Path
    name: str
    node: Definition
    first_line: int
    last_line: int

    @property
    def address(self) -> str:
        return f"{self.path.as_posix()}::{self.name}"


def _symbol(path: Path, name: str, node: Definition) -> Symbol:
    if node.end_lineno is None:
        raise ValueError(f"{path.as_posix()}::{name} has no end line")
    first = min([node.lineno, *(item.lineno for item in node.decorator_list)])
    return Symbol(path, name, node, first, node.end_lineno)


def signature(node: Definition) -> str:
    """One line a reader can call or subclass by, without the body."""
    if isinstance(node, ast.ClassDef):
        bases = ", ".join(ast.unparse(item) for item in [*node.bases, *node.keywords])
        return f"class {node.name}({bases}):" if bases else f"class {node.name}:"
    kind = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    returns = f" -> {ast.unparse(node.returns)}" if node.returns else ""
    return f"{kind} {node.name}({ast.unparse(node.args)}){returns}:"


def summary(node: Definition) -> str:
    """The first docstring line, and for a class its declared fields."""
    doc = ast.get_docstring(node)
    parts = [doc.splitlines()[0]] if doc else []
    if isinstance(node, ast.ClassDef):
        fields = [
            ast.unparse(item.target) + ": " + ast.unparse(item.annotation)
            for item in node.body
            if isinstance(item, ast.AnnAssign)
        ]
        if fields:
            parts.append("fields: " + "; ".join(fields))
    return " ".join(parts)


def _bound_names(node: ast.stmt) -> list[str]:
    if isinstance(node, Definition):
        return [node.name]
    if isinstance(node, ast.Assign):
        return [target.id for target in node.targets if isinstance(target, ast.Name)]
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        return [node.target.id]
    if isinstance(node, ast.TypeAlias):
        return [node.name.id]
    return []


def _holding(symbols: list[Symbol], line: int) -> Symbol | None:
    return next((s for s in symbols if s.first_line <= line <= s.last_line), None)


class SourceFile:
    """One parsed Python file under the packet's root."""

    def __init__(self, root: Path, path: Path) -> None:
        self.root = root
        self.path = path
        text = (root / path).read_text(encoding="utf-8")
        self.lines = text.splitlines()
        try:
            self.tree = ast.parse(text, filename=path.as_posix())
        except SyntaxError as error:
            raise ValueError(f"{path.as_posix()}: {error}") from error
        self.symbols = self._symbols()
        self.top = self._top_level()
        self.imports = self._imports()

    def _symbols(self) -> list[Symbol]:
        found: list[Symbol] = []
        for node in self.tree.body:
            if isinstance(node, Definition):
                found.append(_symbol(self.path, node.name, node))
            if isinstance(node, ast.ClassDef):
                found.extend(
                    _symbol(self.path, f"{node.name}.{child.name}", child)
                    for child in node.body
                    if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef)
                )
        return found

    def _top_level(self) -> dict[str, ast.stmt]:
        return {name: node for node in self.tree.body for name in _bound_names(node)}

    def _imports(self) -> dict[str, tuple[str, str | None]]:
        bound: dict[str, tuple[str, str | None]] = {}
        package = list(self.path.parent.parts)
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.asname:
                        bound[alias.asname] = (alias.name, None)
            if isinstance(node, ast.ImportFrom):
                base = package[: len(package) - node.level + 1] if node.level else []
                module = ".".join([*base, *([node.module] if node.module else [])])
                for alias in node.names:
                    bound[alias.asname or alias.name] = (module, alias.name)
        return bound

    def find(self, name: str) -> Symbol:
        for symbol in self.symbols:
            if symbol.name == name:
                return symbol
        raise ValueError(f"{self.path.as_posix()}::{name} not found")

    def enclosing(self, line: int) -> Symbol | None:
        holding = [s for s in self.symbols if s.first_line <= line <= s.last_line]
        return min(holding, key=lambda s: s.last_line - s.first_line, default=None)

    def outline(self) -> list[str]:
        return [
            f"{'  ' if '.' in s.name else ''}- {s.first_line}-{s.last_line} "
            + signature(s.node).removesuffix(":")
            for s in self.symbols
        ]

    def body(self, symbol: Symbol, shown_apart: list[Symbol]) -> str:
        rows: list[str] = []
        for number in range(symbol.first_line, symbol.last_line + 1):
            nested = _holding(shown_apart, number)
            if nested is None:
                rows.append(f"{number:>5}  {self.lines[number - 1]}")
            elif number == nested.first_line:
                span = f"{nested.first_line}-{nested.last_line}"
                rows.append(f"       … lines {span}: see {nested.address}")
        return "\n".join(rows)

    def used_names(
        self, symbol: Symbol, shown_apart: list[Symbol]
    ) -> list[tuple[str, str | None]]:
        used: list[tuple[str, str | None]] = []
        for node in ast.walk(symbol.node):
            if not isinstance(node, ast.expr) or _holding(shown_apart, node.lineno):
                continue
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                used.append((node.value.id, node.attr))
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                used.append((node.id, None))
        return list(dict.fromkeys(used))
