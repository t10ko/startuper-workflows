"""Mechanical enforcement of `code-review-fix-loop`'s one-round cap.

The skill once carried `--max-iterations` (default 5) and stated plainly
that a run stopping on the cap has NOT earned the "clean" claim. Measured
over seven days in its origin repo, the cap did not hold: 64 iterations
across 6 sessions, a mean of 10.7, four sessions past 5, and only three of
six reaching a clean exit. The owner lowered the default to 3 on 2026-09-26,
and on 2026-10-08 to a single review round: the loop reviews once, fixes,
checks, and carries whatever is left instead of reviewing again.

Prose in a markdown file is not enforcement. Of the hook events available,
only `PreToolUse` can refuse a call -- `SubagentStart` is context-only by
contract and cannot decline a spawn. So the cap is applied where the
dispatch itself happens.

`decide_dispatch` and `decide_fixer_redispatch` are pure, so the rules are
testable without a filesystem. The `limit_review_loop_iterations` hook reads
and writes the ledger around them with `load_ledger` and `store_ledger`.

A run is one invocation of the skill, and the count resets only when the
skill says so. Nothing in the dispatch payload marks an invocation boundary,
and elapsed time cannot stand in for one: a fix phase was measured on
2026-10-03 at about 72 minutes between two rounds of one run, so any idle
window either hands a long run a fresh budget or refuses a genuine second
invocation. The skill's Step 1 therefore runs
`python3 -m agentic_workflows.review_loop_iterations clear` (`main` below),
which forgets the session's ledger so its next `code-reviewer` dispatch
counts as round 1.

The same ledger also carries the fixer redispatch cap for the review-fix
phase: at most two fresh fixers per review-fix batch per run. There the
enforcement seam is the orchestrator's redispatch decision, not a hook.

Known limits, stated rather than discovered later:

- An invocation that skips Step 1's clear keeps its session's count and is
  refused its round, because nothing else resets it. The clear names the
  session by `CLAUDE_CODE_SESSION_ID`, the id Claude Code also hands the
  hook as `session_id`; a host that exports no such variable cannot run it.
- The clear is itself a way past the cap. The skill confines it to Step 1,
  and the denial below names no remedy so a refusal is not read as an
  invitation to clear and dispatch again.
- Counting one agent type is evadable: a coordinator that stopped
  dispatching the marker while continuing other dimensions would not be
  counted. Counting rewrites of the diff snapshot would be exact, but that
  file is written through a shell redirect no file-write matcher observes.
- This bounds the round COUNT to one. Findings the single round leaves
  unfixed are carried as ledger notes rather than chased by a second review,
  so a run never claims a confirming clean pass it did not perform.
"""

from __future__ import annotations

import datetime
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agentic_workflows.file_io import write_text_atomic
from agentic_workflows.git_checkout_resolution import main_checkout_root

# One review round per run: lowered from 5 to 3 by the owner on 2026-09-26,
# then to 1 on 2026-10-08. One dispatch of the always-on first dimension
# marks one round, so a second `code-reviewer` dispatch inside one run is
# refused.
MAX_ITERATIONS = 1

ITERATION_MARKER_AGENT = "code-reviewer"

# Every session's ledger, relative to the main checkout. The hook runs from
# the main checkout's copy, while the skill's clear command may run from any
# worktree and finds the main checkout itself, so both name the file from
# here and a clear can never land in a different file than the one the hook
# counts in.
LEDGER_FILE = Path("logs/review_loop_iterations.json")

# The variable Claude Code exports to a session's shell with the id it also
# hands the hook as `session_id`: the key the hook's ledger entry lives
# under.
SESSION_ID_ENV = "CLAUDE_CODE_SESSION_ID"

# A BLOCKED review-fix batch is re-dispatched as a fresh fixer, but a third
# BLOCKED escalates to the human or carries the batch's remaining findings
# as ledger notes -- a fourth fixer is never dispatched.
MAX_FIXER_REDISPATCHES = 2

_DENIAL = (
    f"code-review-fix-loop runs {MAX_ITERATIONS} review round per run, and this "
    f"run has already dispatched it. Do not dispatch another review round. "
    f"Write the Report now: list every finding still outstanding and carry "
    f"each one as a ledger note. Never call the change 'clean' beyond what "
    f"the one round and the final checks actually showed."
)


