"""Fail-closed validation for the deterministic review scanners' path operands.

Both `.agents/scripts/extract_*` CLIs take `--paths` operands composed by the
calling agent. An operand that names nothing (a typo, a stale path, or a file
of paths pasted where real paths were expected) must fail loudly rather than
exiting 0 with a misleading zero-findings report.
"""

from __future__ import annotations

from pathlib import Path


class ScanPathError(ValueError):
    """One or more `--paths` operands name nothing that exists."""


def resolve_operand_paths(project_root: Path, paths: list[Path]) -> list[Path]:
    """Return *paths* anchored at *project_root*, failing on any that is missing.

    Absolute operands are kept as given; relative ones anchor at
    *project_root*. Every operand must exist -- file or directory; anything
    else raises :class:`ScanPathError` naming each offender's original
    spelling and the path it resolved to.
    """
    resolved: list[Path] = []
    missing: list[str] = []
    for raw in paths:
        path = raw if raw.is_absolute() else project_root / raw
        if not path.exists():
            missing.append(f"{raw} (resolved {path})")
            continue
        resolved.append(path)
    if missing:
        raise ScanPathError(
            "--paths operands name nothing that exists: " + "; ".join(missing)
        )
    return resolved
