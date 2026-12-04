"""Expiry of stale agent worktrees.

Split from `worktree_capacity`: the lease ledger and capacity count live there,
and the sweep that frees slots by removing what nobody has touched lives here.
A worktree is swept whoever leased it; every stale one is either removed
(clean, branch kept) or kept and listed with the `release` command that
disposes of it without losing work. No lease renews or times out on its own;
a holder is reclaimed only by this sweep or by explicit `release`.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from agentic_workflows.time import utc_now
from agentic_workflows.worktree_capacity import (
    GitRunner,
    WorktreeCapacityError,
    WorktreeLease,
    WorktreeLeaseLedger,
    load_leases,
    parse_worktree_list,
    resolve_fail_closed,
    run_git_worktree_list,
    store_leases,
)

logger = logging.getLogger(__name__)

# Quiet for longer than this (spanning a paused weekend) makes a worktree stale.
STALE_AFTER = timedelta(hours=72)

# Optional locks off: the sweep's status read never rewrites an index, so it
# never resets the clock it measures.
_NO_OPTIONAL_LOCKS_ENV = {"GIT_OPTIONAL_LOCKS": "0"}

# Files in a worktree's own git dir that exist only while a rebase, merge,
# cherry-pick, or bisect is stopped half way: removing the tree loses that
# state, so such a tree is never swept.
_IN_PROGRESS_MARKERS = (
    "rebase-merge",
    "rebase-apply",
    "sequencer",
    "MERGE_HEAD",
    "CHERRY_PICK_HEAD",
    "BISECT_LOG",
)

_DETACHED_BRANCH_LABEL = "(detached HEAD)"
_SECONDS_PER_HOUR = 3600


@dataclass(frozen=True)
class StaleWorktree:
    """A stale worktree the sweep kept, with what a reader needs to dispose
    of it: its age, its path, why it stayed, and the `release` command that
    does so without losing work."""

    path: Path
    age: timedelta
    reason: str
    release_command: str


@dataclass(frozen=True)
class RemovedWorktree:
    """A stale worktree the sweep removed: where it was, how long it had been
    quiet, and the branch that survives it."""

    path: Path
    age: timedelta
    branch: str


@dataclass(frozen=True)
class SweepResult:
    """What one sweep did: the clean stale worktrees it removed and the
    stale ones it kept."""

    removed: tuple[RemovedWorktree, ...]
    kept: tuple[StaleWorktree, ...]


class _GitReadError(Exception):
    """git refused a read-only command; the text carries its refusal."""


def _run_git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """One git command run in `cwd` with git's optional locks off."""
    git_executable = shutil.which("git")
    if git_executable is None:
        raise WorktreeCapacityError(
            "git executable not found in PATH; cannot sweep stale worktrees "
            "(fail closed)."
        )
    return subprocess.run(
        [git_executable, "--no-optional-locks", "-C", cwd.as_posix(), *args],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, **_NO_OPTIONAL_LOCKS_ENV},
    )


def _read_git(worktree: Path, *args: str) -> str:
    """Stdout of one read-only git command; raises with git's refusal."""
    result = _run_git(worktree, *args)
    if result.returncode != 0:
        raise _GitReadError(f"`git {' '.join(args)}` refused: {result.stderr.strip()}")
    return result.stdout


def _dirty_files(status_z: str) -> tuple[str, ...]:
    """The paths in `git status --porcelain=v1 -z` output."""
    fields = iter(status_z.split("\0"))
    paths: list[str] = []
    for field in fields:
        if not field:
            continue
        paths.append(field[3:])
        if field[0] in "RC":
            next(fields, None)
    return tuple(paths)


def _mtime(path: Path) -> datetime | None:
    try:  # a deleted file has no change time to report
        return datetime.fromtimestamp(path.lstat().st_mtime, tz=UTC)
    except OSError:
        return None


@dataclass(frozen=True)
class _Inspection:
    last_activity: datetime
    dirty: bool
    head_on_branch: bool
    branch: str
    in_progress: str | None
    git_refusal: str | None


def _inspect_worktree(worktree: Path, lease: WorktreeLease | None) -> _Inspection:
    """A worktree's last activity, whether it is clean, and any half-finished
    git operation."""
    try:
        status = _read_git(
            worktree, "status", "--porcelain=v1", "-z", "--untracked-files=all"
        )
        git_dir = Path(_read_git(worktree, "rev-parse", "--absolute-git-dir").strip())
        tip_date = _read_git(worktree, "log", "-1", "--format=%ct", "HEAD")
        unreached = _read_git(
            worktree, "rev-list", "--count", "HEAD", "--not", "--branches", "--remotes"
        )
        branch = _read_git(worktree, "branch", "--show-current").strip()
    except _GitReadError as error:
        known = [moment for moment in [_mtime(worktree)] if moment]
        if lease is not None:
            known.append(lease.acquired_at)
        return _Inspection(
            last_activity=max(known, default=datetime.fromtimestamp(0, tz=UTC)),
            dirty=False,
            head_on_branch=False,
            branch=_DETACHED_BRANCH_LABEL,
            in_progress=None,
            git_refusal=str(error),
        )
    dirty_files = _dirty_files(status)
    moments = [datetime.fromtimestamp(int(tip_date), tz=UTC)]
    if lease is not None:
        moments.append(lease.acquired_at)
    moments.append(_mtime(git_dir / "logs" / "HEAD") or moments[0])
    moments.extend(
        moment for moment in (_mtime(worktree / name) for name in dirty_files) if moment
    )
    return _Inspection(
        last_activity=max(moments),
        dirty=bool(dirty_files),
        head_on_branch=unreached.strip() == "0",
        branch=branch or _DETACHED_BRANCH_LABEL,
        in_progress=next(
            (name for name in _IN_PROGRESS_MARKERS if (git_dir / name).exists()), None
        ),
        git_refusal=None,
    )


