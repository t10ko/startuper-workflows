"""The carried-findings ledger's shapes: one note per finding a build run
could not fix, under `LEDGER_DIR`, named by its id."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from pathlib import Path

LEDGER_DIR = Path("docs/decision-notes/carried")
NOTE_ID_PATTERN = r"^[a-z0-9]+(?:-{1,2}[a-z0-9]+)*$"
_NOTE_ID_RE = re.compile(NOTE_ID_PATTERN)


class LedgerError(Exception):
    """A ledger note that cannot be read; the message names its file."""


class CarriedKind(StrEnum):
    """A defect is fixed by whichever run picks it up; a decision waits for
    the owner to choose a behavior before anyone fixes it."""

    DEFECT = "defect"
    DECISION = "decision"


@dataclass(frozen=True)
class CarriedNote:
    id: str
    recorded_on: date
    kind: CarriedKind
    related_files: tuple[str, ...]
    where: str
    found_by: str
    title: str

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not _NOTE_ID_RE.fullmatch(self.id):
            raise ValueError(f"invalid carried note id: {self.id!r}")
        if not isinstance(self.recorded_on, date):
            raise ValueError(f"recorded_on must be a date, got {self.recorded_on!r}")
        if not isinstance(self.kind, CarriedKind):
            raise ValueError(f"kind must be a CarriedKind, got {self.kind!r}")
        if not self.related_files or not all(
            isinstance(f, str) and f for f in self.related_files
        ):
            raise ValueError("related_files must contain at least one non-empty path")
        for label, value in (
            ("where", self.where),
            ("found_by", self.found_by),
            ("title", self.title),
        ):
            if not isinstance(value, str) or not value:
                raise ValueError(f"{label} must be a non-empty string")
