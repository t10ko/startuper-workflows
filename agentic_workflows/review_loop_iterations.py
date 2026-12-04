"""Mechanical enforcement of `code-review-fix-loop`'s one-round cap.

`decide_dispatch` and `decide_fixer_redispatch` are pure, so the rules are
testable without a filesystem. The `limit_review_loop_iterations` hook reads
and writes the ledger around them with `load_ledger` and `store_ledger`.

A run is one invocation of the skill, and the count resets only when the skill
says so via `python3 .agents/scripts/review_loop_iterations.py clear` (or
`python3 -m agentic_workflows.review_loop_iterations clear`).

A round closes only when every dispatched lens has reported. A lens lost to a
provider usage limit is re-dispatched after the limit lifts under a grant the
lead takes with `grant --report <path>` (refused when that report exists); the
hook admits a marker dispatch that holds an unused grant. A grant is spent by
`spend`, when the re-dispatched lens reports or ends on an error other than a
usage limit, never at dispatch, so a second limit costs no grant. At most
`MAX_LENS_GRANTS` are spent; past them the round ends `review incomplete`.

The same ledger also carries the fixer redispatch cap for the review-fix phase:
at most two fresh fixers per review-fix batch per run.
"""

from __future__ import annotations

import datetime
import json
import os
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from agentic_workflows.file_io import write_text_atomic
from agentic_workflows.git_checkout_resolution import main_checkout_root

# One review round per run. One dispatch of the always-on first dimension marks
# one round, so a second `code-reviewer` dispatch inside one run is refused.
MAX_ITERATIONS = 1

ITERATION_MARKER_AGENT = "code-reviewer"

# Every session's ledger, relative to the main checkout.
LEDGER_FILE = Path("logs/review_loop_iterations.json")

# The variable Claude Code exports to a session's shell with the id it also
# hands the hook as `session_id`: the key the hook's ledger entry lives under.
SESSION_ID_ENV = "CLAUDE_CODE_SESSION_ID"

# A BLOCKED review-fix batch is re-dispatched as a fresh fixer, but a third
# BLOCKED escalates to the human or carries the batch's remaining findings as
# ledger notes -- a fourth fixer is never dispatched.
MAX_FIXER_REDISPATCHES = 2

# A lens lost to a usage limit is re-dispatched under a grant, at most this
# many spent per lens, mirroring the fixer redispatch cap.
MAX_LENS_GRANTS = 2

_GRANT_COMMAND = (
    "python3 .agents/scripts/review_loop_iterations.py grant --report "
    "<the lens's report path>"
)

_DENIAL = (
    f"code-review-fix-loop runs {MAX_ITERATIONS} review round per run, and this "
    f"run has already dispatched it. Do not dispatch another review round. "
    f"A lens lost to a provider usage limit is the same round: after the limit "
    f"lifts, run `{_GRANT_COMMAND}`, then re-dispatch that lens. "
    f"Otherwise write the Report now: list every finding still outstanding and "
    f"carry each one as a ledger note. Never call the change 'clean' beyond "
    f"what the one round and the final checks actually showed."
)

_INCOMPLETE = (
    f"review incomplete: this lens has spent its {MAX_LENS_GRANTS} grants "
    f"(`{_GRANT_COMMAND}` grants at most {MAX_LENS_GRANTS} per lens), so it is "
    f"not dispatched again. End the round as `review incomplete` naming the "
    f"lens; landing waits for the owner, who either lands with the gap named in "
    f"the pull request or does not land."
)


def _require_aware(value: datetime.datetime, name: str) -> datetime.datetime:
    """AwareDatetime semantics: a naive timestamp is rejected at load."""
    if not isinstance(value, datetime.datetime) or value.tzinfo is None:
        raise ValueError(f"{name} must be a timezone-aware datetime")
    return value


