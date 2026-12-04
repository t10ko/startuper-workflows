"""PreToolUse(Agent) caps: usage guard, builders-run-in-background, and
code-review-fix-loop's one-round cap.

Session state lives in the CONSUMER project's logs/ directory (anchored at
$CLAUDE_PROJECT_DIR), never next to this file — this script is typically a
symlink into a separate checkout of startuper-workflows shared by every
consumer project.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def _bootstrap_runtime() -> None:
    here = Path(__file__).resolve().parent
    for candidate in (here, *here.parents):
        if (candidate / "agentic_workflows" / "__init__.py").is_file():
            sys.path.insert(0, str(candidate))
            return
    sys.stderr.write(
        "agentic_workflows runtime not found relative to "
        f"{Path(__file__).resolve()}; the iteration cap is not enforced this "
        "dispatch.\n"
    )
    raise SystemExit(1)


_bootstrap_runtime()

from agentic_workflows.review_loop_iterations import (
    decide_dispatch,
    ledger_path_in,
    load_ledger,
    store_ledger,
)
from agentic_workflows.time import utc_now
from agentic_workflows.usage_guard import dispatch_denial, state_path_in

BACKGROUND_DISPATCH_AGENT_TYPES = frozenset({"sdd-implementer"})

BLOCKING_DISPATCH_DENIAL = (
    "Blocking sdd-implementer dispatch refused: a builder runs minutes to "
    "hours and a blocking call holds the lead's turn open the whole time, "
    "silencing every progress report (only a turn's final message reaches "
    "the owner). Re-dispatch with run_in_background: true and close the "
    "turn — .agents/skills/implement/SKILL.md, 'Builders run in the "
    "background'."
)


def project_dir() -> Path:
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd())


def extract_session_id(payload: dict[str, object]) -> str | None:
    for key in ("session_id", "sessionID", "conversation_id", "conversationID"):
        val = payload.get(key)
        if isinstance(val, str) and val:
            return val
    return None


def extract_agent_types(payload: dict[str, object]) -> list[str]:
    types: list[str] = []
    tool_input = (
        payload.get("tool_input") or payload.get("arguments") or payload.get("input")
    )
    if isinstance(tool_input, dict):
        for key in ("subagent_type", "subagent_name", "TypeName", "subagent", "Role"):
            val = tool_input.get(key)
            if isinstance(val, str) and val:
                types.append(val)
                break

        subagents = tool_input.get("Subagents") or tool_input.get("subagents")
        if isinstance(subagents, list):
            for sub in subagents:
                if isinstance(sub, dict):
                    for key in (
                        "TypeName",
                        "subagent_type",
                        "subagent_name",
                        "subagent",
                        "Role",
                    ):
                        val = sub.get(key)
                        if isinstance(val, str) and val:
                            types.append(val)
                            break
    return types


def is_explicitly_blocking(payload: dict[str, object]) -> bool:
    """Only an explicit `run_in_background: false` is a blocking dispatch."""
    tool_input = (
        payload.get("tool_input") or payload.get("arguments") or payload.get("input")
    )
    if isinstance(tool_input, dict):
        return tool_input.get("run_in_background") is False
    return False


def main() -> None:
    raw = sys.stdin.read()
    payload = json.loads(raw) if raw else {}
    if not isinstance(payload, dict):
        return

    root = project_dir()
    if payload.get("host") != "codex":
        usage_denial = dispatch_denial(state_path_in(root), now=utc_now())
        if usage_denial:
            sys.stderr.write(f"{usage_denial}\n")
            raise SystemExit(2)

    session_id = extract_session_id(payload)
    agent_types = extract_agent_types(payload)

    if any(
        agent_type in BACKGROUND_DISPATCH_AGENT_TYPES for agent_type in agent_types
    ) and is_explicitly_blocking(payload):
        sys.stderr.write(BLOCKING_DISPATCH_DENIAL + "\n")
        raise SystemExit(2)

    if not session_id or not agent_types:
        return

    state_path = ledger_path_in(root)

    denial_reason: str | None = None
    for agent_type in agent_types:
        decision = decide_dispatch(
            load_ledger(state_path, session_id), agent_type, now=utc_now()
        )
        store_ledger(state_path, session_id, decision.ledger)
        if not decision.allowed:
            denial_reason = decision.reason
            break

    if denial_reason:
        sys.stderr.write(f"{denial_reason}\n")
        raise SystemExit(2)


if __name__ == "__main__":
    main()
