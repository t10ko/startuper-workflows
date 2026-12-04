"""Run the repository's shared PreToolUse guards on other hosts' tool calls.

Antigravity receives `{"decision": "allow"}` or `{"decision": "deny", "reason": ...}`
directly. OMP receives `{"decision": "deny", "reason": ...}` or `{}`, which
`.omp/hooks/pre/repo-guards.ts` turns into OMP's `{block, reason}`.
Codex reads the native PreToolUse decision envelope.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from agentic_workflows.host_hook_bridge.runner import block_reasons
from agentic_workflows.host_hook_bridge.translate import (
    AntigravityToolEvent,
    CodexToolEvent,
    OmpToolEvent,
    antigravity_calls,
    codex_calls,
    omp_calls,
)

type Host = Literal["omp", "antigravity", "codex"]


def tool_call_verdict(host: Host, raw_event: str, root: Path) -> str:
    """The stdout verdict for one host tool call, judged by the guards of the checkout at `root`."""
    match host:
        case "omp":
            calls = omp_calls(OmpToolEvent.from_json(raw_event))
        case "antigravity":
            calls = antigravity_calls(AntigravityToolEvent.from_json(raw_event))
        case "codex":
            calls = codex_calls(CodexToolEvent.from_json(raw_event))
    reasons = block_reasons(calls, root)
    if host == "codex" and reasons:
        return json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": "\n\n".join(reasons),
                }
            }
        )
    if reasons:
        return json.dumps({"decision": "deny", "reason": "\n\n".join(reasons)})
    return json.dumps({"decision": "allow"} if host == "antigravity" else {})


__all__ = ["Host", "tool_call_verdict"]
