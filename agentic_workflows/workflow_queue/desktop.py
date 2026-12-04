"""Bind the native Desktop request to the observed principal, parent, profile and checkout."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from agentic_workflows.spec_workflow.repository import Repository

TOOLS = frozenset(
    {
        "mcp__ccd_session__start_session",
        *{
            f"mcp__ccd_session_mgmt__{name}"
            for name in (
                "get_session",
                "list_sessions",
                "list_events",
                "send_message",
                "stop_session",
                "get_usage",
            )
        },
    }
)
LEVELS = ("low", "medium", "high", "xhigh", "max")
PROJECT_SETTINGS = (".claude/settings.json", ".claude/settings.local.json")
_ACCOUNT_RE = re.compile(r"^[a-f0-9]{64}$")
_PACKAGE_ROOT = Path(__file__).resolve().parents[2]


def require_inbound_messages(root: Path, home: Path) -> None:
    """Refuse a child launch while Claude holds or drops messages between sessions.

    With `hold` or `refuse` the child never sees the parent's binding and begin
    messages and the parent never sees the child's reports, so the build stalls
    without a sign. A project file can only tighten the user value, so any held
    value in either place wins.
    """
    files = [
        home / ".claude/settings.json",
        *(root / name for name in PROJECT_SETTINGS),
    ]
    for file in files:
        if not file.exists():
            continue
        raw = json.loads(file.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError(f"Expected JSON object in {file}")
        value = raw.get("crossSessionInbound")
        if value is not None and value not in {"accept", "hold", "refuse"}:
            raise ValueError(
                f"Invalid crossSessionInbound value {value!r} in {file}"
            )
        if value in {"hold", "refuse"}:
            raise ValueError(
                f'crossSessionInbound is "{value}" in {file}, so the child and the parent '
                'would never see each other\'s messages; set it to "accept" there and dispatch again'
            )


@dataclass(frozen=True)
class Native:
    account: str
    tools: frozenset[str]
    models: dict[str, str]
    parent_model: str
    parent_effort: str
    permission: str

    def __post_init__(self) -> None:
        if not isinstance(self.account, str) or not _ACCOUNT_RE.fullmatch(self.account):
            raise ValueError("account must be a 64-character lowercase hex digest")
        if not isinstance(self.tools, frozenset):
            object.__setattr__(self, "tools", frozenset(self.tools))
        if missing := TOOLS - self.tools:
            raise ValueError(f"Desktop lacks required tools: {sorted(missing)}")
        if not isinstance(self.models, dict):
            raise ValueError("models must be a mapping")
        for family, model in self.models.items():
            if family not in {"sonnet", "opus"}:
                raise ValueError(f"Unsupported model family {family!r}")
            if not isinstance(model, str) or not model.startswith(f"claude-{family}-"):
                raise ValueError(f"Expected a full advertised {family} model ID")
        if not isinstance(self.parent_model, str) or not self.parent_model:
            raise ValueError("parent_model must be a non-empty string")
        if self.parent_effort not in LEVELS:
            raise ValueError(f"Unsupported parent_effort {self.parent_effort!r}")
        if not isinstance(self.permission, str) or not self.permission:
            raise ValueError("permission must be a non-empty string")

    def to_dict(self) -> dict[str, Any]:
        return {
            "account": self.account,
            "tools": sorted(self.tools),
            "models": dict(self.models),
            "parent_model": self.parent_model,
            "parent_effort": self.parent_effort,
            "permission": self.permission,
        }

    @classmethod
    def from_payload(cls, raw: object) -> Native:
        if not isinstance(raw, dict):
            raise ValueError("Native evidence must be a JSON object")
        required = {
            "account",
            "tools",
            "models",
            "parent_model",
            "parent_effort",
            "permission",
        }
        missing = required - set(raw)
        if missing:
            raise ValueError(f"Native missing fields: {sorted(missing)}")
        raw_tools = raw["tools"]
        if not isinstance(raw_tools, (list, set, frozenset, tuple)):
            raise ValueError("Native.tools must be a sequence")
        return cls(
            account=raw["account"],
            tools=frozenset(raw_tools),
            models=dict(raw["models"]) if isinstance(raw["models"], dict) else raw["models"],
            parent_model=raw["parent_model"],
            parent_effort=raw["parent_effort"],
            permission=raw["permission"],
        )


@cache
def _load_profiles_from(rule_path: Path) -> dict[str, tuple[str, str]]:
    rows = re.findall(
        r"^\| (implement|lean|spec) \| (sonnet|opus) \| (high|xhigh) \|$",
        rule_path.read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    modes = {"implement", "lean", "spec"}
    if len(rows) != len(modes) or {row[0] for row in rows} != modes:
        raise ValueError("Missing Desktop session assignments in model-assignment.md")
    return {mode: (family, effort) for mode, family, effort in rows}


def profiles(root: Path | None = None) -> dict[str, tuple[str, str]]:
    if root is not None:
        candidate = root / ".agents/rules/model-assignment.md"
        if candidate.is_file():
            return _load_profiles_from(candidate.resolve())
    return _load_profiles_from((_PACKAGE_ROOT / ".agents/rules/model-assignment.md").resolve())


def requested(
    host: Native, mode: str, root: Path | None = None
) -> tuple[str, str]:
    family, effort = profiles(root)[mode]
    model = next(
        (identifier for name, identifier in host.models.items() if name == family), ""
    )
    if (
        not model
        or not any(f"-{name}-" in host.parent_model for name in ("opus", "sonnet"))
        or (family == "opus" and "-opus-" not in host.parent_model)
        or LEVELS.index(host.parent_effort) < LEVELS.index(effort)
    ):
        raise ValueError(f"Desktop parent must support {family} at {effort} effort")
    return model, effort


def checkout(root: Path, parent: str, mode: str) -> Path:
    if mode == "spec":
        repo = Repository(root)
        return repo.start(parent)
    return root