def _require_aware(value: datetime.datetime, name: str) -> datetime.datetime:
    """AwareDatetime semantics: a naive timestamp is rejected at load."""
    if not isinstance(value, datetime.datetime) or value.tzinfo is None:
        raise ValueError(f"{name} must be a timezone-aware datetime")
    return value


@dataclass(frozen=True)
class ReviewLoopLedger:
    """How many rounds this session has run, and when the last one was.

    `last_dispatch_at` is an audit stamp for whoever reads the ledger file:
    the marker agent alone advances it, and no decision reads it, so elapsed
    time never changes a count. It is typed aware so a tampered naive
    timestamp is rejected at load by the usual `ValueError` path; corrupt
    ledger degrades loudly, not silently.
    """

    iterations: int
    last_dispatch_at: datetime.datetime
    # Fresh-fixer redispatches per review-fix batch within the current run.
    # Keys are the string form of the integer `FixBatch.batch_id`
    # -- JSON object keys must be strings -- and the validator below rejects
    # any key that is not that exact form, so no hand-edited second spelling
    # of one batch can load and grant it a second budget. Counts are
    # non-negative: a negative value fails validation at load rather than
    # granting extra budget. They go with the ledger when the skill's clear
    # starts a fresh run.
    fixer_redispatches: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.iterations, int) or isinstance(
            self.iterations, bool
        ):
            raise ValueError("iterations must be an integer")
        if self.iterations < 0:
            raise ValueError("iterations must be >= 0")
        _require_aware(self.last_dispatch_at, "last_dispatch_at")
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
            if not isinstance(count, int) or isinstance(count, bool) or count < 0:
                raise ValueError(
                    f"fixer_redispatches[{key!r}] must be a non-negative integer"
                )

    def to_dict(self) -> dict[str, Any]:
        return {
            "iterations": self.iterations,
            "last_dispatch_at": self.last_dispatch_at.isoformat(),
            "fixer_redispatches": dict(self.fixer_redispatches),
        }

    @classmethod
    def from_payload(cls, payload: object) -> ReviewLoopLedger:
        """Validate one decoded ledger JSON object (extra keys forbidden)."""
        if not isinstance(payload, dict):
            raise ValueError("ledger must be a JSON object")
        allowed = {"iterations", "last_dispatch_at", "fixer_redispatches"}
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
    """Allow or refuse one agent dispatch, and return the ledger to store.

    Everything that is not the iteration marker passes through untouched:
    each round dispatches several dimensions, and counting them all
    would divide the budget by however many happened to fire.

    `now` only stamps the ledger: however long ago the previous round was,
    the count carries on. Only `clear_session_ledger` starts a fresh run.
    """
    _require_aware(now, "now")
    if agent_type != ITERATION_MARKER_AGENT:
        keep = ledger or ReviewLoopLedger(iterations=0, last_dispatch_at=now)
        return DispatchDecision(allowed=True, ledger=keep)

    if ledger is None:
        # A session's first round, or the first after the skill cleared its
        # ledger. With one round per run a fresh ledger is the only place a
        # fresh redispatch budget comes from: batch ids restart at 1 in every
        # run, so carrying the counts would charge a later run for an
        # earlier run's blocked batches.
        return DispatchDecision(
            allowed=True,
            ledger=ReviewLoopLedger(iterations=1, last_dispatch_at=now),
        )

    if ledger.iterations >= MAX_ITERATIONS:
        # Deliberately does NOT advance the count: a retried dispatch would
        # otherwise report a runaway round number that never ran.
        return DispatchDecision(allowed=False, ledger=ledger, reason=_DENIAL)

    # Reached only from a ledger a non-marker dispatch opened (0 rounds).
    return DispatchDecision(
        allowed=True,
        ledger=ReviewLoopLedger(iterations=ledger.iterations + 1, last_dispatch_at=now),
    )


