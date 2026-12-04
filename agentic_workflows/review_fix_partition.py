"""File-partitioned batching for the review-fix loop's parallel fix phase.

Findings are split into file-disjoint batches sized by the active sizing
profile (`agentic_workflows/sizing_profile.py`) so parallel fixers never edit
the same file, under-floor partitions join their nearest folder neighbour, and
no merge crosses the band's ceiling while a legal one exists.

This module owns only that grouping decision and holds no I/O, so the rule is
testable without a filesystem. N and the sizing profile arrive as plain
arguments — the calling loop owns the config read; nothing here ever reads
`.agents/config.toml`.
"""

from __future__ import annotations

import posixpath
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from agentic_workflows.sizing_profile import SizingProfile, limits

FindingSeverity = Literal["critical", "important", "minor"]

# Critical -> Important -> Minor, the loop's canonical severity order;
# it decides batch order and merge order alike.
_SEVERITY_RANK: dict[FindingSeverity, int] = {
    "critical": 0,
    "important": 1,
    "minor": 2,
}


@dataclass(frozen=True)
class ReviewFinding:
    """One confirmed loop finding, reduced to what batching needs to know.

    A finding that touches no file cannot be partitioned, so an empty file set
    is rejected at the boundary. `forecast_lines` must be >= 1.
    """

    finding_id: str
    severity: FindingSeverity
    files: frozenset[Path]
    forecast_lines: int

    def __post_init__(self) -> None:
        if not self.finding_id:
            raise ValueError("finding_id must be a non-empty string")
        if self.severity not in _SEVERITY_RANK:
            raise ValueError(
                f"severity must be one of {sorted(_SEVERITY_RANK)}, "
                f"got {self.severity!r}"
            )
        if len(self.files) < 1:
            raise ValueError("files must contain at least one path")
        if (
            not isinstance(self.forecast_lines, int)
            or isinstance(self.forecast_lines, bool)
            or self.forecast_lines < 1
        ):
            raise ValueError(
                f"forecast_lines must be an integer >= 1, got {self.forecast_lines!r}"
            )


@dataclass(frozen=True)
class FixBatch:
    """One fixer's work order: findings whose files no other batch shares.

    `files` holds the canonical keys the partitioner computed for every
    cited spelling — the disjoint currency cross-batch safety is claimed
    against — while each finding keeps its caller-facing path spellings.

    `merged` is set when forcing the batch count under N or lifting a batch
    above the size floor absorbed other partitions into this one.

    `over_target` is set when the batch holds more lines or files than the
    profile's ceilings: one finding that alone exceeds them (it is never
    split), or a fold the size floor forced. It is a cut-time measurement,
    never a reason to stop a fixer.
    """

    batch_id: int
    findings: list[ReviewFinding] = field(default_factory=list)
    files: frozenset[Path] = field(default_factory=frozenset)
    merged: bool = False
    over_target: bool = False

    def __post_init__(self) -> None:
        if not self.findings:
            raise ValueError("findings must contain at least one finding")
        if not self.files:
            raise ValueError("files must contain at least one path")


def _relative_to_repo_root(folded: str, repo_root: Path, original: Path) -> str:
    """Fold a repo-internal citation to root-relative, or fail fast."""
    root = repo_root.as_posix().replace("\\", "/").rstrip("/").casefold()
    if not folded.startswith("/"):
        relative = folded
    elif folded == root:
        relative = "."
    elif folded.startswith(f"{root}/"):
        relative = folded[len(root) + 1 :]
    else:
        raise ValueError(
            f"path {original.as_posix()!r} is outside repo_root "
            f"{repo_root.as_posix()!r}; the partitioner only accepts "
            "repo-internal paths"
        )
    normalized = posixpath.normpath(relative)
    if normalized == ".." or normalized.startswith("../"):
        raise ValueError(
            f"path {original.as_posix()!r} escapes repo_root "
            f"{repo_root.as_posix()!r} via '..'; the partitioner only "
            "accepts repo-internal paths"
        )
    return normalized


def _canonical_key(path: Path, repo_root: Path | None = None) -> Path:
    """Identity contract for file comparison; never a replacement value."""
    folded = path.as_posix().replace("\\", "/").casefold()
    if repo_root is None:
        if path.is_absolute():
            raise ValueError(
                f"path {path.as_posix()!r} is absolute but repo_root was "
                "not provided; an absolute citation cannot be matched to "
                "its relative spelling there, so batching would silently "
                "split one file across parallel fixers"
            )
    else:
        folded = _relative_to_repo_root(folded, repo_root, path)
    return Path(posixpath.normpath(f"/{folded.lstrip('/')}"))


