"""Usage comes only from Desktop's own usage tool; only a fresh reading releases a hold."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from agentic_workflows.usage_guard import (
    LIMIT_RECHECK,
    RESUME_DELAY,
    Verdict,
    judge_reading,
)

# Extra spending starts only after a limit passes 100%, and work already stops at
# 97%. While extra usage is on, the alarm reopens the parent this often so a jump
# between readings is caught before spending runs on.
EXTRA_USAGE_CHECK = timedelta(minutes=10)

SESSION_WINDOW = "5-hour limit"
FAMILY_PREFIX = "Weekly · "
ALL_MODELS = "all models"


def _parse_percent(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a number")
    number = float(value)
    if not math.isfinite(number) or number < 0 or number > 100:
        raise ValueError(f"{label} must be finite and between 0 and 100")
    return number


def _parse_aware_dt(value: object, label: str) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        parsed = datetime.fromisoformat(value)
    else:
        raise ValueError(f"{label} must be an ISO-8601 datetime string")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{label} must include timezone info")
    return parsed


@dataclass(frozen=True)
class Window:
    percent: float
    reset: datetime

    def __post_init__(self) -> None:
        object.__setattr__(self, "percent", _parse_percent(self.percent, "percent"))
        object.__setattr__(self, "reset", _parse_aware_dt(self.reset, "reset"))

    def to_dict(self) -> dict[str, Any]:
        return {"percent": self.percent, "reset": self.reset.isoformat()}

    @classmethod
    def from_payload(cls, raw: object) -> Window:
        if not isinstance(raw, dict):
            raise ValueError("Window must be a JSON object")
        return cls(percent=raw["percent"], reset=raw["reset"])


@dataclass(frozen=True)
class DesktopWindow:
    label: str
    percent_used: float
    resets_at: datetime

    def __post_init__(self) -> None:
        if not isinstance(self.label, str):
            raise ValueError("DesktopWindow.label must be a string")
        object.__setattr__(
            self, "percent_used", _parse_percent(self.percent_used, "percentUsed")
        )
        object.__setattr__(
            self, "resets_at", _parse_aware_dt(self.resets_at, "resetsAt")
        )

    @classmethod
    def from_payload(cls, raw: object) -> DesktopWindow:
        if not isinstance(raw, dict):
            raise ValueError("DesktopWindow must be a JSON object")
        for key in ("label", "percentUsed", "resetsAt"):
            if key not in raw:
                raise ValueError(f"DesktopWindow missing {key!r}")
        return cls(
            label=raw["label"],
            percent_used=raw["percentUsed"],
            resets_at=raw["resetsAt"],
        )


def family(window: DesktopWindow) -> str | None:
    """The model family a per-model weekly window limits, or None for an account-wide window."""
    name = window.label.removeprefix(FAMILY_PREFIX)
    if name in {window.label, ALL_MODELS}:
        return None
    return name.lower()


@dataclass(frozen=True)
class ExtraUsage:
    enabled: bool

    def __post_init__(self) -> None:
        if not isinstance(self.enabled, bool):
            raise ValueError("ExtraUsage.enabled must be a boolean")

    @classmethod
    def from_payload(cls, raw: object) -> ExtraUsage:
        if not isinstance(raw, dict) or "enabled" not in raw:
            raise ValueError("ExtraUsage requires boolean 'enabled'")
        return cls(enabled=raw["enabled"])


@dataclass(frozen=True)
class DesktopReading:
    """The `plan` object of Desktop's `get_usage` tool; fields the queue does not read are ignored."""

    status: str
    windows: tuple[DesktopWindow, ...]
    extra_usage: ExtraUsage

    def __post_init__(self) -> None:
        if self.status != "ok":
            raise ValueError(f"DesktopReading status must be 'ok', got {self.status!r}")

    @classmethod
    def from_payload(cls, raw: object) -> DesktopReading:
        if not isinstance(raw, dict):
            raise ValueError("DesktopReading must be a JSON object")
        for key in ("status", "windows", "extraUsage"):
            if key not in raw:
                raise ValueError(f"DesktopReading missing {key!r}")
        raw_windows = raw["windows"]
        if not isinstance(raw_windows, list):
            raise ValueError("DesktopReading.windows must be a list")
        return cls(
            status=raw["status"],
            windows=tuple(DesktopWindow.from_payload(w) for w in raw_windows),
            extra_usage=ExtraUsage.from_payload(raw["extraUsage"]),
        )


