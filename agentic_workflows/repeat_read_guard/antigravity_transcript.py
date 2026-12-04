"""Reads held by an Antigravity agent, from its conversation transcript."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from agentic_workflows.repeat_read_guard.core import ReadHistory, Span, parse_timestamp

READ_TOOLS = frozenset({"view_file", "read_file"})
"""Antigravity's file-read tools, current and previous generation."""

LEDGER_NAME = "repeat_read_blocks.json"

_NOT_RESULTS = frozenset(
    {
        "SYSTEM_MESSAGE",
        "USER_INPUT",
        "CHECKPOINT",
        "CONVERSATION_HISTORY",
        "ERROR_MESSAGE",
        "EPHEMERAL_MESSAGE",
    }
)
_SHOWING = re.compile(r"^Showing lines (\d+)(?:-| to )(\d+)", re.MULTILINE)


def decode_arguments(raw: str | dict[str, Any]) -> dict[str, Any]:
    """Antigravity writes call arguments as JSON, each text, list or object value itself JSON-encoded."""
    if isinstance(raw, str):
        if not raw.strip():
            return {}
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError("decoded Antigravity arguments must be an object")
        arguments = parsed
    else:
        arguments = raw
    decoded: dict[str, Any] = {}
    for key, value in arguments.items():
        if isinstance(value, str) and value.startswith(('"', "[", "{")):
            decoded[key] = json.loads(value)
        else:
            decoded[key] = value
    return decoded


def _tool_call_read_path(call: object) -> Path | None:
    if not isinstance(call, dict):
        return None
    if call.get("name") not in READ_TOOLS:
        return None
    raw_args = call.get("args", "")
    if not isinstance(raw_args, (str, dict)):
        return None
    try:
        arguments = decode_arguments(raw_args)
    except (json.JSONDecodeError, ValueError):
        return None
    if "ContentOffset" in arguments:
        return None
    path = arguments.get("AbsolutePath", arguments.get("Path"))
    return Path(path).resolve() if isinstance(path, str) else None


def read_history(transcript: Path) -> ReadHistory:
    history = ReadHistory()
    calls: list[Path | None] = []
    results: list[dict[str, Any] | None] = []

    def settle_group() -> None:
        if len(results) != len(calls):
            return
        for path, step in zip(calls, results, strict=True):
            if path is None or step is None or step.get("status") != "DONE":
                continue
            content = step.get("content")
            if not isinstance(content, str):
                continue
            showing = _SHOWING.search(content)
            if showing is not None:
                history.record_returned(
                    Span(path, int(showing[1]), int(showing[2])),
                    parse_timestamp(step.get("created_at")),
                )

    for line in transcript.read_text(encoding="utf-8").splitlines():
        try:
            step = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(step, dict):
            continue
        step_type = step.get("type")
        if step_type == "PLANNER_RESPONSE":
            settle_group()
            raw_calls = step.get("tool_calls")
            calls = (
                [_tool_call_read_path(call) for call in raw_calls]
                if isinstance(raw_calls, list)
                else []
            )
            results = []
        elif step_type == "CHECKPOINT":
            history.forget_all()
            results = [None for _ in results]
        elif step_type not in _NOT_RESULTS:
            results.append(step)
    settle_group()
    history.just_blocked.update(_read_ledger(transcript.parent / LEDGER_NAME))
    return history


def _read_ledger(ledger: Path) -> set[Span]:
    if not ledger.is_file():
        return set()
    try:
        rows = json.loads(ledger.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set()
    if not isinstance(rows, list):
        return set()
    result: set[Span] = set()
    for row in rows:
        if (
            isinstance(row, list)
            and len(row) == 3
            and isinstance(row[0], str)
            and isinstance(row[1], int)
            and isinstance(row[2], int)
        ):
            result.add(Span(Path(row[0]), row[1], row[2]))
    return result


def write_ledger(transcript: Path, blocked: set[Span]) -> None:
    """Remember the spans whose latest attempt was blocked, so repeating that exact call goes through."""
    rows = sorted((span.path.as_posix(), span.first, span.last) for span in blocked)
    (transcript.parent / LEDGER_NAME).write_text(json.dumps(rows), encoding="utf-8")
