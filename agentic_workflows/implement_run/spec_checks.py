"""Each acceptance criterion's check, read from the spec's one-line
`- **AC-nnn:** Given ... Check: ...` bullets."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath

from agentic_workflows.implement_run.groups.models import CheckSpec

_CRITERION = re.compile(r"^\s*- \*\*(AC-\d+):\*\*(.*)$")
_COMMAND = re.compile(r"`([^`]+)`")
_ID = re.compile(r"(?:\b([a-z]):)?AC-(\d+)(?:\.\.(\d+))?")


def repo_path(word: str, label: str) -> str:
    """The one repo-relative POSIX form of a path a spec or task cell names."""
    posix = PurePosixPath(word)
    if posix.is_absolute():
        raise ValueError(f"{label} path '{word}' is absolute; use a repo-relative path")
    if ".." in posix.parts:
        raise ValueError(f"{label} path '{word}' holds '..'; use a repo-relative path")
    return posix.as_posix()


def _looks_like_test_file_token(word: str) -> bool:
    if not word or word.startswith("-"):
        return False
    base = word.partition("::")[0]
    if not base or "://" in base or base.startswith("/"):
        return False
    posix = PurePosixPath(base)
    if not posix.suffix:
        return False
    parts = posix.parts
    if parts and parts[0] in {"tests", "test"}:
        return True
    if "__tests__" in parts:
        return True
    name = posix.name
    return name.startswith("test_") or any(
        marker in name for marker in ("_test.", ".test.", ".spec.")
    )


@dataclass(frozen=True)
class Check:
    criterion: str
    commands: tuple[str, ...]
    keep_passing: bool = False

    @property
    def manual(self) -> bool:
        return not self.commands

    @property
    def test_files(self) -> set[str]:
        """The repo-relative test file paths a fail-first check runs."""
        if self.keep_passing:
            return set()
        return {
            repo_path(word.partition("::")[0], f"{self.criterion}'s check")
            for command in self.commands
            for word in command.split()
            if _looks_like_test_file_token(word)
        }


def check_specs(check: Check, owner: str) -> tuple[CheckSpec, ...]:
    """Keep execution and receipt comparison on the same command contract."""
    population: list[CheckSpec] = []
    for index, command in enumerate(check.commands):
        bang, _, body = command.strip().partition(" ")
        argv = ("!", "bash", "-c", body) if bang == "!" else ("bash", "-c", command)
        population.append(
            CheckSpec(
                check_id=f"acceptance:{check.criterion}:{index}",
                command=argv,
                paths=tuple(Path(path) for path in sorted(check.test_files)),
                owner=owner,
            )
        )
    return tuple(population)


def criterion_lines(spec_text: str) -> dict[str, str]:
    """Each `- **AC-nnn:**` bullet's text after the id, by id."""
    found: dict[str, str] = {}
    for line in spec_text.splitlines():
        match = _CRITERION.match(line)
        if match is not None:
            found[match.group(1)] = match.group(2)
    return found


def criterion_ids(cell: str) -> list[str]:
    """The alias-qualified criteria an Acceptance cell names."""
    ids: list[str] = []
    for match in _ID.finditer(cell):
        alias, first, last = match.groups()
        if alias is None:
            raise ValueError(
                f"'{match.group()}' has no spec alias; write it as a:{match.group()}"
            )
        if cell.startswith("..", match.end()) or int(last or first) < int(first):
            raise ValueError(
                f"'{cell}' has a range that is not one alias's a:AC-078..081 "
                "with the end at or above the start"
            )
        ids.extend(
            f"{alias}:AC-{number:0{len(first)}d}"
            for number in range(int(first), int(last or first) + 1)
        )
    return list(dict.fromkeys(ids))


def _spec_checks(spec_text: str) -> dict[str, Check]:
    found: dict[str, Check] = {}
    for line in spec_text.splitlines():
        match = _CRITERION.match(line)
        if match is None or "Check:" not in match.group(2):
            continue
        criterion = match.group(1)
        text = match.group(2).split("Check:", 1)[1].strip()
        commands = () if text.startswith("manual") else tuple(_COMMAND.findall(text))
        if not commands and not text.startswith("manual"):
            raise ValueError(f"{criterion}'s check names no command and is not manual")
        found[criterion] = Check(
            criterion=criterion,
            commands=commands,
            keep_passing=text.startswith("keep-passing"),
        )
    return found


def read_all_checks(specs: dict[str, str]) -> dict[str, Check]:
    return {
        f"{alias}:{criterion}": replace(check, criterion=f"{alias}:{criterion}")
        for alias, text in specs.items()
        for criterion, check in _spec_checks(text).items()
    }


def read_checks(specs: dict[str, str], ids: list[str]) -> list[Check]:
    found = {alias: _spec_checks(text) for alias, text in specs.items()}
    checks: list[Check] = []
    for qualified in ids:
        alias, _, criterion = qualified.partition(":")
        if alias not in found:
            raise ValueError(f"{qualified}: no spec has the alias '{alias}'")
        if criterion not in found[alias]:
            raise ValueError(f"{qualified}: spec {alias} has no check line for it")
        checks.append(replace(found[alias][criterion], criterion=qualified))
    return checks
