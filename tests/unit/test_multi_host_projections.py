"""Pin multi-host projections (Claude, Codex, OMP, Antigravity) and install/uninstall round-trips."""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
from pathlib import Path

from tests.unit.test_claude_rules_payload_budget import EXPECTED_DEFERRED_RULE_GLOBS

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = ROOT / ".agents/scripts"
RULES_DIR = ROOT / ".agents/rules"
ANTIGRAVITY_RULE_BYTE_CAP = 24_000


def _load_script(name: str):
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    path = SCRIPTS_DIR / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_codex_setup_is_fresh_with_no_orphans() -> None:
    """Fails when .codex/config.toml or .codex/agents/*.toml drifts from canonical specialists or config."""
    mod = _load_script("generate_codex_setup")
    expected = mod.render_setup(ROOT)
    roster_dir = ROOT / ".codex/agents"
    orphans = {p.relative_to(ROOT) for p in roster_dir.glob("*.toml")} - expected.keys()
    assert orphans == set(), f"orphan Codex agent profiles: {sorted(orphans)}"
    for rel, contents in expected.items():
        path = ROOT / rel
        assert path.is_file(), f"missing generated Codex file: {rel}"
        assert path.read_text(encoding="utf-8") == contents, (
            f"{rel} is stale; run `python3 .agents/scripts/generate_codex_setup.py`"
        )


def test_omp_roster_is_fresh() -> None:
    """Fails when .omp/agents/ symlinks or .omp/settings.json drift from canonical definitions."""
    mod = _load_script("generate_omp_roster")
    stale = mod._stale_entries(ROOT)
    assert stale == [], (
        f"OMP roster stale: {stale}; run `python3 .agents/scripts/generate_omp_roster.py`"
    )


def test_claude_and_omp_subagent_limits_match_config() -> None:
    """Fails when .claude/settings.json or .omp/config.yml disagrees with .agents/config.toml."""
    mod = _load_script("sync_claude_subagent_limit")
    assert mod.sync_subagent_limit(ROOT, check=True) is False


def test_antigravity_glob_triggers_match_claude_paths_and_fit_byte_cap() -> None:
    """Fails when a deferred rule's Antigravity globs diverge from Claude paths or an auto-loaded rule exceeds 24 KB."""
    for name, expected_paths in EXPECTED_DEFERRED_RULE_GLOBS.items():
        rule_path = RULES_DIR / name
        text = rule_path.read_text(encoding="utf-8")
        assert re.search(r"^trigger:\s*glob\s*$", text, re.M), (
            f"{name} must declare `trigger: glob`"
        )
        glob_match = re.search(r'^globs:\s*"([^"]+)"\s*$', text, re.M)
        assert glob_match is not None, f"{name} must declare double-quoted `globs:`"
        globs = [item.strip() for item in glob_match.group(1).split(",") if item.strip()]
        assert globs == expected_paths, (
            f"{name} Antigravity globs {globs} != Claude paths {expected_paths}"
        )
        size = rule_path.stat().st_size
        assert size <= ANTIGRAVITY_RULE_BYTE_CAP, (
            f"{name} is {size} bytes, exceeding Antigravity's {ANTIGRAVITY_RULE_BYTE_CAP}-byte limit"
        )


def test_install_and_uninstall_round_trip_on_non_python_consumer(tmp_path: Path) -> None:
    """Fails when install.sh or uninstall.sh breaks on a generic non-Python consumer repo."""
    consumer = tmp_path / "rust-service"
    consumer.mkdir()
    (consumer / "Cargo.toml").write_text('[package]\nname = "demo"\n', encoding="utf-8")

    install = subprocess.run(
        [str(ROOT / "install.sh"), str(consumer)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert install.returncode == 0, install.stderr + install.stdout
    assert (consumer / ".agents").is_symlink()
    assert (consumer / ".agents.local.toml").is_file()
    assert (consumer / ".claude/settings.json").is_file()
    assert (consumer / ".claude/output-styles/low-cognitive-load.md").is_file()
    assert (consumer / ".claude/agents/final-check.md").is_symlink()
    assert (consumer / ".claude/commands/orchestrate.md").is_file()
    assert (consumer / ".codex/config.toml").is_file()
    assert (consumer / ".codex/hooks.json").is_file()
    assert (consumer / ".codex/agents/code-reviewer.toml").is_file()
    assert (consumer / ".omp/config.yml").is_file()
    assert (consumer / ".omp/settings.json").is_file()
    assert (consumer / ".omp/agents/code-reviewer.md").is_symlink()
    assert (consumer / ".omp/hooks/pre/repo-guards.ts").is_file()

    uninstall = subprocess.run(
        [str(ROOT / "uninstall.sh"), str(consumer)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert uninstall.returncode == 0, uninstall.stderr + uninstall.stdout
    assert not (consumer / ".agents").exists()
    assert not (consumer / ".claude/commands").exists()
    assert not (consumer / ".claude/skills").exists()
    assert not (consumer / ".codex/config.toml").exists()
    assert not (consumer / ".codex/hooks.json").exists()
    assert not (consumer / ".omp/settings.json").exists()
    assert not (consumer / ".omp/hooks/pre/repo-guards.ts").exists()
    # Consumer-owned files survive uninstall
    assert (consumer / ".agents.local.toml").is_file()
    assert (consumer / "Cargo.toml").is_file()


def test_single_host_codex_install_loads_shared_guards(tmp_path: Path) -> None:
    """Fails when `--hosts codex` without `.claude/` breaks host_hook_bridge guard loading."""
    from agentic_workflows.host_hook_bridge.runner import load_guards

    consumer = tmp_path / "go-service"
    consumer.mkdir()
    install = subprocess.run(
        [str(ROOT / "install.sh"), "--hosts", "codex", str(consumer)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert install.returncode == 0, install.stderr + install.stdout
    assert not (consumer / ".claude").exists()
    assert (consumer / ".codex/config.toml").is_file()
    guards = load_guards(consumer)
    assert guards, "Codex-only consumer must still load PreToolUse guards"
    assert all(guard.script.is_file() for guard in guards)