@dataclass
class Watch:
    armed: bool = False
    verdict: Verdict = Verdict.STOP
    reason: str = "Read usage with Desktop's get_usage tool"
    observed: datetime | None = None
    due: datetime | None = None
    reset_hold: datetime | None = None
    models: dict[str, Window] = field(default_factory=dict)
    signal: datetime | None = None
    delivered: datetime | None = None

    def refuse(self, reason: str, now: datetime) -> None:
        self.verdict, self.reason, self.due = Verdict.STOP, reason, now + LIMIT_RECHECK
        self.signal = None

    def read(self, reading: DesktopReading, now: datetime) -> None:
        shared = {
            w.label: Window(percent=w.percent_used, reset=w.resets_at)
            for w in reading.windows
            if family(w) is None
        }
        session = shared.get(SESSION_WINDOW)
        if session is None or session.reset <= now:
            self.refuse("Desktop's reading has no current 5-hour limit", now)
            return
        # Every account-wide window counts, so a limit Desktop adds later also holds work.
        fullest = max(shared.values(), key=lambda w: w.percent)
        self.verdict = judge_reading(percent=fullest.percent, extra_spent=0, baseline=0)
        if self.verdict == Verdict.STOP:
            self.reset_hold = fullest.reset + RESUME_DELAY
        elif self.reset_hold and now < self.reset_hold:
            self.verdict = Verdict.STOP
        else:
            self.reset_hold = None
        self.reason = f"{self.verdict.value}: {fullest.percent:g}% used"
        families = {
            name: Window(percent=w.percent_used, reset=w.resets_at)
            for w in reading.windows
            if (name := family(w))
        }
        self.models = {
            **families,
            **{
                k: v
                for k, v in self.models.items()
                if self.model_verdict(k) == Verdict.STOP
                and now < v.reset + RESUME_DELAY
                and (k not in families or families[k].percent < v.percent)
            },
        }
        self.observed = now
        checks = [
            w.reset + RESUME_DELAY
            for k, w in self.models.items()
            if self.model_verdict(k) != Verdict.OK
        ]
        if self.verdict != Verdict.OK:
            checks.append(self.reset_hold or fullest.reset + RESUME_DELAY)
        if reading.extra_usage.enabled:
            checks.append(now + EXTRA_USAGE_CHECK)
        self.due = min(checks, default=None)
        if self.verdict != Verdict.OK:
            self.signal = None

    def expire(self, now: datetime) -> None:
        """A model window whose reset has passed no longer holds work back."""
        self.models = {
            k: v for k, v in self.models.items() if now < v.reset + RESUME_DELAY
        }

    def model_verdict(self, family_name: str) -> Verdict:
        window = self.models.get(family_name)
        return (
            judge_reading(percent=window.percent, extra_spent=0, baseline=0)
            if window
            else Verdict.OK
        )

    def allowed(self, now: datetime) -> bool:
        return bool(
            self.armed
            and self.verdict == Verdict.OK
            and self.observed
            and self.observed >= now - LIMIT_RECHECK
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "armed": self.armed,
            "verdict": self.verdict.value,
            "reason": self.reason,
            "observed": self.observed.isoformat() if self.observed else None,
            "due": self.due.isoformat() if self.due else None,
            "reset_hold": self.reset_hold.isoformat() if self.reset_hold else None,
            "models": {k: v.to_dict() for k, v in self.models.items()},
            "signal": self.signal.isoformat() if self.signal else None,
            "delivered": self.delivered.isoformat() if self.delivered else None,
        }

    @classmethod
    def from_payload(cls, raw: object) -> Watch:
        if not isinstance(raw, dict):
            raise ValueError("Watch must be a JSON object")
        raw_models = raw.get("models", {})
        if not isinstance(raw_models, dict):
            raise ValueError("Watch.models must be an object")
        return cls(
            armed=bool(raw.get("armed", False)),
            verdict=Verdict(raw.get("verdict", Verdict.STOP.value)),
            reason=str(
                raw.get("reason", "Read usage with Desktop's get_usage tool")
            ),
            observed=(
                _parse_aware_dt(raw["observed"], "observed")
                if raw.get("observed") is not None
                else None
            ),
            due=(
                _parse_aware_dt(raw["due"], "due")
                if raw.get("due") is not None
                else None
            ),
            reset_hold=(
                _parse_aware_dt(raw["reset_hold"], "reset_hold")
                if raw.get("reset_hold") is not None
                else None
            ),
            models={k: Window.from_payload(v) for k, v in raw_models.items()},
            signal=(
                _parse_aware_dt(raw["signal"], "signal")
                if raw.get("signal") is not None
                else None
            ),
            delivered=(
                _parse_aware_dt(raw["delivered"], "delivered")
                if raw.get("delivered") is not None
                else None
            ),
        )
