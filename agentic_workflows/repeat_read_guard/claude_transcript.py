"""Reads held by a Claude Code agent, from its own transcript JSONL."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from agentic_workflows.repeat_read_guard.core import (
    BLOCK_MARKER,
    ReadHistory,
    Span,
    parse_timestamp,
)

DEFAULT_READ_LIMIT = 2000
"""Lines Claude Code's Read tool returns when a call gives no limit."""

_RELEVANT_LINE_MARKERS = ('"tool_use"', '"tool_result"', '"compact_boundary"')


def _opt_int(value: object) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.lstrip("-").isdigit():
        return int(value)
    return None


@dataclass(frozen=True)
class ReadToolInput:
    """The arguments of one Read tool call."""

    file_path: Path
    offset: int | None = None
    limit: int | None = None
    pages: str | None = None

    @classmethod
    def from_mapping(cls, raw: object) -> ReadToolInput | None:
        if not isinstance(raw, dict):
            return None
        fp = raw.get("file_path")
        if not isinstance(fp, str) or not fp:
            return None
        pages = raw.get("pages")
        if pages is not None and not isinstance(pages, str):
            return None
        return cls(
            file_path=Path(fp),
            offset=_opt_int(raw.get("offset")),
            limit=_opt_int(raw.get("limit")),
            pages=pages,
        )

    def span(self) -> Span:
        first = max(self.offset or 1, 1)
        return Span(
            self.file_path.resolve(),
            first,
            first + (self.limit or DEFAULT_READ_LIMIT) - 1,
        )


def _result_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            block.get("text", "")
            for block in content
            if isinstance(block, dict) and isinstance(block.get("text"), str)
        )
    return ""


def read_history(transcript: Path, current_call: str | None) -> ReadHistory:
    history = ReadHistory()
    calls: dict[str, Span] = {}
    for line in transcript.read_text(encoding="utf-8").splitlines():
        if not any(marker in line for marker in _RELEVANT_LINE_MARKERS):
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(record, dict):
            continue
        if record.get("subtype") == "compact_boundary":
            history.forget_all()
            continue
        message = record.get("message")
        if not isinstance(message, dict):
            continue
        content = message.get("content")
        if not isinstance(content, list):
            continue
        timestamp = parse_timestamp(record.get("timestamp"))
        for block in content:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if (
                btype == "tool_use"
                and block.get("name") == "Read"
                and isinstance(block.get("id"), str)
                and block["id"]
                and block["id"] != current_call
            ):
                parsed = ReadToolInput.from_mapping(block.get("input"))
                if parsed is not None:
                    calls[block["id"]] = parsed.span()
            elif btype == "tool_result":
                tool_use_id = block.get("tool_use_id")
                if isinstance(tool_use_id, str) and tool_use_id in calls:
                    span = calls[tool_use_id]
                    if block.get("is_error") is True:
                        if BLOCK_MARKER in _result_text(block.get("content")):
                            history.record_blocked(span)
                        continue
                    history.record_returned(span, timestamp)
    return history
