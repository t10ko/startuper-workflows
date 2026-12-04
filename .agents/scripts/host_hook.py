"""Entry point for running this checkout's shared guards from other hosts.

Usage, event JSON on stdin, verdict JSON on stdout:

    python3 .agents/scripts/host_hook.py omp
    python3 .agents/scripts/host_hook.py antigravity
    python3 .agents/scripts/host_hook.py codex
"""

from __future__ import annotations


def _bootstrap() -> None:
    import sys as _sys
    from pathlib import Path as _Path

    here = _Path(__file__).resolve().parent
    for candidate in (here, *here.parents):
        if (candidate / "agentic_workflows" / "__init__.py").is_file():
            _sys.path.insert(0, str(candidate))
            break
    if str(here) not in _sys.path:
        _sys.path.insert(0, str(here))


_bootstrap()

import json
import os
import sys
from pathlib import Path

from agentic_workflows.git_checkout_resolution import main_checkout_root
from agentic_workflows.host_hook_bridge import tool_call_verdict


def _consumer_root(host: str, raw_event: str) -> Path:
    """Resolve the workspace checkout whose `.claude/settings.json` owns the guards."""
    env_dir = os.environ.get("CLAUDE_PROJECT_DIR")
    if env_dir:
        return Path(env_dir)
    if host == "antigravity":
        try:
            payload = json.loads(raw_event)
        except json.JSONDecodeError:
            payload = None
        if isinstance(payload, dict):
            ws = payload.get("workspacePaths")
            if isinstance(ws, list) and ws and isinstance(ws[0], str):
                candidate = Path(ws[0])
                if (candidate / ".claude" / "settings.json").is_file():
                    return candidate
    cwd = Path.cwd()
    if (cwd / ".claude" / "settings.json").is_file():
        return cwd
    # Antigravity starts hooks inside `<workspace>/.agents/`.
    if cwd.name == ".agents" and (cwd.parent / ".claude" / "settings.json").is_file():
        return cwd.parent
    checkout = main_checkout_root(cwd)
    if checkout is not None and (checkout / ".claude" / "settings.json").is_file():
        return checkout
    return Path(__file__).resolve().parents[2]


def main() -> None:
    match sys.argv[1:]:
        case ["codex"]:
            raw = sys.stdin.read()
            try:
                sys.stdout.write(
                    tool_call_verdict("codex", raw, _consumer_root("codex", raw))
                )
            except Exception as error:
                sys.stderr.write(
                    f"Codex repository guard could not check the call: {type(error).__name__}\n"
                )
                raise SystemExit(2) from error
        case ["omp"]:
            raw = sys.stdin.read()
            sys.stdout.write(tool_call_verdict("omp", raw, _consumer_root("omp", raw)))
        case ["antigravity"]:
            raw = sys.stdin.read()
            try:
                verdict = tool_call_verdict(
                    "antigravity", raw, _consumer_root("antigravity", raw)
                )
            except Exception as error:  # noqa: BLE001
                sys.stderr.write(f"host_hook: bridge failed, call allowed: {error!r}\n")
                verdict = '{"decision": "allow"}'
            sys.stdout.write(verdict)
        case _:
            raise SystemExit(f"usage: {Path(__file__).name} codex|omp|antigravity")


if __name__ == "__main__":
    main()
