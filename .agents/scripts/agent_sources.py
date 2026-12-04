"""The canonical agent definitions every roster generator projects.

`.agents/scripts/generate_omp_roster.py` and `.agents/scripts/generate_codex_setup.py`
both translate the same set of definitions for hosts that cannot read them
directly, so the set and shared error live here, in one leaf module.
"""

from __future__ import annotations

import sys
from pathlib import Path


def _bootstrap() -> None:
    here = Path(__file__).resolve()
    for parent in (here.parent, *here.parents):
        if (parent / "agentic_workflows" / "__init__.py").is_file():
            if str(parent) not in sys.path:
                sys.path.insert(0, str(parent))
            return


_bootstrap()

REPO_ROOT = Path(__file__).resolve().parents[2]

CANONICAL_AGENT_SOURCE_DIRS = (
    ".agents/specialists",
    ".agents/skills/spec/agents",
    ".agents/skills/technical-spike/agents",
)
CANONICAL_WORKFLOW_AGENTS = (".agents/workflows/architect.md",)


class GenerationError(RuntimeError):
    """A source cannot be projected; the message names the file and field."""


def default_repo_root() -> Path:
    """Resolve the active repository root (consumer checkout when invoked there, else kit root)."""
    cwd = Path.cwd()
    for candidate in (cwd, *cwd.parents):
        if (candidate / ".agents" / "specialists").is_dir():
            return candidate
    return REPO_ROOT


def canonical_sources(repo_root: Path | None = None) -> list[Path]:
    """Every canonical agent source under *repo_root*, sorted for deterministic output."""
    root = repo_root if repo_root is not None else default_repo_root()
    sources = [root / path for path in CANONICAL_WORKFLOW_AGENTS]
    for source_dir in CANONICAL_AGENT_SOURCE_DIRS:
        sources.extend((root / source_dir).glob("*.md"))
    return sorted(sources)
