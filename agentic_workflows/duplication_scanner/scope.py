from __future__ import annotations

from pathlib import Path

_PYTHON_SUFFIXES = frozenset({".py"})
_JS_TS_SUFFIXES = frozenset({".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"})
_GO_SUFFIXES = frozenset({".go"})
_RUST_SUFFIXES = frozenset({".rs"})
_JVM_SUFFIXES = frozenset({".java", ".kt", ".kts", ".scala"})
_C_FAMILY_SUFFIXES = frozenset({".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".cs", ".swift"})
_RUBY_SUFFIXES = frozenset({".rb"})
_SHELL_SUFFIXES = frozenset({".sh", ".bash", ".zsh"})
_SUPPORTED_SUFFIX_FAMILIES = (
    _PYTHON_SUFFIXES,
    _JS_TS_SUFFIXES,
    _GO_SUFFIXES,
    _RUST_SUFFIXES,
    _JVM_SUFFIXES,
    _C_FAMILY_SUFFIXES,
    _RUBY_SUFFIXES,
    _SHELL_SUFFIXES,
)
DEFAULT_MAX_SIBLINGS_PER_DIRECTORY = 5


def _suffix_family(suffix: str) -> frozenset[str] | None:
    for family in _SUPPORTED_SUFFIX_FAMILIES:
        if suffix in family:
            return family
    return None


def is_supported_scannable_path(path: Path) -> bool:
    """Is *path* something this scanner can scan: a directory, or a file
    whose suffix belongs to one of the supported language families?"""
    if path.is_dir():
        return True
    return path.is_file() and _suffix_family(path.suffix) is not None


def _same_directory_siblings(
    touched_path: Path,
    already_included: set[Path],
    *,
    max_siblings: int,
) -> list[Path]:
    family = _suffix_family(touched_path.suffix)
    if family is None or not touched_path.parent.is_dir():
        return []
    candidates = [
        sibling
        for sibling in touched_path.parent.iterdir()
        if sibling.is_file()
        and sibling.suffix in family
        and sibling not in already_included
    ]
    candidates.sort(key=lambda path: path.stat().st_mtime, reverse=True)
    return candidates[:max_siblings]


def bounded_scan_paths(
    project_root: Path,
    touched_paths: list[Path],
    *,
    max_siblings_per_directory: int = DEFAULT_MAX_SIBLINGS_PER_DIRECTORY,
) -> list[Path]:
    """Touched paths plus up to `max_siblings_per_directory` most-recently-modified
    same-directory, same-language-family siblings not themselves touched by the diff."""
    resolved_root = project_root.resolve()
    resolved_touched = {
        (path if path.is_absolute() else resolved_root / path).resolve()
        for path in touched_paths
    }
    scan_paths = set(resolved_touched)
    for touched_path in resolved_touched:
        siblings = _same_directory_siblings(
            touched_path,
            resolved_touched,
            max_siblings=max_siblings_per_directory,
        )
        scan_paths.update(siblings)
    return sorted(scan_paths, key=lambda path: path.as_posix())
