"""Turn a host tool call into the PreToolUse payloads the shared guards read.

Each guard script reads Claude's payload shape: `tool_name`, `tool_input`
(`command` for Bash, `file_path` for Edit and Write, the Read arguments, the
Agent dispatch fields), `cwd`, `session_id`, `transcript_path` and
`tool_use_id`. A host tool with no Claude counterpart yields no payload, so no
guard runs for it. A call that edits several files yields one payload per file.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agentic_workflows.repeat_read_guard.antigravity_transcript import (
    READ_TOOLS,
    decode_arguments,
)
from agentic_workflows.repeat_read_guard.omp_session import read_span


@dataclass(frozen=True)
class GuardCall:
    """One Claude-shaped PreToolUse payload; `tool_name` picks the guards that run on it."""

    tool_name: str
    payload: dict[str, Any]


def _require_dict(value: object, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a JSON object")
    return value


def _require_str(data: dict[str, Any], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str):
        raise ValueError(f"{key} must be a string")
    return value


def _opt_str(data: dict[str, Any], key: str) -> str | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{key} must be a string or null")
    return value


def _opt_int(data: dict[str, Any], key: str) -> int | None:
    value = data.get(key)
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"{key} must be an integer")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.lstrip("-").isdigit():
        return int(value)
    raise ValueError(f"{key} must be an integer")


@dataclass(frozen=True)
class CodexToolEvent:
    """Codex's native PreToolUse input for a shell, patch, or spawn."""

    tool_name: str
    tool_use_id: str
    tool_input: dict[str, Any]
    cwd: Path
    session_id: str

    @classmethod
    def from_json(cls, raw: str) -> CodexToolEvent:
        data = _require_dict(json.loads(raw), "CodexToolEvent")
        return cls(
            tool_name=_require_str(data, "tool_name"),
            tool_use_id=_require_str(data, "tool_use_id"),
            tool_input=_require_dict(data.get("tool_input"), "tool_input"),
            cwd=Path(_require_str(data, "cwd")),
            session_id=_require_str(data, "session_id"),
        )


_CODEX_PATCH_PATH = re.compile(
    r"^\*\*\* (?:Add File|Update File|Delete File|Move to): ([^\r\n]+)$",
    re.MULTILINE,
)


def codex_calls(event: CodexToolEvent) -> list[GuardCall]:
    base: dict[str, Any] = {
        "host": "codex",
        "hook_event_name": "PreToolUse",
        "session_id": event.session_id,
        "tool_use_id": event.tool_use_id,
        "cwd": event.cwd.as_posix(),
    }
    match event.tool_name:
        case "Bash":
            command = _require_str(event.tool_input, "command")
            return [_call("Bash", base, {"command": command})]
        case "apply_patch":
            patch = _require_str(event.tool_input, "command")
            paths = dict.fromkeys(
                _CODEX_PATCH_PATH.findall(patch.replace("\r\n", "\n"))
            )
            if not paths:
                raise ValueError("Codex patch has no recognizable file paths")
            return [
                _call("Edit", base, {"file_path": (event.cwd / path).as_posix()})
                for path in paths
            ]
        case "spawn_agent":
            agent_type = _opt_str(event.tool_input, "agent_type")
            return [_call("Agent", base, {"subagent_type": agent_type})]
        case _:
            return []


@dataclass(frozen=True)
class OmpToolEvent:
    """What `.omp/hooks/pre/repo-guards.ts` sends for one `tool_call` event."""

    tool_name: str
    tool_call_id: str
    tool_input: dict[str, Any]
    cwd: Path
    session_id: str
    session_file: Path | None = None

    @classmethod
    def from_json(cls, raw: str) -> OmpToolEvent:
        data = _require_dict(json.loads(raw), "OmpToolEvent")
        sf = _opt_str(data, "session_file")
        return cls(
            tool_name=_require_str(data, "tool_name"),
            tool_call_id=_require_str(data, "tool_call_id"),
            tool_input=_require_dict(data.get("tool_input"), "tool_input"),
            cwd=Path(_require_str(data, "cwd")),
            session_id=_require_str(data, "session_id"),
            session_file=Path(sf) if sf else None,
        )


def omp_calls(event: OmpToolEvent) -> list[GuardCall]:
    base: dict[str, Any] = {
        "hook_event_name": "PreToolUse",
        "session_id": event.session_id,
        "tool_use_id": event.tool_call_id,
        "cwd": event.cwd.as_posix(),
    }
    match event.tool_name:
        case "bash":
            command = _require_str(event.tool_input, "command")
            bash_cwd = _opt_str(event.tool_input, "cwd")
            cwd = event.cwd / bash_cwd if bash_cwd else event.cwd
            return [_call("Bash", base | {"cwd": cwd.as_posix()}, {"command": command})]
        case "read":
            path_arg = _require_str(event.tool_input, "path")
            span = read_span(path_arg, event.cwd)
            if span is None or event.session_file is None:
                return []
            read_input: dict[str, Any] = {
                "file_path": span.path.as_posix(),
                "offset": span.first,
                "limit": span.last - span.first + 1,
            }
            transcript: dict[str, Any] = {
                "transcript_path": event.session_file.as_posix(),
                "transcript_format": "omp",
            }
            return [_call("Read", base | transcript, read_input)]
        case "edit":
            single = _opt_str(event.tool_input, "path")
            raw_paths = event.tool_input.get("paths", [])
            if not isinstance(raw_paths, list) or not all(
                isinstance(p, str) for p in raw_paths
            ):
                raise ValueError("edit paths must be a list of strings")
            paths = [single, *raw_paths] if single else list(raw_paths)
            return [
                _call("Edit", base, {"file_path": (event.cwd / path).as_posix()})
                for path in paths
            ]
        case "write":
            path = _require_str(event.tool_input, "path")
            return [_call("Write", base, {"file_path": (event.cwd / path).as_posix()})]
        case "task":
            agent = _opt_str(event.tool_input, "agent")
            tasks = event.tool_input.get("tasks", [])
            if isinstance(tasks, list) and tasks:
                batch = [
                    {"subagent_type": _require_str(_require_dict(item, "task"), "agent")}
                    for item in tasks
                ]
                return [_call("Agent", base, {"Subagents": batch})]
            return [_call("Agent", base, {"subagent_type": agent})] if agent else []
        case _:
            return []


