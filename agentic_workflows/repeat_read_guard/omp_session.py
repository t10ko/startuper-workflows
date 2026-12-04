"""Reads held by an OMP agent, from its session JSONL (`~/.omp/agent/sessions/<cwd-slug>/*.jsonl`)."""

from __future__ import annotations

import json
import re
from pathlib import Path

from agentic_workflows.repeat_read_guard.core import (
    BLOCK_MARKER,
    ReadHistory,
    Span,
    parse_timestamp,
)

DEFAULT_READ_LIMIT = 300
"""OMP's `read.defaultLimit` default."""

_SELECTOR = re.compile(r"^(?P<first>\d+)(?:-(?P<last>\d+)|\+(?P<count>\d+))?$")
_FORGETTING_ENTRIES = frozenset({"compaction", "reset_boundary"})


def read_span(path_argument: str, cwd: Path) -> Span | None:
    """The lines a `read` call with this `path` argument returns, or None when the selector is not modelled."""
    path_text, _, selector = path_argument.partition(":")
    path = (cwd / path_text).resolve()
    if not selector:
        return Span(path, 1, DEFAULT_READ_LIMIT)
    match = _SELECTOR.match(selector)
    if match is None:
        return None
    first = max(int(match["first"]), 1)
    if match["last"] is not None:
        return Span(path, first, int(match["last"]))
    if match["count"] is not None:
        return Span(path, first, first + int(match["count"]) - 1)
    return Span(path, first, first + DEFAULT_READ_LIMIT - 1)


def _message_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            block.get("text", "")
            for block in content
            if isinstance(block, dict) and isinstance(block.get("text"), str)
        )
    return ""


def read_history(session_file: Path, current_call: str | None) -> ReadHistory:
    history = ReadHistory()
    cwd: Path | None = None
    calls: dict[str, Span] = {}
    for line in session_file.read_text(encoding="utf-8").splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(entry, dict):
            continue
        etype = entry.get("type")
        if etype == "session" and isinstance(entry.get("cwd"), str):
            cwd = Path(entry["cwd"])
        elif etype in _FORGETTING_ENTRIES:
            history.forget_all()
        message = entry.get("message")
        if not isinstance(message, dict) or cwd is None:
            continue
        role = message.get("role")
        content = message.get("content")
        if role == "assistant" and isinstance(content, list):
            for block in content:
                if not isinstance(block, dict):
                    continue
                args = block.get("arguments")
                path = args.get("path") if isinstance(args, dict) else None
                call_id = block.get("id")
                if (
                    block.get("type") == "toolCall"
                    and block.get("name") == "read"
                    and isinstance(call_id, str)
                    and call_id
                    and call_id != current_call
                    and isinstance(path, str)
                ):
                    span = read_span(path, cwd)
                    if span is not None:
                        calls[call_id] = span
        elif role == "toolResult":
            call_id = message.get("toolCallId")
            if isinstance(call_id, str) and call_id in calls:
                span = calls[call_id]
                if not message.get("isError"):
                    history.record_returned(span, parse_timestamp(entry.get("timestamp")))
                elif BLOCK_MARKER in _message_text(content):
                    history.record_blocked(span)
    return history
