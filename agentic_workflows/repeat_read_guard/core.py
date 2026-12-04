"""What every host shares: a read's line span, the reads still held, and the block decision."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

BLOCK_MARKER = "Blocked repeat read:"
"""Starts every block message; a blocked call's result is found by it in the transcript."""


def parse_timestamp(value: object) -> datetime | None:
    """Parse an ISO-8601 timestamp string into a timezone-aware datetime, or None."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed


@dataclass(frozen=True)
class Span:
    """One read call's file and its inclusive 1-based line range."""

    path: Path
    first: int
    last: int

    def covers(self, other: Span) -> bool:
        return (
            self.path == other.path
            and self.first <= other.first
            and other.last <= self.last
        )


@dataclass(frozen=True)
class HeldRead:
    span: Span
    returned_at: datetime


@dataclass
class ReadHistory:
    """Reads still held in context, and spans whose latest attempt this guard blocked."""

    held: list[HeldRead] = field(default_factory=list)
    just_blocked: set[Span] = field(default_factory=set)

    def forget_all(self) -> None:
        """A compaction replaced the agent's context, so nothing read before it is held."""
        self.held.clear()
        self.just_blocked.clear()

    def record_blocked(self, span: Span) -> None:
        self.just_blocked.add(span)

    def record_returned(self, span: Span, returned_at: datetime | None) -> None:
        """A read went through; without a time it cannot prove the text is current, so it is not held."""
        self.just_blocked.discard(span)
        if returned_at is not None:
            self.held.append(HeldRead(span, returned_at))


def block_message(wanted: Span, history: ReadHistory) -> str | None:
    """The message that blocks a read of `wanted`, or None to let it through."""
    if wanted in history.just_blocked:
        return None
    line_count = len(wanted.path.read_bytes().splitlines())
    wanted = Span(
        wanted.path, wanted.first, min(wanted.last, max(line_count, wanted.first))
    )
    modified_at = datetime.fromtimestamp(wanted.path.stat().st_mtime, tz=UTC)
    if not any(
        read.span.covers(wanted) and read.returned_at >= modified_at
        for read in history.held
    ):
        return None
    return (
        f"{BLOCK_MARKER} lines {wanted.first}-{wanted.last} of `{wanted.path.name}` are already in your "
        "context from an earlier read, and the file has not changed since. Use the text you already have: "
        "every repeat read is re-sent on each of your later steps. Do not print the same lines through the "
        "shell instead. Only if that earlier text is no longer in your context, repeat this exact call once "
        "and it will go through."
    )