def _release_command(worktree: Path, lease: WorktreeLease | None) -> str:
    run = lease.run_id if lease is not None else "<run-branch>"
    return (
        "python3 .agents/scripts/worktree_acquire.py release "
        f"--name {worktree.name} --run {run}"
    )


def _remove_clean_worktree(repo_root: Path, worktree: Path) -> str | None:
    """Plain `git worktree remove` (never forced; gitignored files go with
    the tree). None on success, else git's refusal."""
    removal = _run_git(repo_root, "worktree", "remove", worktree.as_posix())
    return None if removal.returncode == 0 else removal.stderr.strip()


def _not_removable_reason(inspection: _Inspection) -> str | None:
    if inspection.git_refusal is not None:
        return f"git cannot report on it: {inspection.git_refusal}"
    if inspection.in_progress is not None:
        return f"stopped mid-operation (git dir holds {inspection.in_progress})"
    if inspection.dirty:
        return "has modified or untracked files"
    if not inspection.head_on_branch:
        return "HEAD is on no branch (detached commit)"
    return None


def _hours(age: timedelta) -> float:
    return age.total_seconds() / _SECONDS_PER_HOUR


def sweep_stale_worktrees(
    repo_root: Path,
    *,
    agent_root: Path,
    ledger_path: Path,
    now: datetime | None = None,
    worktree_lister: GitRunner | None = None,
) -> SweepResult:
    """Expire stale agent worktrees; the caller holds the capacity lock and
    sweeps before counting slots."""
    moment = now if now is not None else utc_now()
    lister = worktree_lister if worktree_lister is not None else run_git_worktree_list
    root = resolve_fail_closed(agent_root, description="agent-owned worktree root")
    ledger = load_leases(ledger_path)
    leases_by_path = {
        resolve_fail_closed(lease.worktree, description="lease worktree path"): lease
        for lease in ledger.leases.values()
    }
    removed: list[RemovedWorktree] = []
    kept: list[StaleWorktree] = []
    for entry in parse_worktree_list(lister(repo_root)):
        resolved = resolve_fail_closed(entry.path, description="listed worktree path")
        if resolved.parent != root:
            continue
        lease = leases_by_path.get(resolved)
        # The authoring receipt keeps ignored research and in-flight writers resumable.
        if (
            entry.branch.startswith("agent/spec-")
            and (
                Path(
                    _read_git(
                        repo_root,
                        "rev-parse",
                        "--path-format=absolute",
                        "--git-common-dir",
                    ).strip()
                )
                / "spec-bundles"
                / f"{resolved.name}.json"
            ).is_file()
        ):
            continue
        inspection = _inspect_worktree(resolved, lease)
        age = moment - inspection.last_activity
        if age <= STALE_AFTER:
            continue
        refusal = _not_removable_reason(inspection) or _remove_clean_worktree(
            repo_root, resolved
        )
        if refusal is None:
            logger.warning(
                "stale worktree removed: %s (%.0fh quiet), branch %s kept",
                resolved.as_posix(),
                _hours(age),
                inspection.branch,
            )
            removed.append(RemovedWorktree(resolved, age, inspection.branch))
            continue
        stale = StaleWorktree(
            path=resolved,
            age=age,
            reason=refusal,
            release_command=_release_command(resolved, lease),
        )
        logger.warning(
            "stale worktree kept: %s (%.0fh): %s",
            stale.path.as_posix(),
            _hours(stale.age),
            stale.reason,
        )
        kept.append(stale)
    gone = {gone_tree.path.as_posix() for gone_tree in removed}
    if gone & ledger.leases.keys():
        remaining = {k: v for k, v in ledger.leases.items() if k not in gone}
        store_leases(ledger_path, WorktreeLeaseLedger(leases=remaining))
    return SweepResult(removed=tuple(removed), kept=tuple(kept))


def format_removed(sweep: SweepResult) -> str:
    """The stale worktrees the sweep removed, each with its path, age, and the
    branch that survives it; empty when it removed none."""
    return "".join(
        f"stale worktree removed: {gone.path.as_posix()} "
        f"age={int(_hours(gone.age))}h, branch {gone.branch} kept\n"
        for gone in sweep.removed
    )


def format_kept(sweep: SweepResult) -> str:
    """The stale worktrees the sweep kept, each with its age, path, and the
    `release` command that disposes of it without losing work."""
    if not sweep.kept:
        return ""
    lines = [
        f"stale worktrees kept (quiet over {int(_hours(STALE_AFTER))} hours, "
        "not removable as clean):"
    ]
    lines.extend(
        f"  {stale.path.as_posix()} age={int(_hours(stale.age))}h: {stale.reason}; "
        f"dispose of it with `{stale.release_command}`"
        for stale in sweep.kept
    )
    return "\n".join(lines) + "\n"