@dataclass(frozen=True)
class AntigravityToolEvent:
    """Antigravity's PreToolUse hook input."""

    tool_name: str
    tool_args: str | dict[str, Any]
    workspace_paths: list[Path]
    conversation_id: str
    transcript_path: Path | None = None

    @classmethod
    def from_json(cls, raw: str) -> AntigravityToolEvent:
        data = _require_dict(json.loads(raw), "AntigravityToolEvent")
        tool_call = _require_dict(data.get("toolCall"), "toolCall")
        ws = data.get("workspacePaths")
        if not isinstance(ws, list) or not ws or not all(isinstance(p, str) for p in ws):
            raise ValueError("workspacePaths must be a non-empty list of path strings")
        tp = _opt_str(data, "transcriptPath")
        raw_args = tool_call.get("args", {})
        if not isinstance(raw_args, (str, dict)):
            raise ValueError("toolCall.args must be a string or object")
        return cls(
            tool_name=_require_str(tool_call, "name"),
            tool_args=raw_args,
            workspace_paths=[Path(p) for p in ws],
            conversation_id=_require_str(data, "conversationId"),
            transcript_path=Path(tp) if tp else None,
        )


_SPECIALIST_IN_BRIEF = re.compile(
    r"(?:\.agents/specialists|\.claude/agents)/([a-z0-9][a-z0-9-]*)\.md\b"
)

_ANTIGRAVITY_WRITES = {
    "write_to_file": "Write",
    "write_file": "Write",
    "replace_file_content": "Edit",
    "multi_replace_file_content": "Edit",
    "edit_file": "Edit",
}


def antigravity_calls(event: AntigravityToolEvent) -> list[GuardCall]:
    root = event.workspace_paths[0]
    base: dict[str, Any] = {
        "hook_event_name": "PreToolUse",
        "session_id": event.conversation_id,
        "cwd": root.as_posix(),
    }
    name = event.tool_name
    arguments = decode_arguments(event.tool_args)
    if name == "run_command":
        command_line = _require_str(arguments, "CommandLine")
        cmd_cwd = _opt_str(arguments, "Cwd")
        cwd = root / cmd_cwd if cmd_cwd else root
        antigravity = {"cwd": cwd.as_posix(), "host": "antigravity"}
        return [_call("Bash", base | antigravity, {"command": command_line})]
    if name == "manage_task":
        action = _opt_str(arguments, "Action")
        return [_call("ManageTaskStatus", base, {})] if action == "status" else []
    if name in READ_TOOLS:
        path = _opt_str(arguments, "AbsolutePath") or _opt_str(arguments, "Path")
        content_offset = _opt_int(arguments, "ContentOffset")
        if path is None or content_offset is not None or event.transcript_path is None:
            return []
        start_line = _opt_int(arguments, "StartLine")
        end_line = _opt_int(arguments, "EndLine")
        read_input: dict[str, Any] = {"file_path": (root / path).as_posix()}
        if start_line is not None:
            read_input["offset"] = start_line
        if start_line is not None and end_line is not None:
            read_input["limit"] = end_line - start_line + 1
        transcript: dict[str, Any] = {
            "transcript_path": event.transcript_path.as_posix(),
            "transcript_format": "antigravity",
        }
        return [_call("Read", base | transcript, read_input)]
    if name in _ANTIGRAVITY_WRITES:
        path = _opt_str(arguments, "TargetFile") or _opt_str(arguments, "Path")
        return (
            [
                _call(
                    _ANTIGRAVITY_WRITES[name],
                    base,
                    {"file_path": (root / path).as_posix()},
                )
            ]
            if path
            else []
        )
    if name == "invoke_subagent":
        return [_call("Agent", base, arguments)]
    if name == "swarm":
        return _antigravity_swarm_calls(base, arguments)
    return []


def _antigravity_swarm_calls(
    base: dict[str, Any], arguments: dict[str, Any]
) -> list[GuardCall]:
    if _opt_str(arguments, "action") != "add":
        return []
    brief = _opt_str(arguments, "brief") or ""
    match = _SPECIALIST_IN_BRIEF.search(brief)
    role = match.group(1) if match else _opt_str(arguments, "name")
    if not role:
        return [_call("Agent", base, {})]
    raw_tasks = arguments.get("tasks")
    tasks = raw_tasks if isinstance(raw_tasks, list) else []
    n_val = _opt_int(arguments, "n")
    count = len(tasks) if tasks else max(n_val or 1, 1)
    if count > 1:
        batch = [{"subagent_type": role} for _ in range(count)]
        return [_call("Agent", base, {"Subagents": batch})]
    return [_call("Agent", base, {"subagent_type": role})]


def _call(
    tool_name: str, base: dict[str, Any], tool_input: dict[str, Any]
) -> GuardCall:
    return GuardCall(
        tool_name, base | {"tool_name": tool_name, "tool_input": tool_input}
    )