def _require_non_negative_int(value: object, name: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


@dataclass(frozen=True)
class ReviewLoopLedger:
    """How many rounds this session has run, and when the last one was."""

    iterations: int
    last_dispatch_at: datetime.datetime
    fixer_redispatches: dict[str, int] = field(default_factory=dict)
    lens_grants: int = 0
    lens_grants_spent: int = 0

    def __post_init__(self) -> None:
        _require_non_negative_int(self.iterations, "iterations")
        _require_aware(self.last_dispatch_at, "last_dispatch_at")
        _require_non_negative_int(self.lens_grants, "lens_grants")
        _require_non_negative_int(self.lens_grants_spent, "lens_grants_spent")
        if self.lens_grants_spent > self.lens_grants:
            raise ValueError(
                f"lens_grants_spent {self.lens_grants_spent} exceeds lens_grants "
                f"{self.lens_grants}: a grant is spent only after it is taken"
            )
        mismatched = [
            key
            for key in self.fixer_redispatches
            if not isinstance(key, str)
            or not key.isdecimal()
            or str(int(key)) != key
        ]
        if mismatched:
            raise ValueError(
                f"fixer_redispatches keys {mismatched} are not the canonical "
                f"string form of their integer batch ids, the one form "
                f"`str(batch_id)` produces; a hand-edited spelling must fail "
                f"at load rather than silently unbind a batch's redispatch "
                f"budget."
            )
        for key, count in self.fixer_redispatches.items():
            _require_non_negative_int(count, f"fixer_redispatches[{key!r}]")

    def to_dict(self) -> dict[str, Any]:
        return {
            "iterations": self.iterations,
            "last_dispatch_at": self.last_dispatch_at.isoformat(),
            "fixer_redispatches": dict(self.fixer_redispatches),
            "lens_grants": self.lens_grants,
            "lens_grants_spent": self.lens_grants_spent,
        }

    @classmethod
    def from_payload(cls, payload: object) -> ReviewLoopLedger:
        """Validate one decoded ledger JSON object (extra keys forbidden)."""
        if not isinstance(payload, dict):
            raise ValueError("ledger must be a JSON object")
        allowed = {
            "iterations",
            "last_dispatch_at",
            "fixer_redispatches",
            "lens_grants",
            "lens_grants_spent",
        }
        unknown = set(payload) - allowed
        if unknown:
            raise ValueError(f"unknown ledger fields: {sorted(unknown)}")
        missing = {"iterations", "last_dispatch_at"} - set(payload)
        if missing:
            raise ValueError(f"missing ledger fields: {sorted(missing)}")
        redispatches = payload.get("fixer_redispatches", {})
        if not isinstance(redispatches, dict):
            raise ValueError("fixer_redispatches must be a JSON object")
        raw_at = payload["last_dispatch_at"]
        if not isinstance(raw_at, str):
            raise ValueError("last_dispatch_at must be an ISO datetime string")
        return cls(
            iterations=payload["iterations"],
            last_dispatch_at=datetime.datetime.fromisoformat(raw_at),
            fixer_redispatches=dict(redispatches),
            lens_grants=payload.get("lens_grants", 0),
            lens_grants_spent=payload.get("lens_grants_spent", 0),
        )


@dataclass(frozen=True)
class DispatchDecision:
    """Whether this dispatch proceeds, and the ledger to persist either way."""

    allowed: bool
    ledger: ReviewLoopLedger
    reason: str = ""


def decide_dispatch(
    ledger: ReviewLoopLedger | None,
    agent_type: str,
    *,
    now: datetime.datetime,
) -> DispatchDecision:
    """Allow or refuse one agent dispatch, and return the ledger to store."""
    _require_aware(now, "now")
    if agent_type != ITERATION_MARKER_AGENT:
        keep = ledger or ReviewLoopLedger(iterations=0, last_dispatch_at=now)
        return DispatchDecision(allowed=True, ledger=keep)

    if ledger is None:
        return DispatchDecision(
            allowed=True,
            ledger=ReviewLoopLedger(iterations=1, last_dispatch_at=now),
        )

    if ledger.iterations >= MAX_ITERATIONS:
        if ledger.lens_grants > ledger.lens_grants_spent:
            return DispatchDecision(allowed=True, ledger=ledger)
        if ledger.lens_grants_spent >= MAX_LENS_GRANTS:
            return DispatchDecision(allowed=False, ledger=ledger, reason=_INCOMPLETE)
        return DispatchDecision(allowed=False, ledger=ledger, reason=_DENIAL)

    return DispatchDecision(
        allowed=True,
        ledger=ReviewLoopLedger(iterations=ledger.iterations + 1, last_dispatch_at=now),
    )


def decide_fixer_redispatch(
    ledger: ReviewLoopLedger,
    batch_id: int,
) -> DispatchDecision:
    """Allow or refuse one fresh fixer on a BLOCKED review-fix batch."""
    key = str(batch_id)
    used = ledger.fixer_redispatches.get(key, 0)
    if used >= MAX_FIXER_REDISPATCHES:
        return DispatchDecision(
            allowed=False,
            ledger=ledger,
            reason=(
                f"batch {batch_id} has already had {MAX_FIXER_REDISPATCHES} "
                f"fresh-fixer redispatches this round. Do not dispatch a "
                f"fourth fixer: escalate the blocker to the human, or carry "
                f"the batch's remaining findings as ledger notes."
            ),
        )
    return DispatchDecision(
        allowed=True,
        ledger=replace(
            ledger,
            fixer_redispatches={**ledger.fixer_redispatches, key: used + 1},
        ),
    )


class GrantRefused(Exception):
    """A lens grant cannot be taken or spent; the message says why."""


def grant_lens(ledger: ReviewLoopLedger, *, report_exists: bool) -> ReviewLoopLedger:
    """Take one grant to re-dispatch the lens lost to a usage limit. Refused
    when its report exists (it reported) or when `MAX_LENS_GRANTS` are already
    spent; an unused grant is not doubled, since a second limit costs none."""
    if report_exists:
        raise GrantRefused("the lens's report exists, so the lens reported")
    if ledger.lens_grants_spent >= MAX_LENS_GRANTS:
        raise GrantRefused(_INCOMPLETE)
    if ledger.lens_grants > ledger.lens_grants_spent:
        return ledger
    return replace(ledger, lens_grants=ledger.lens_grants + 1)


def spend_lens_grant(ledger: ReviewLoopLedger) -> ReviewLoopLedger:
    """Spend the unused grant: the re-dispatched lens reported or ended on an
    error other than a usage limit."""
    if ledger.lens_grants <= ledger.lens_grants_spent:
        raise GrantRefused("no unused grant to spend")
    return replace(ledger, lens_grants_spent=ledger.lens_grants_spent + 1)


@dataclass(frozen=True)
class _LedgerFile:
    """Every session's ledger in one file, keyed by session id."""

    sessions: dict[str, ReviewLoopLedger] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "sessions": {
                session_id: ledger.to_dict()
                for session_id, ledger in self.sessions.items()
            }
        }

    @classmethod
    def from_payload(cls, payload: object) -> _LedgerFile:
        if not isinstance(payload, dict):
            raise ValueError("ledger file must be a JSON object")
        unknown = set(payload) - {"sessions"}
        if unknown:
            raise ValueError(f"unknown ledger-file fields: {sorted(unknown)}")
        raw_sessions = payload.get("sessions", {})
        if not isinstance(raw_sessions, dict):
            raise ValueError("sessions must be a JSON object")
        return cls(
            sessions={
                session_id: ReviewLoopLedger.from_payload(raw)
                for session_id, raw in raw_sessions.items()
            }
        )


