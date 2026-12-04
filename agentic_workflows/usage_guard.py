"""The usage guard: stop a long agent run before the plan's 5-hour limit.

At 97% of the 5-hour window every agent and background job stops, and nothing
starts again until the window has reset. Extra usage can be on, so passing 100%
spends real money and the limit is never relaxed.
`.agents/skills/implement/references/usage-guard.md` owns the full rule the
lead follows; this module is the part a script can carry.

Nothing here can read the plan's usage: that figure is only reachable through
the host's `get_usage` tool, which the lead calls. The lead then hands the
reading to `python3 .agents/scripts/usage_guard.py check`, which judges it,
records whether dispatch is refused, and prints what the lead does next. The
Agent-tool PreToolUse hook (`.agents/hooks/limit_review_loop_iterations.py`)
reads the same record through `dispatch_denial`, so a refusal holds even when
the lead forgets.
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import re
import sys
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, assert_never

from agentic_workflows.file_io import write_text_atomic
from agentic_workflows.git_checkout_resolution import main_checkout_root
from agentic_workflows.time import utc_now

STOP_PERCENT = 97.0

# A builder runs about an hour, so one started in the last five points would be
# killed by the stop above: from here no new agent starts.
NO_DISPATCH_PERCENT = 92.0

# The window's reset is not an instant for the host's own accounting, so the
# resume waits this long past `resets_at` before it reads the usage again.
RESUME_DELAY = datetime.timedelta(minutes=3)

# A no-dispatch reading holds for two of the lead's ten-minute checks; each new
# reading renews it, and a guard that stopped checking releases it by itself.
NO_DISPATCH_HOLD = datetime.timedelta(minutes=20)

# After a provider usage-limit error the lead rechecks every 5 minutes and
# waits at most 5 hours in total, then ends `usage limit not lifted`.
LIMIT_RECHECK = datetime.timedelta(minutes=5)
LIMIT_TOTAL = datetime.timedelta(hours=5)
LIMIT_NOT_LIFTED = "usage limit not lifted"

# The Log lines the lead writes for a provider usage-limit pause and its resume;
# a plan-window pause is a different line and is never counted here.
_LIMIT_LINE = re.compile(
    r"^- (\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})(?::\d{2})?Z? usage-limit (pause|resume)\b"
)
_LIMIT_MENTION = re.compile(r"usage-limit (?:pause|resume)\b")
_LOG_HEADING = re.compile(r"^## Log\s*$", re.MULTILINE)

# The record's place under the main checkout.
STATE_FILE = Path("logs/usage_guard.json")

# Named in every refusal, so whoever meets one knows where the rule is written.
_RULE_FILE = ".agents/skills/implement/references/usage-guard.md"


class Verdict(StrEnum):
    OK = "ok"
    NO_DISPATCH = "no-dispatch"
    STOP = "stop"


def _require_aware(value: object, name: str) -> datetime.datetime:
    if not isinstance(value, datetime.datetime) or value.tzinfo is None:
        raise ValueError(f"{name} must be a timezone-aware datetime")
    return value


@dataclass(frozen=True)
class UsageGuardState:
    """What the last reading decided, and the extra-spend figure it is measured by."""

    extra_spent_baseline: float
    deny_until: datetime.datetime | None
    reason: str

    def __post_init__(self) -> None:
        if (
            isinstance(self.extra_spent_baseline, bool)
            or not isinstance(self.extra_spent_baseline, (int, float))
            or not math.isfinite(self.extra_spent_baseline)
            or self.extra_spent_baseline < 0
        ):
            raise ValueError(
                f"extra_spent_baseline must be a finite float >= 0, "
                f"got {self.extra_spent_baseline!r}"
            )
        if self.deny_until is not None:
            _require_aware(self.deny_until, "deny_until")
        if not isinstance(self.reason, str):
            raise ValueError("reason must be a string")

    def to_dict(self) -> dict[str, Any]:
        return {
            "extra_spent_baseline": float(self.extra_spent_baseline),
            "deny_until": (
                self.deny_until.isoformat() if self.deny_until is not None else None
            ),
            "reason": self.reason,
        }

    @classmethod
    def from_payload(cls, payload: object) -> UsageGuardState:
        if not isinstance(payload, dict):
            raise ValueError("usage guard state must be a JSON object")
        allowed = {"extra_spent_baseline", "deny_until", "reason"}
        unknown = set(payload) - allowed
        if unknown:
            raise ValueError(f"unknown usage guard fields: {sorted(unknown)}")
        missing = allowed - set(payload)
        if missing:
            raise ValueError(f"missing usage guard fields: {sorted(missing)}")
        raw_until = payload["deny_until"]
        if raw_until is None:
            deny_until = None
        elif isinstance(raw_until, str):
            deny_until = datetime.datetime.fromisoformat(raw_until)
        else:
            raise ValueError("deny_until must be null or an ISO datetime string")
        return cls(
            extra_spent_baseline=payload["extra_spent_baseline"],
            deny_until=deny_until,
            reason=payload["reason"],
        )


class UsageRecordUnreadable(Exception):
    """The usage record exists but cannot be read, so what it refused is unknown."""


@dataclass(frozen=True)
class OkOutcome:
    """A reading under both limits: dispatch stays open."""


@dataclass(frozen=True)
class NoDispatchOutcome:
    """A reading too close to the limit to start new agents, until `deny_until`."""

    deny_until: datetime.datetime

    def __post_init__(self) -> None:
        _require_aware(self.deny_until, "deny_until")


@dataclass(frozen=True)
class StopOutcome:
    """A reading at the limit: everything stops until `deny_until`, and the
    one-shot resume job fires at `resume_cron`."""

    deny_until: datetime.datetime
    resume_cron: str

    def __post_init__(self) -> None:
        _require_aware(self.deny_until, "deny_until")


type GuardOutcome = OkOutcome | NoDispatchOutcome | StopOutcome


def judge_reading(*, percent: float, extra_spent: float, baseline: float) -> Verdict:
    """The verdict for one reading of the 5-hour window and the extra-usage spend."""
    if percent >= STOP_PERCENT or extra_spent > baseline:
        return Verdict.STOP
    if percent >= NO_DISPATCH_PERCENT:
        return Verdict.NO_DISPATCH
    return Verdict.OK


def state_path_in(checkout_root: Path) -> Path:
    """The record's file under a main checkout: the one place its location is composed."""
    return checkout_root / STATE_FILE


