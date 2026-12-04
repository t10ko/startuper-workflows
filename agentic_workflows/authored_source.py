"""Which directories under a source tree a repository does not author.

Workflow sweeps skip directories whose contents arrived from package managers,
virtual environments, caches, or build outputs rather than repository authors.
That notion is one value, so it has one owner per
`.agents/rules/single-source-of-truth.md`: this module.
"""

from __future__ import annotations

import pathlib

#: Directory names holding third-party, generated, or cache artifacts rather
#: than repository-authored source files.
UNAUTHORED_DIR_PARTS: frozenset[str] = frozenset(
    {
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        "dist",
        "build",
        ".next",
        "target",
        ".agents.worktrees",
        ".git",
    }
)


def is_unauthored(path: pathlib.Path) -> bool:
    """Whether any segment of ``path`` names a directory the repository does
    not author.

    ``path`` must be relative to the tree being swept; absolute paths and
    parent-directory (`..`) segments are refused so a checkout located under a
    directory named e.g. ``build/`` never empties a sweep.
    """
    if path.is_absolute():
        raise ValueError(
            "is_unauthored() needs a path relative to the tree being swept, "
            f"and was given the absolute {path.as_posix()}. Relativise it "
            "against the root being walked (`path.relative_to(root)`)."
        )
    if ".." in path.parts:
        raise ValueError(
            "is_unauthored() needs a path relative to the tree being swept, "
            f"and {path.as_posix()} holds a parent-directory segment ('..') "
            "that climbs out of it."
        )
    return not UNAUTHORED_DIR_PARTS.isdisjoint(path.parts)


def authored_python_files(root: pathlib.Path) -> list[pathlib.Path]:
    """Every ``.py`` file under *root* that the repository authors, sorted."""
    found: list[pathlib.Path] = []
    for directory, subdirectories, names in root.walk():
        subdirectories[:] = [
            name for name in subdirectories if name not in UNAUTHORED_DIR_PARTS
        ]
        found.extend(
            path
            for name in names
            if name.endswith(".py") and (path := directory / name).is_file()
        )
    return sorted(found)
