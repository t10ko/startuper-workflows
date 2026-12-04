#!/usr/bin/env python3
"""Generate the OMP roster: `.omp/agents/` links and `.omp/settings.json`.

OMP reads task agents only from `.omp/agents/`, matches a Claude alias such as
`sonnet` fuzzily against every logged-in provider, and refuses a per-dispatch
`model`. Each OMP agent is a symlink to its canonical definition, and
`.omp/settings.json` maps every agent to the OMP model slot its Claude pin
selects through `task.agentModelOverrides`. Rule 6 of
`.agents/rules/model-assignment.md` owns the mapping; this script translates it.
Regenerate with `python3 .agents/scripts/generate_omp_roster.py`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


def _bootstrap() -> None:
    here = Path(__file__).resolve()
    scripts_dir = str(here.parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    for parent in (here.parent, *here.parents):
        if (parent / "agentic_workflows" / "__init__.py").is_file():
            if str(parent) not in sys.path:
                sys.path.insert(0, str(parent))
            return


_bootstrap()

from agent_sources import (  # noqa: E402
    GenerationError,
    canonical_sources,
    default_repo_root,
)

OMP_SLOTS_BY_SOURCE_MODEL = {"sonnet": "@task", "opus": "@slow", "inherit": "@default"}

_FRONTMATTER_PARTS = 3


def _frontmatter_value(frontmatter: str, key: str) -> str | None:
    for line in frontmatter.splitlines():
        if line.startswith(f"{key}:"):
            return line.partition(":")[2].strip()
    return None


def _frontmatter(source: Path) -> str:
    parts = source.read_text(encoding="utf-8").split("---", 2)
    if len(parts) != _FRONTMATTER_PARTS or parts[0] != "":
        raise GenerationError(f"{source.name}: no frontmatter block")
    return parts[1]


def slot_for_source(source: Path) -> str:
    """The OMP slot one canonical definition's `model:` pin selects."""
    model = _frontmatter_value(_frontmatter(source), "model")
    if model not in OMP_SLOTS_BY_SOURCE_MODEL:
        raise GenerationError(
            f"{source.name}: model pin {model!r} has no OMP slot "
            f"(allowed: {sorted(OMP_SLOTS_BY_SOURCE_MODEL)})"
        )
    return OMP_SLOTS_BY_SOURCE_MODEL[model]


def render_model_map(repo_root: Path | None = None) -> dict[str, str]:
    """Agent name (as OMP dispatches it) -> OMP slot, for every definition."""
    root = repo_root if repo_root is not None else default_repo_root()
    model_map: dict[str, str] = {}
    for source in canonical_sources(root):
        name = _frontmatter_value(_frontmatter(source), "name") or source.stem
        if name in model_map:
            raise GenerationError(f"canonical sources collide on agent name {name!r}")
        model_map[name] = slot_for_source(source)
    return dict(sorted(model_map.items()))


def render_settings(repo_root: Path | None = None) -> str:
    """The full text of the generated `.omp/settings.json`."""
    settings = {"task": {"agentModelOverrides": render_model_map(repo_root)}}
    return json.dumps(settings, indent=2) + "\n"


def _link_target(source: Path, roster_dir: Path) -> Path:
    return Path(os.path.relpath(source, roster_dir))


def _stale_entries(repo_root: Path) -> list[str]:
    """Every link that is missing, orphaned, a copy, or misdirected, plus the
    settings file when its text drifted."""
    roster_dir = repo_root / ".omp" / "agents"
    settings_path = repo_root / ".omp" / "settings.json"
    expected = {source.name: source for source in canonical_sources(repo_root)}
    present = (
        {path.name: path for path in roster_dir.glob("*.md")}
        if roster_dir.is_dir()
        else {}
    )
    stale = sorted(name for name in present.keys() - expected.keys())
    for name, source in expected.items():
        link = present.get(name)
        if link is None or not link.is_symlink() or link.resolve() != source.resolve():
            stale.append(name)
    if (
        not settings_path.is_file()
        or settings_path.read_text(encoding="utf-8") != render_settings(repo_root)
    ):
        stale.append(settings_path.name)
    return stale


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate the OMP roster links and model map."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="write nothing; exit 1 naming any missing, orphan, copied, or drifted entry",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="target repository root (defaults to active checkout)",
    )
    args = parser.parse_args(argv)
    root = args.root if args.root is not None else default_repo_root()
    stale = _stale_entries(root)

    if args.check:
        if stale:
            sys.stderr.write(
                f"OMP roster is stale: {stale}. "
                "Regenerate with: python3 .agents/scripts/generate_omp_roster.py\n"
            )
            return 1
        sys.stdout.write("OMP roster fresh\n")
        return 0

    roster_dir = root / ".omp" / "agents"
    settings_path = root / ".omp" / "settings.json"
    roster_dir.mkdir(parents=True, exist_ok=True)
    for path in roster_dir.glob("*.md"):
        path.unlink()
    sources = canonical_sources(root)
    for source in sources:
        (roster_dir / source.name).symlink_to(_link_target(source, roster_dir))
    settings_path.write_text(render_settings(root), encoding="utf-8")
    sys.stdout.write(
        f"linked {len(sources)} agents into .omp/agents and wrote {settings_path.name}\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