def _read_state(path: Path) -> UsageGuardState | None:
    """The recorded state, or None when nothing has been recorded yet.

    Raises `UsageRecordUnreadable` for a record that exists but cannot be read.
    """
    try:
        return UsageGuardState.from_payload(
            json.loads(path.read_text(encoding="utf-8"))
        )
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as error:
        raise UsageRecordUnreadable(
            f"usage guard record at {path.as_posix()} cannot be read ({error}); "
            f"the usage check with --rebaseline writes a fresh one"
        ) from error


def paused_time(log: str, *, now: datetime.datetime) -> datetime.timedelta:
    """The total time the Log's `usage-limit pause` and `usage-limit resume`
    lines span, a pause still open counted up to `now`."""
    _require_aware(now, "now")
    total = datetime.timedelta()
    paused_since: datetime.datetime | None = None
    for line in log.splitlines():
        match = _LIMIT_LINE.match(line)
        if match is None:
            if line.startswith("- ") and _LIMIT_MENTION.search(line):
                raise ValueError(
                    f"Log line is not `- <date> <time>Z usage-limit pause|resume`: {line}"
                )
            continue
        day, clock, event = match.groups()
        at = datetime.datetime.fromisoformat(f"{day}T{clock}").replace(
            tzinfo=datetime.UTC
        )
        if event == "pause" and paused_since is None:
            paused_since = at
        elif event == "resume" and paused_since is not None:
            total += at - paused_since
            paused_since = None
    if paused_since is not None:
        total += now - paused_since
    return total


def limit_verdict(log: str, *, now: datetime.datetime) -> str:
    """The line the lead acts on after a usage-limit error: `wait` with the next
    wake 5 minutes out, or the named fail once 5 hours have been waited."""
    paused = paused_time(log, now=now)
    minutes = int(paused.total_seconds()) // 60
    held = f"paused={minutes // 60}h{minutes % 60:02d}m"
    if paused >= LIMIT_TOTAL:
        return f"{LIMIT_NOT_LIFTED} {held}"
    wake = now + LIMIT_RECHECK
    return (
        f"wait next-wake={wake.isoformat(timespec='seconds')} "
        f"wake-cron='{cron_expression(wake)}' {held}"
    )


def cron_expression(at: datetime.datetime) -> str:
    """A one-shot cron expression for `at` in this machine's local time zone."""
    _require_aware(at, "at")
    local = at.astimezone()
    return f"{local.minute} {local.hour} {local.day} {local.month} *"


def _write_state(
    path: Path,
    *,
    baseline: float,
    deny_until: datetime.datetime | None,
    reason: str,
) -> None:
    """Write the record the dispatch hook reads."""
    write_text_atomic(
        path,
        json.dumps(
            UsageGuardState(
                extra_spent_baseline=baseline, deny_until=deny_until, reason=reason
            ).to_dict()
        ),
    )


