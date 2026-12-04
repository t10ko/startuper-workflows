"""Pin that .agents/rules/README.md's single-source pointers resolve and never restate sets."""

from __future__ import annotations

import importlib
from collections.abc import Iterable
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[2]
RULES_DIR = ROOT / ".agents/rules"


class _SetPointer(NamedTuple):
    """One membership set README.md points at rather than restating."""

    module: str
    constant: str
    label: str


PROJECTION_SET_POINTERS = (
    _SetPointer(
        module="tests.unit.test_claude_projection",
        constant="CLAUDE_RULES_EXCLUDED",
        label="projection exclusion set",
    ),
    _SetPointer(
        module="tests.unit.test_claude_rules_payload_budget",
        constant="EXPECTED_DEFERRED_RULE_GLOBS",
        label="deferred-rule set",
    ),
)


def _readme_paragraphs() -> list[str]:
    raw = (RULES_DIR / "README.md").read_text(encoding="utf-8")
    return [" ".join(block.split()) for block in raw.split("\n\n") if block.strip()]


def _owned_member_filenames(owned: Iterable[str]) -> set[str]:
    return {member if member.endswith(".md") else f"{member}.md" for member in owned}


def test_readme_projection_set_pointers_resolve() -> None:
    """Fails when README's pointers to CLAUDE_RULES_EXCLUDED or EXPECTED_DEFERRED_RULE_GLOBS rot, duplicate, or restate member names."""
    paragraphs = _readme_paragraphs()
    readme_text = " ".join(paragraphs)

    for pointer in PROJECTION_SET_POINTERS:
        owner_path = f"{pointer.module.replace('.', '/')}.py"

        for name in (owner_path, pointer.constant):
            assert readme_text.count(name) == 1, (
                f"README.md names {name} {readme_text.count(name)} times; "
                f"the pointer to the {pointer.label} must appear exactly once."
            )

        naming_block = next(block for block in paragraphs if owner_path in block)
        assert pointer.constant in naming_block, (
            f"README.md names {owner_path} and {pointer.constant} in different "
            f"paragraphs for the {pointer.label}."
        )

        assert (ROOT / owner_path).is_file(), (
            f"README.md points the {pointer.label} at {owner_path}, which does not exist"
        )

        owner = importlib.import_module(pointer.module)
        assert hasattr(owner, pointer.constant), (
            f"{owner_path} no longer defines {pointer.constant}"
        )

        restated = sorted(
            name
            for name in _owned_member_filenames(getattr(owner, pointer.constant))
            if name in naming_block
        )
        assert not restated, (
            f"README.md's pointer paragraph for the {pointer.label} restates "
            f"{', '.join(restated)}, which {pointer.constant} already owns."
        )
