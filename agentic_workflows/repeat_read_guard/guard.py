"""Block a read of file lines the agent already holds in its context, unchanged.

What counts as "already held", judged from the agent's own transcript:
- An earlier read of the same file returned without error, its line span
  contains the requested span, and no compaction has happened since.
- The file's modification time is not later than that earlier result, so the
  text the agent holds is still what is on disk. Any change lets the read
  through.

Claude Code calls this guard directly; OMP and Antigravity reach it through
the host hook bridge, which translates their read call into this same payload
and names their transcript's format.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from agentic_workflows.repeat_read_guard import (
    antigravity_transcript,
    claude_transcript,
    omp_session,
)
from agentic_workflows.repeat_read_guard.claude_transcript import ReadToolInput
from agentic_workflows.repeat_read_guard.core import ReadHistory, block_message

TranscriptFormat = Literal["claude", "omp", "antigravity"]
_TRANSCRIPT_FORMATS = frozenset({"claude", "omp", "antigravity"})


@dataclass(frozen=True)
class ReadHookPayload:
    """A PreToolUse input for a read call, in Claude Code's shape."""

    transcript_path: Path
    tool_input: ReadToolInput
    tool_use_id: str | None = None
    agent_id: str | None = None
    transcript_format: TranscriptFormat = "claude"

    @classmethod
    def from_json(cls, raw: str) -> ReadHookPayload | None:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return None
        if not isinstance(data, dict):
            return None
        tp = data.get("transcript_path")
        if not isinstance(tp, str) or not tp:
            return None
        tool_input = ReadToolInput.from_mapping(data.get("tool_input"))
        if tool_input is None:
            return None
        fmt = data.get("transcript_format", "claude")
        if fmt not in _TRANSCRIPT_FORMATS:
            return None
        tool_use_id = data.get("tool_use_id")
        agent_id = data.get("agent_id")
        return cls(
            transcript_path=Path(tp),
            tool_input=tool_input,
            tool_use_id=tool_use_id if isinstance(tool_use_id, str) else None,
            agent_id=agent_id if isinstance(agent_id, str) else None,
            transcript_format=fmt,
        )


def _claude_agent_transcript(payload: ReadHookPayload) -> Path:
    """The transcript of the agent making the call: a subagent's sits beside the session's."""
    if payload.agent_id is None:
        return payload.transcript_path
    return (
        payload.transcript_path.with_suffix("")
        / "subagents"
        / f"agent-{payload.agent_id}.jsonl"
    )


def _history(payload: ReadHookPayload, transcript: Path) -> ReadHistory:
    match payload.transcript_format:
        case "claude":
            return claude_transcript.read_history(transcript, payload.tool_use_id)
        case "omp":
            return omp_session.read_history(transcript, payload.tool_use_id)
        case "antigravity":
            return antigravity_transcript.read_history(transcript)


def build_repeat_read_block_message(raw_payload: str) -> str | None:
    """The message that blocks this read, or None to let it through."""
    payload = ReadHookPayload.from_json(raw_payload)
    if payload is None:
        return None
    args = payload.tool_input
    transcript = (
        _claude_agent_transcript(payload)
        if payload.transcript_format == "claude"
        else payload.transcript_path
    )
    if (
        args.pages is not None
        or not transcript.is_file()
        or not args.file_path.is_file()
    ):
        return None
    wanted = args.span()
    history = _history(payload, transcript)
    message = block_message(wanted, history)
    if payload.transcript_format == "antigravity":
        blocked = (
            history.just_blocked | {wanted}
            if message
            else history.just_blocked - {wanted}
        )
        if blocked != history.just_blocked:
            antigravity_transcript.write_ledger(transcript, blocked)
    return message