def _read_file(path: Path) -> _LedgerFile:
    """Every ledger on disk, or an empty one."""
    if not path.is_file():
        return _LedgerFile()
    try:
        return _LedgerFile.from_payload(
            json.loads(path.read_text(encoding="utf-8"))
        )
    except (OSError, UnicodeDecodeError, ValueError) as error:
        sys.stderr.write(
            f"review-loop iteration ledger at {path.as_posix()} is unreadable or "
            f"unparsable ({error}); it reads as empty for this dispatch, so "
            f"iteration counting restarts and the recorded budget is not honored.\n"
        )
        return _LedgerFile()


def ledger_path_in(checkout_root: Path) -> Path:
    """The ledger file under a main checkout: the one place its location is composed."""
    return checkout_root / LEDGER_FILE


def load_ledger(path: Path, session_id: str) -> ReviewLoopLedger | None:
    """This session's ledger, or None when it has no recorded iterations."""
    return _read_file(path).sessions.get(session_id)


def store_ledger(path: Path, session_id: str, ledger: ReviewLoopLedger) -> None:
    """Record this session's ledger, preserving every other session's."""
    merged = _read_file(path).sessions.copy()
    merged[session_id] = ledger
    write_text_atomic(path, json.dumps(_LedgerFile(sessions=merged).to_dict()))


