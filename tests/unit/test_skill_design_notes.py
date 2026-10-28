"""Pin the SKILL.md -> design-notes.md pointer contract.

A SKILL.md that moves dated history into a design-notes.md file leaves a
`design-notes.md §<heading>` pointer at the origin site. Each pointer must
resolve to a real `## <heading>` in that skill's design-notes.md, so a
heading rename cannot silently strand the pointer.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

_POINTER_NAME = re.compile(r"design-notes\.md §([^\n.;]+)")


def _collapsed_whitespace(text: str) -> str:
    return " ".join(text.split())


def test_skill_design_note_pointers_resolve_to_headings() -> None:
    notes_paths = sorted((ROOT / ".agents/skills").glob("*/design-notes.md"))
    assert notes_paths, "every skill design-notes.md file disappeared"

    for notes_path in notes_paths:
        skill_text = _collapsed_whitespace(
            (notes_path.parent / "SKILL.md").read_text(encoding="utf-8")
        )
        headings = {
            line.removeprefix("## ").strip()
            for line in notes_path.read_text(encoding="utf-8").splitlines()
            if line.startswith("## ")
        }
        pointer_names = {
            name.rstrip(").,;: ") for name in _POINTER_NAME.findall(skill_text)
        }
        for name in sorted(pointer_names):
            assert name in headings, (
                f"{notes_path.parent.name}/SKILL.md points at design-notes "
                f"section {name!r}, which has no matching heading"
            )