def record_reading(
    path: Path,
    *,
    percent: float,
    resets_at: datetime.datetime,
    extra_spent: float,
    rebaseline: bool,
    now: datetime.datetime,
) -> GuardOutcome:
    """Judge one reading and record whether dispatch is refused until when."""
    _require_aware(resets_at, "resets_at")
    _require_aware(now, "now")
    previous = None if rebaseline else _read_state(path)
    baseline = extra_spent if previous is None else previous.extra_spent_baseline
    verdict = judge_reading(percent=percent, extra_spent=extra_spent, baseline=baseline)
    match verdict:
        case Verdict.STOP:
            resume_at = resets_at + RESUME_DELAY
            _write_state(
                path,
                baseline=baseline,
                deny_until=resume_at,
                reason=(
                    f"5-hour usage limit reached ({percent:.1f}%, extra spend "
                    f"{extra_spent:.2f} against a baseline of {baseline:.2f})"
                ),
            )
            return StopOutcome(
                deny_until=resume_at, resume_cron=cron_expression(resume_at)
            )
        case Verdict.NO_DISPATCH:
            hold_until = now + NO_DISPATCH_HOLD
            _write_state(
                path,
                baseline=baseline,
                deny_until=hold_until,
                reason=f"5-hour usage is at {percent:.1f}%, too close to start new agents",
            )
            return NoDispatchOutcome(deny_until=hold_until)
        case Verdict.OK:
            _write_state(
                path,
                baseline=baseline,
                deny_until=None,
                reason=f"5-hour usage is at {percent:.1f}%",
            )
            return OkOutcome()
        case _:
            assert_never(verdict)


def dispatch_denial(path: Path, *, now: datetime.datetime) -> str | None:
    """The reason no agent may start right now, or None when dispatch is open."""
    _require_aware(now, "now")
    try:
        state = _read_state(path)
    except UsageRecordUnreadable as unreadable:
        return f"Agent dispatch refused: {unreadable}; the usage guard rule is {_RULE_FILE}."
    if state is None or state.deny_until is None or now >= state.deny_until:
        return None
    return (
        f"Agent dispatch refused: {state.reason}. Nothing starts before "
        f"{state.deny_until.isoformat()}; the usage guard rule is {_RULE_FILE}."
    )


def _finite_float(value: str) -> float:
    """A number the verdict can be judged by (rejects NaN and infinities)."""
    parsed = float(value)
    if not math.isfinite(parsed):
        raise argparse.ArgumentTypeError(f"{value!r} is not a finite number")
    return parsed


def _upcoming_aware_iso(value: str) -> datetime.datetime:
    """An ISO time that names its zone and has not passed yet."""
    parsed = datetime.datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise argparse.ArgumentTypeError(f"{value!r} has no time zone")
    if parsed <= utc_now():
        raise argparse.ArgumentTypeError(f"{value!r} is already in the past")
    return parsed


def _limit(tasks: Path) -> int:
    try:
        text = tasks.read_text(encoding="utf-8")
    except OSError as error:
        sys.stderr.write(f"{tasks.as_posix()} cannot be read: {error}\n")
        return 2
    heading = _LOG_HEADING.search(text)
    if heading is None:
        sys.stderr.write(f"{tasks.as_posix()} has no '## Log' heading\n")
        return 2
    try:
        verdict = limit_verdict(text[heading.end() :], now=utc_now())
    except ValueError as error:
        sys.stderr.write(f"{tasks.as_posix()}: {error}\n")
        return 2
    sys.stdout.write(f"{verdict}\n")
    return 1 if verdict.startswith(LIMIT_NOT_LIFTED) else 0


def main(argv: list[str]) -> int:
    """`check` records one reading and prints `ok`, `no-dispatch until ...`, or
    `stop ...`; `limit --tasks <tasks.md>` checks 5-hour usage-limit pauses."""
    parser = argparse.ArgumentParser(prog="python3 .agents/scripts/usage_guard.py")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check")
    check.add_argument("--percent", type=_finite_float, required=True)
    check.add_argument("--resets-at", type=_upcoming_aware_iso, required=True)
    check.add_argument("--extra-spent", type=_finite_float, default=0.0)
    check.add_argument("--rebaseline", action="store_true")
    limit = commands.add_parser("limit")
    limit.add_argument("--tasks", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "limit":
        return _limit(args.tasks)
    root = main_checkout_root(Path.cwd())
    if root is None:
        sys.stderr.write("no git checkout found from here; usage record not located\n")
        return 2
    try:
        outcome = record_reading(
            state_path_in(root),
            percent=args.percent,
            resets_at=args.resets_at,
            extra_spent=args.extra_spent,
            rebaseline=args.rebaseline,
            now=utc_now(),
        )
    except UsageRecordUnreadable as unreadable:
        sys.stderr.write(f"{unreadable}\n")
        return 2
    match outcome:
        case StopOutcome(deny_until=resume_at, resume_cron=resume_cron):
            resume_local = resume_at.astimezone().isoformat(timespec="minutes")
            sys.stdout.write(
                f"stop resume-at={resume_local} resume-cron='{resume_cron}'\n"
            )
        case NoDispatchOutcome(deny_until=hold_until):
            sys.stdout.write(f"no-dispatch until {hold_until.isoformat()}\n")
        case OkOutcome():
            sys.stdout.write("ok\n")
        case _:
            assert_never(outcome)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
