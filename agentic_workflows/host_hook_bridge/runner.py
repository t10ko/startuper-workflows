"""Run the repository's Claude Code PreToolUse guards on Claude-shaped payloads.

The guards and the tools each one watches are read from `.claude/settings.json`,
the one place that wires them, so a guard added there reaches every host. Both
`.agents/hooks/*.py` (the canonical symlink-safe layout) and `.claude/hooks/*.py`
commands are supported, always resolved relative to `root` so a worktree or
consumer runs its own copy.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from agentic_workflows.host_hook_bridge.translate import GuardCall

GUARD_TIMEOUT_SECONDS = 30
"""Long enough for the slowest guard's transcript scan; a hung guard must not hold the agent forever."""

_BLOCK_EXIT_CODE = 2
"""Claude Code's PreToolUse contract: this exit code blocks the call, and stderr is the reason."""

_HOOK_SCRIPT = re.compile(r"(\.(?:agents|claude)/hooks/[\w-]+\.py)")


@dataclass(frozen=True)
class Guard:
    tool_matcher: re.Pattern[str]
    script: Path


def _resolve_settings_path(root: Path) -> Path:
    """Use the target checkout's `.claude/settings.json` when present, falling
    back to the shared kit's canonical `.claude/settings.json` so single-host
    Codex/OMP installs (`install.sh --hosts codex` or `--hosts omp`) still run
    the exact same PreToolUse guards."""
    local = root / ".claude" / "settings.json"
    if local.is_file():
        return local
    kit_root = Path(__file__).resolve().parents[2]
    shared = kit_root / ".claude" / "settings.json"
    if shared.is_file():
        return shared
    return local


def load_guards(root: Path) -> list[Guard]:
    settings_path = _resolve_settings_path(root)
    raw = json.loads(settings_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(".claude/settings.json must be a JSON object")
    hooks = raw.get("hooks")
    if not isinstance(hooks, dict):
        raise ValueError(".claude/settings.json missing 'hooks' object")
    pre_tool_use = hooks.get("PreToolUse", [])
    if not isinstance(pre_tool_use, list):
        raise ValueError("hooks.PreToolUse must be a list")

    kit_root = Path(__file__).resolve().parents[2]
    guards: list[Guard] = []
    for entry in pre_tool_use:
        if not isinstance(entry, dict):
            continue
        matcher = entry.get("matcher", "")
        if not isinstance(matcher, str):
            raise ValueError(f"PreToolUse matcher must be a string, got {matcher!r}")
        entry_hooks = entry.get("hooks", [])
        if not isinstance(entry_hooks, list):
            raise ValueError("PreToolUse entry 'hooks' must be a list")
        for hook in entry_hooks:
            if not isinstance(hook, dict) or not isinstance(hook.get("command"), str):
                raise ValueError(f"PreToolUse hook missing command string: {hook!r}")
            script = _HOOK_SCRIPT.search(hook["command"])
            if script is None:
                raise ValueError(
                    "PreToolUse hook is not a `.agents/hooks/*.py` or "
                    f"`.claude/hooks/*.py` script: {hook['command']}"
                )
            script_path = root / script[1]
            if not script_path.is_file() and (kit_root / script[1]).is_file():
                script_path = kit_root / script[1]
            guards.append(Guard(re.compile(matcher), script_path))
    return guards


def _run(guard: Guard, call: GuardCall, root: Path) -> str | None:
    env = {**os.environ, "CLAUDE_PROJECT_DIR": root.as_posix()}
    try:
        result = subprocess.run(
            [sys.executable, guard.script.as_posix()],
            input=json.dumps(call.payload),
            capture_output=True,
            text=True,
            cwd=root,
            env=env,
            timeout=GUARD_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        sys.stderr.write(
            f"Host hook guard {guard.script.name} timed out; the call goes through, as on Claude Code.\n"
        )
        return None
    if result.returncode == _BLOCK_EXIT_CODE:
        return result.stderr.strip()
    if result.returncode != 0:
        sys.stderr.write(
            f"Host hook guard {guard.script.name} failed ({result.returncode}): {result.stderr.strip()}\n"
        )
    return None


def block_reasons(calls: list[GuardCall], root: Path) -> list[str]:
    """The reason of every guard that blocks any of these calls; empty lets the tool call through."""
    guards = load_guards(root)
    work = [
        (guard, call)
        for call in calls
        for guard in guards
        if guard.tool_matcher.fullmatch(call.tool_name)
    ]
    if not work:
        return []
    with ThreadPoolExecutor(max_workers=len(work)) as pool:
        reasons = list(pool.map(lambda pair: _run(pair[0], pair[1], root), work))
    return [reason for reason in reasons if reason]
