"""The existing importers of a set of Python files across authored repo sources."""

from __future__ import annotations

import ast
from pathlib import Path, PurePosixPath

from agentic_workflows.authored_source import authored_python_files, is_unauthored

_LONGEST_PATH_STRING = 200


def module_name(path: str) -> str | None:
    """The dotted module a repo-relative `.py` path imports as."""
    posix = PurePosixPath(path)
    if posix.suffix != ".py":
        return None
    parts = posix.with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def python_files(root: Path, paths: set[str]) -> set[str]:
    """The existing `.py` files the paths name, a folder through every file under it."""
    found: set[str] = set()
    for name in paths:
        target = root / name
        files = target.rglob("*.py") if target.is_dir() else [target]
        found.update(
            path.relative_to(root).as_posix()
            for path in files
            if path.is_file()
            and path.suffix == ".py"
            and not is_unauthored(path.relative_to(root))
        )
    return found


def _package(path: str) -> list[str]:
    posix = PurePosixPath(path)
    return list(posix.parent.parts)


def _imported(path: str, tree: ast.AST) -> tuple[set[str], set[str]]:
    modules: set[str] = set()
    strings: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            package = _package(path)
            base = (
                package[: max(len(package) - (node.level - 1), 0)] if node.level else []
            )
            parts = [*base, *([node.module] if node.module else [])]
            prefix = ".".join(parts)
            if prefix:
                modules.add(prefix)
            modules.update(
                f"{prefix}.{alias.name}" if prefix else alias.name
                for alias in node.names
                if alias.name != "*"
            )
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and "\n" not in node.value
            and len(node.value) < _LONGEST_PATH_STRING
        ):
            strings.add(node.value)
    return modules, strings


def _names_target(module: str, imported: set[str], strings: set[str]) -> bool:
    if module in imported:
        return True
    return any(
        text == module or text.startswith((f"{module}.", f"{module}:"))
        for text in strings
    )


def importers(root: Path, targets: set[str]) -> dict[str, set[str]]:
    """For each existing target Python file, every other authored Python file in
    `root` that imports it or names it as a dotted path."""
    wanted = {
        name: target for target in targets if (name := module_name(target)) is not None
    }
    if not wanted:
        return {}
    stems = {name.rpartition(".")[2] for name in wanted}
    found: dict[str, set[str]] = {target: set() for target in wanted.values()}
    for rel_path in authored_python_files(root):
        path = rel_path.as_posix()
        text = (root / rel_path).read_text(encoding="utf-8", errors="replace")
        if not any(stem in text for stem in stems):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError as error:
            raise ValueError(
                f"{path} does not parse (line {error.lineno}), so whether it "
                "imports a file a task owns cannot be read; fix it first"
            ) from error
        modules, strings = _imported(path, tree)
        for name, target in wanted.items():
            if path != target and _names_target(name, modules, strings):
                found[target].add(path)
    return found