def clear_session_ledger(path: Path, session_id: str) -> bool:
    """Forget this session's ledger, so its next marker dispatch is round 1."""
    remaining = _read_file(path).sessions.copy()
    if remaining.pop(session_id, None) is None:
        return False
    write_text_atomic(path, json.dumps(_LedgerFile(sessions=remaining).to_dict()))
    return True


def _grant(path: Path, session_id: str, report: Path, *, spend: bool) -> int:
    ledger = load_ledger(path, session_id)
    if ledger is None:
        sys.stderr.write(
            f"no review round is recorded for session {session_id} in "
            f"{path.as_posix()}; there is no lens to grant\n"
        )
        return 2
    report = report.resolve()
    if not spend and not report.parent.is_dir():
        sys.stderr.write(
            f"{report.as_posix()}: its folder does not exist, so a missing "
            "report cannot be told from a mistyped path; no grant taken\n"
        )
        return 2
    try:
        updated = (
            spend_lens_grant(ledger)
            if spend
            else grant_lens(ledger, report_exists=report.is_file())
        )
    except GrantRefused as refusal:
        sys.stderr.write(f"{refusal}\n")
        return 2
    store_ledger(path, session_id, updated)
    sys.stdout.write(
        f"lens grants for session {session_id}: {updated.lens_grants} taken, "
        f"{updated.lens_grants_spent} spent, cap {MAX_LENS_GRANTS}"
        f"{'' if spend else f'; report not found at {report.as_posix()}'}\n"
    )
    return 0


def main(argv: list[str]) -> int:
    """The skill's commands on this session's ledger: `clear` resets its round
    count; `grant --report <path>` takes a grant to re-dispatch a lost lens
    (refused when the report exists or the cap is spent); `spend` spends it."""
    usage = (
        "usage: python3 .agents/scripts/review_loop_iterations.py "
        "clear | grant --report <path> | spend\n"
    )
    report = Path()
    match argv:
        case ["clear"] | ["spend"]:
            pass
        case ["grant", "--report", target]:
            report = Path(target)
        case _:
            sys.stderr.write(usage)
            return 2
    session_id = os.environ.get(SESSION_ID_ENV)
    if not session_id:
        sys.stderr.write(f"{SESSION_ID_ENV} is not set; no session ledger to change\n")
        return 2
    root = main_checkout_root(Path.cwd())
    if root is None:
        sys.stderr.write("no git checkout found from here; ledger file not located\n")
        return 2
    path = ledger_path_in(root)
    if argv[0] != "clear":
        return _grant(path, session_id, report, spend=argv[0] == "spend")
    if clear_session_ledger(path, session_id):
        sys.stdout.write(f"review-loop round count cleared for session {session_id}\n")
    else:
        sys.stdout.write(
            f"no review-loop ledger entry for session {session_id} in "
            f"{path.as_posix()}; nothing was reset\n"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