def decide_fixer_redispatch(
    ledger: ReviewLoopLedger,
    batch_id: int,
) -> DispatchDecision:
    """Allow or refuse one fresh fixer on a BLOCKED review-fix batch.

    At most `MAX_FIXER_REDISPATCHES` per batch per round; a third BLOCKED
    escalates to the human or carries the batch's remaining findings as
    ledger notes instead. Mirrors `decide_dispatch`: a
    refusal does not advance the count, and the returned ledger is the
    caller's to persist around the redispatch.

    `batch_id` is the integer `FixBatch.batch_id` itself. Taking `int` (not
    `str`) makes the canonical ledger key a one-place normalization below:
    the string form exists only because JSON object keys must be strings,
    and a divergent spelling like `f"batch-{id}"` is unreachable at the
    signature, so one batch cannot silently hold two budgets.
    """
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
        # The round count and its audit stamp belong to the marker agent
        # alone.
        ledger=ReviewLoopLedger(
            iterations=ledger.iterations,
            last_dispatch_at=ledger.last_dispatch_at,
            fixer_redispatches={**ledger.fixer_redispatches, key: used + 1},
        ),
    )


@dataclass(frozen=True)
class _LedgerFile:
    """Every session's ledger in one file, keyed by session id.

    Sessions never share a budget: two review loops running side by side are
    ordinary, and one exhausting the other's allowance would deny a run that
    had not iterated at all.
    """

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
    """Every ledger on disk, or an empty one.

    An absent file reads as empty. This runs as a hook on a live session: a
    bookkeeping file that lost a race must not take the session down with it.
    An EXISTING but unparsable ledger also reads as empty so the hook stays
    alive, but loudly: a stderr signal (the channel this hook already uses
    for denials) names the file and the reason, because read silently as
    empty, the next dispatch would reset the iteration count and restore the
    redispatch budget without a trace. Counting restarting from empty is the
    honest behavior once the signal is seen; the tampered budget itself is
    never honored.
    """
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


def load_ledger(path: Path, session_id: str) -> ReviewLoopLedger | None:
    """This session's ledger, or None when it has no recorded iterations."""
    return _read_file(path).sessions.get(session_id)


def ledger_path_in(checkout_root: Path) -> Path:
    """The ledger file under a main checkout: the one place its location is composed."""
    return checkout_root / LEDGER_FILE


def store_ledger(path: Path, session_id: str, ledger: ReviewLoopLedger) -> None:
    """Record this session's ledger, preserving every other session's.

    Written atomically (sibling temp file + replace): a torn ledger here
    would self-inflict `_read_file`'s corrupt-ledger path on every later
    dispatch in this session.
    """
    merged = _read_file(path).sessions.copy()
    merged[session_id] = ledger
    write_text_atomic(path, json.dumps(_LedgerFile(sessions=merged).to_dict()))


def clear_session_ledger(path: Path, session_id: str) -> bool:
    """Forget this session's ledger, so its next marker dispatch is round 1.

    Every other session's ledger stays: sessions never share a budget, and one
    session starting a run must not hand another a fresh allowance. A session
    with no ledger leaves the file untouched and answers ``False``, so the
    caller can say that nothing was cleared rather than report a clear.
    """
    remaining = _read_file(path).sessions.copy()
    if remaining.pop(session_id, None) is None:
        return False
    write_text_atomic(path, json.dumps(_LedgerFile(sessions=remaining).to_dict()))
    return True


def main(argv: list[str]) -> int:
    """The skill's Step 1 command: `clear` resets this session's round count.

    Exits 2, naming the reason on stderr, when it cannot tell whose ledger to
    clear or where the ledgers live. It never guesses a session, so it never
    clears another session's count. A session with no entry is not a failure --
    a first invocation has none -- so it exits 0, but says which session and
    which file it looked in instead of reporting a clear.
    """
    if argv != ["clear"]:
        sys.stderr.write(
            "usage: python3 -m agentic_workflows.review_loop_iterations clear\n"
        )
        return 2
    session_id = os.environ.get(SESSION_ID_ENV)
    if not session_id:
        sys.stderr.write(f"{SESSION_ID_ENV} is not set; no session ledger to clear\n")
        return 2
    root = main_checkout_root(Path.cwd())
    if root is None:
        sys.stderr.write("no git checkout found from here; ledger file not located\n")
        return 2
    path = ledger_path_in(root)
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
