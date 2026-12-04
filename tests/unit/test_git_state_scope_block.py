"""Pin that the generated git-state-scope blocks in both rule files match code."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = ROOT / ".agents/scripts/render_git_state_scope_block.py"


def _load_renderer():
    spec = importlib.util.spec_from_file_location("render_git_state_scope_block", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_git_state_scope_blocks_match_code_declaration() -> None:
    """Fails when agent-worktrees.md or block-git-mutations.md drifts from git_state_scope.py."""
    renderer = _load_renderer()
    expected_block = renderer.render_block()

    for rule_path in renderer.RULE_FILES:
        text = rule_path.read_text(encoding="utf-8")
        start = text.find(renderer.BEGIN_MARKER)
        end = text.find(renderer.END_MARKER, start)
        assert start != -1 and end != -1, f"{rule_path} is missing generated block markers"
        actual_block = text[start : end + len(renderer.END_MARKER)]
        assert actual_block == expected_block, (
            f"{rule_path.name} drifted from agentic_workflows/git_state_scope.py; "
            "run `python3 .agents/scripts/render_git_state_scope_block.py --apply`"
        )