def _finding_key(finding: ReviewFinding) -> tuple[int, str]:
    return (_SEVERITY_RANK[finding.severity], finding.finding_id)


@dataclass
class _Partition:
    """Findings connected by shared files; `merged` survives into the batch."""

    findings: list[ReviewFinding]
    files: frozenset[Path]
    merged: bool = False
    # Set once the file ceiling or the line ceiling leaves it no partner.
    held: bool = False

    @property
    def rank(self) -> int:
        return _SEVERITY_RANK[self.findings[0].severity]

    @property
    def lines(self) -> int:
        return sum(finding.forecast_lines for finding in self.findings)


def _common_prefix_length(left: tuple[str, ...], right: tuple[str, ...]) -> int:
    length = 0
    for left_part, right_part in zip(left, right, strict=False):
        if left_part != right_part:
            break
        length += 1
    return length


def _shared_folder_depth(left: _Partition, right: _Partition) -> int:
    """Leading folders shared by the closest pair of files across two partitions."""
    return max(
        _common_prefix_length(left_file.parent.parts, right_file.parent.parts)
        for left_file in left.files
        for right_file in right.files
    )


def _partition_key(partition: _Partition) -> tuple[int, int, str]:
    head = partition.findings[0]
    return (partition.rank, -len(partition.findings), head.finding_id)


class _FileUnion:
    """Union-find over file paths: shared file implies shared batch."""

    def __init__(self) -> None:
        self._parent: dict[Path, Path] = {}

    def add(self, path: Path) -> None:
        self._parent.setdefault(path, path)

    def find(self, path: Path) -> Path:
        root = path
        while self._parent[root] != root:
            root = self._parent[root]
        return root

    def union(self, left: Path, right: Path) -> None:
        self._parent[self.find(right)] = self.find(left)


def partition_findings(
    findings: list[ReviewFinding],
    n: int,
    *,
    profile: SizingProfile,
    repo_root: Path | None = None,
) -> list[FixBatch]:
    """Group findings into file-disjoint fixer batches sized by `profile`."""
    if n < 1:
        raise ValueError(f"n must be >= 1 to cap parallel fixers, got {n}")
    band = limits(profile)
    max_files = band.fix_max_files

    def canonical(path: Path) -> Path:
        return _canonical_key(path, repo_root)

    union = _FileUnion()
    for finding in findings:
        for path in sorted(canonical(p) for p in finding.files):
            union.add(path)
    for finding in findings:
        ordered = sorted(canonical(p) for p in finding.files)
        for path in ordered[1:]:
            union.union(ordered[0], path)

    grouped: dict[Path, list[ReviewFinding]] = {}
    for finding in findings:
        root = union.find(min(canonical(p) for p in finding.files))
        grouped.setdefault(root, []).append(finding)

    partitions = [
        _Partition(
            sorted(group, key=_finding_key),
            frozenset(canonical(path) for finding in group for path in finding.files),
        )
        for group in grouped.values()
    ]
    partitions.sort(key=_partition_key)

    while True:
        movable = [p for p in partitions if not p.held]
        if len(partitions) <= 1 or not movable:
            break
        if len(partitions) <= n and min(p.lines for p in movable) >= band.fix_min_lines:
            break
        smallest = min(reversed(movable), key=lambda p: p.lines)
        joinable = [
            p
            for p in partitions
            if p is not smallest
            and (max_files is None or len(p.files | smallest.files) <= max_files)
        ]
        within_ceiling = [
            p for p in joinable if p.lines + smallest.lines <= band.fix_max_lines
        ]
        if not within_ceiling and smallest.lines >= band.fix_min_lines:
            smallest.held = True
            continue
        pool = within_ceiling or joinable
        if not pool:
            smallest.held = True
            continue
        nearest = max(
            pool,
            key=lambda p: (_shared_folder_depth(p, smallest), -p.lines),
        )
        partitions.remove(smallest)
        partitions.remove(nearest)
        partitions.append(
            _Partition(
                sorted(nearest.findings + smallest.findings, key=_finding_key),
                nearest.files | smallest.files,
                merged=True,
            )
        )
        partitions.sort(key=_partition_key)

    return [
        FixBatch(
            batch_id=index + 1,
            findings=partition.findings,
            files=partition.files,
            merged=partition.merged,
            over_target=partition.lines > band.fix_max_lines
            or (max_files is not None and len(partition.files) > max_files),
        )
        for index, partition in enumerate(partitions)
    ]
