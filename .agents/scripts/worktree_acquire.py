"""Mediate every agent-worktree create/reuse/remove decision.

Acquire, inspect, and release worktrees under `.agents.worktrees/`, enforcing
the PER-RUN cap N from `.agents.local.toml` / `.agents/config.toml` via
`agentic_workflows.worktree_capacity`: the cap counts only worktrees leased
to `--run <branch>`, while other runs' worktrees never count and are never
touched, and the run's single integration worktree stays exempt from its
run-state record.
"""

from __future__ import annotations


# --- standalone bootstrap -------------------------------------------------
def _bootstrap() -> None:
    import sys as _sys
    from pathlib import Path as _Path

    here = _Path(__file__).resolve().parent
    for candidate in (here, *here.parents):
        if (candidate / "agentic_workflows" / "__init__.py").is_file():
            _sys.path.insert(0, str(candidate))
            break
    if str(here) not in _sys.path:
        _sys.path.insert(0, str(here))


_bootstrap()
# --------------------------------------------------------------------------

import argparse
import os
import platform
import shutil
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from agentic_workflows.git_checkout_resolution import AGENT_WORKTREE_ROOT
from agentic_workflows.git_push_authorization import FORCE_DELETABLE_BRANCH_PREFIXES
from agentic_workflows.plan_run_paths import PLAN_RUNS_DIR
from agentic_workflows.time import utc_now
from agentic_workflows.worktree_capacity import (
    CapacitySnapshot,
    HeadProbe,
    RunCapacityView,
    WorktreeCapacityError,
    WorktreeEntry,
    WorktreeLease,
    WorktreeLeaseLedger,
    capacity_lock,
    capacity_snapshot,
    durability_decision,
    integration_exemption_owners,
    load_leases,
    parse_worktree_list,
    resolve_config_path,
    resolve_fail_closed,
    run_capacity_view,
    run_git_worktree_list,
    store_leases,
)
from agentic_workflows.worktree_sweep import (
    SweepResult,
    format_kept,
    format_removed,
    sweep_stale_worktrees,
)

LEDGER_FILENAME = Path("leases.json")
LOCK_FILENAME = Path("acquire.lock")

_RESERVED_NAMES = frozenset({".", ".."})
_NAME_FORBIDDEN_CHARACTERS = ("/", "\\")

_RELEASE_COMMIT_MESSAGE = (
    "worktree-acquire: commit uncommitted work before releasing the worktree"
)
_REUSE_COMMIT_MESSAGE = (
    "worktree-acquire: commit uncommitted work before re-syncing the worktree"
)
_NEXT_ACTIONS_LINE = (
    "next actions: land or release one of YOUR run's holders "
    "(`release --name <name> --run <branch>`)."
)


@dataclass(frozen=True)
class _CliContext:
    """Repo-anchored paths each subcommand derives once and passes down."""

    repo_root: Path
    agent_root: Path
    config_path: Path
    records_dir: Path
    ledger_path: Path
    lock_path: Path


def _git_toplevel() -> Path:
    git_executable = shutil.which("git")
    if git_executable is None:
        raise WorktreeCapacityError(
            "git executable not found in PATH; cannot resolve the repository "
            "root (fail closed)."
        )
    result = subprocess.run(
        [git_executable, "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise WorktreeCapacityError(
            "cannot resolve the repository root from the current directory: "
            f"{result.stderr.strip() or 'not a git repository'} "
            "(fail closed)."
        )
    return Path(result.stdout.strip())


def _resolve_context() -> _CliContext:
    entries = parse_worktree_list(run_git_worktree_list(_git_toplevel()))
    repo_root = entries[0].path  # git lists the main worktree first
    agent_root = repo_root / AGENT_WORKTREE_ROOT
    return _CliContext(
        repo_root=repo_root,
        agent_root=agent_root,
        config_path=resolve_config_path(repo_root),
        records_dir=repo_root / PLAN_RUNS_DIR,
        ledger_path=agent_root / LEDGER_FILENAME,
        lock_path=agent_root / LOCK_FILENAME,
    )


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    git_executable = shutil.which("git")
    if git_executable is None:
        raise WorktreeCapacityError(
            f"git executable not found in PATH; cannot run `git {args[0]}` "
            "(fail closed)."
        )
    return subprocess.run(
        [git_executable, *args], cwd=cwd, capture_output=True, text=True, check=False
    )


def _validate_name(name: str) -> None:
    if (
        not name
        or name in _RESERVED_NAMES
        or name != name.strip()
        or not name.isprintable()
        or any(character in name for character in _NAME_FORBIDDEN_CHARACTERS)
    ):
        raise WorktreeCapacityError(
            f"worktree name {name!r} is not a single usable path segment under "
            f"{AGENT_WORKTREE_ROOT.as_posix()}; refusing to guess the target "
            "path (fail closed)."
        )
    if name in (LEDGER_FILENAME.as_posix(), LOCK_FILENAME.as_posix()):
        raise WorktreeCapacityError(
            f"worktree name {name!r} is reserved for the lease ledger's own "
            f"files under {AGENT_WORKTREE_ROOT.as_posix()} "
            f"({LEDGER_FILENAME.as_posix()}, {LOCK_FILENAME.as_posix()}): a "
            "worktree there would sit at the ledger path and wedge every "
            "later acquire (fail closed)."
        )


def _validate_branch(context: _CliContext, branch: str) -> None:
    """Gate the branch operand through git's ref-format check and workflow prefix."""
    checked = _git(context.repo_root, "check-ref-format", "--branch", branch)
    if checked.returncode != 0:
        raise WorktreeCapacityError(
            f"branch name {branch!r} was rejected by `git check-ref-format "
            f"--branch` ({checked.stderr.strip() or 'not a valid branch name'}); "
            "refusing to pass it to git (fail closed)."
        )
    if not any(branch.startswith(prefix) for prefix in FORCE_DELETABLE_BRANCH_PREFIXES):
        allowed = ", ".join(f"`{p}`" for p in FORCE_DELETABLE_BRANCH_PREFIXES)
        raise WorktreeCapacityError(
            f"branch name {branch!r} must start with one of {allowed} "
            "(`agent/<slug>` for `/lean`, `/implement --lean`, and standalone "
            "sessions; `plan/<run-slug>` or `sdd/<slug>` for recorded "
            "`/implement` runs); refusing an unprefixed branch that push "
            "authorization and `git branch -D` cleanup cannot manage "
            "(fail closed)."
        )


def _print_path(path: Path) -> None:
    print(path.as_posix())  # noqa: T201


def _format_run_picture(view: RunCapacityView) -> str:
    free = max(0, view.snapshot.max_concurrent - view.run_worktree_count)
    lines = [
        f"your run {view.run_id}: {view.run_worktree_count} of "
        f"{view.snapshot.max_concurrent} slots in use, {free} free.",
        "your run's worktrees:",
    ]
    for entry, lease in view.holders:
        lines.append(
            f"  {entry.path.resolve().as_posix()} "
            f"branch={entry.branch or 'detached'}: "
            f"pid={lease.holder_pid} host={lease.holder_host} "
            f"acquired={lease.acquired_at.isoformat()}"
        )
    lines.append(_NEXT_ACTIONS_LINE)
    return "\n".join(lines) + "\n"


def _format_inventory(
    snapshot: CapacitySnapshot, ledger: WorktreeLeaseLedger, *, agent_root: Path
) -> str:
    lines = [
        "agent worktrees (the cap N is per run; name your run with "
        "`status --run <branch>` for its slots):",
    ]
    root = agent_root.resolve()
    exempt = {path.resolve() for path in snapshot.exempt_paths}
    leases_by_path = {
        lease.worktree.resolve(): lease for lease in ledger.leases.values()
    }
    for entry in snapshot.entries:
        resolved = entry.path.resolve()
        if resolved.parent != root or resolved in exempt:
            continue
        lease = leases_by_path.get(resolved)
        if lease is None:
            holder = "no lease on record"
        else:
            holder = (
                f"run={lease.run_id} pid={lease.holder_pid} "
                f"host={lease.holder_host} "
                f"acquired={lease.acquired_at.isoformat()}"
            )
        lines.append(
            f"  {resolved.as_posix()} branch={entry.branch or 'detached'}: {holder}"
        )
    return "\n".join(lines) + "\n"


def _remove_worktree(context: _CliContext, worktree: Path) -> str | None:
    removal = _git(context.repo_root, "worktree", "remove", worktree.as_posix())
    if removal.returncode != 0:
        return (
            f"`git worktree remove {worktree.as_posix()}` failed: "
            f"{removal.stderr.strip()}"
        )
    return None


def _detached_head_note(worktree: Path) -> str | None:
    current = _git(worktree, "rev-parse", "--abbrev-ref", "HEAD")
    if current.returncode != 0:
        return f"cannot inspect {worktree.as_posix()}: {current.stderr.strip()}"
    if current.stdout.strip() == "HEAD":
        return (
            f"{worktree.as_posix()} is on a detached HEAD; commit would "
            "orphan the work -- attach the worktree to a branch first"
        )
    return None


def _branch_reachable_head(worktree: Path) -> HeadProbe | str:
    head = _git(worktree, "rev-parse", "HEAD")
    if head.returncode != 0:
        return head.stderr.strip()
    commit = head.stdout.strip()
    contained = _git(
        worktree, "rev-list", "--count", commit, "--not", "--branches", "--remotes"
    )
    if contained.returncode != 0:
        return contained.stderr.strip()
    branch_reachable = contained.stdout.strip() == "0"
    return HeadProbe(commit=commit, branch_reachable=branch_reachable)


def _commit_uncommitted_work(worktree: Path, message: str) -> str | None:
    staged = _git(worktree, "add", "-A")
    if staged.returncode != 0:
        return (
            f"cannot stage uncommitted work in {worktree.as_posix()}: "
            f"{staged.stderr.strip()}"
        )
    committed = _git(worktree, "commit", "--no-verify", "-m", message)
    if committed.returncode != 0:
        return (
            f"cannot commit uncommitted work in {worktree.as_posix()}: "
            f"{committed.stderr.strip()}"
        )
    return None


def _local_branch_ref(branch: str) -> str:
    return f"refs/heads/{branch}"


def _branch_exists(context: _CliContext, branch: str) -> bool:
    found = _git(
        context.repo_root, "rev-parse", "--verify", "--quiet", _local_branch_ref(branch)
    )
    return found.returncode == 0


def _branch_operands(
    context: _CliContext, branch: str, run_branch: str
) -> tuple[str, ...]:
    if _branch_exists(context, branch):
        return (branch,)
    if not _branch_exists(context, run_branch):
        raise WorktreeCapacityError(
            f"new branch {branch!r} must start at its run's branch, but run "
            f"branch {run_branch!r} does not exist; create the run branch "
            "first, or correct --run (fail closed)."
        )
    return ("-b", branch, _local_branch_ref(run_branch))


def _create_worktree(
    context: _CliContext, target: Path, branch: str, run_branch: str
) -> str | None:
    operands = _branch_operands(context, branch, run_branch)
    result = _git(context.repo_root, "worktree", "add", target.as_posix(), *operands)
    if result.returncode != 0:
        return (
            f"`git worktree add {target.as_posix()} {' '.join(operands)}` failed: "
            f"{result.stderr.strip()}"
        )
    return None


def _reuse_worktree(
    context: _CliContext, entry: WorktreeEntry, branch: str, run_branch: str
) -> str | None:
    worktree = entry.path
    operands = _branch_operands(context, branch, run_branch)
    status = _git(worktree, "status", "--porcelain")
    if status.returncode != 0:
        return f"cannot inspect {worktree.as_posix()}: {status.stderr.strip()}"
    probed = _branch_reachable_head(worktree)
    if isinstance(probed, str):
        return f"cannot inspect {worktree.as_posix()}: {probed}"
    decision = durability_decision(
        "resync",
        has_uncommitted_work=bool(status.stdout.strip()),
        head_probe=probed,
    )
    if not decision.allowed:
        if not bool(status.stdout.strip()):
            return f"cannot reuse {worktree.as_posix()}: {decision.reason}"
        detached = _detached_head_note(worktree)
        if detached is not None:
            return f"cannot reuse {worktree.as_posix()}: {decision.reason} {detached}"
        committed = _commit_uncommitted_work(worktree, _REUSE_COMMIT_MESSAGE)
        if committed is not None:
            return f"cannot reuse {worktree.as_posix()}: {decision.reason} {committed}"
    current = _git(worktree, "rev-parse", "--abbrev-ref", "HEAD")
    if current.returncode != 0:
        return f"cannot inspect {worktree.as_posix()}: {current.stderr.strip()}"
    if current.stdout.strip() == branch:
        return None
    switched = _git(worktree, "checkout", *operands)
    if switched.returncode != 0:
        return (
            f"cannot re-sync {worktree.as_posix()} to {branch}: "
            f"{switched.stderr.strip()}"
        )
    return None


def _acquire_locked(context: _CliContext, args: argparse.Namespace) -> tuple[int, Path]:
    target = context.agent_root / args.name
    resolved_target = resolve_fail_closed(target, description="--name worktree path")
    ledger = load_leases(context.ledger_path)
    snapshot = capacity_snapshot(
        context.repo_root,
        config_path=context.config_path,
        records_dir=context.records_dir,
    )
    view = run_capacity_view(
        snapshot,
        ledger=ledger,
        run_id=args.run,
        agent_root=context.agent_root,
    )
    if not view.acquire_allowed:
        sys.stderr.write(
            f"worktree acquire refused: your run's "
            f"{view.snapshot.max_concurrent} slots are in use.\n"
        )
        sys.stderr.write(_format_run_picture(view))
        return 1, target

    leases_by_path = {
        resolve_fail_closed(holder.worktree, description="lease worktree path"): holder
        for holder in ledger.leases.values()
    }
    listed = {
        resolve_fail_closed(entry.path, description="listed worktree path"): entry
        for entry in snapshot.entries
    }
    existing = listed.get(resolved_target)
    if existing is not None:
        lease = leases_by_path.get(resolved_target)
        if lease is not None:
            if lease.run_id != args.run:
                sys.stderr.write(
                    f"worktree acquire refused: {target.as_posix()} is held "
                    f"by run {lease.run_id}; your run ({args.run}) never "
                    "touches another run's worktree.\n"
                    "next actions: choose another name, or work within your "
                    "own run's slots.\n"
                )
            else:
                sys.stderr.write(
                    f"worktree acquire refused: {target.as_posix()} is "
                    "already held by your run; leases are exclusive.\n"
                    "next actions: release it first (`release --name "
                    f"{args.name} --run {args.run}`), or choose another "
                    "name.\n"
                )
            return 1, target
        owner = integration_exemption_owners(
            snapshot.entries, records_dir=context.records_dir
        ).get(resolved_target)
        if owner is not None:
            sys.stderr.write(
                f"worktree acquire refused: {target.as_posix()} is the "
                f"integration worktree of run {owner} (its run record names "
                "it; no lease is on record), and your run never touches "
                "another run's worktree.\n"
                "next actions: choose another name, or work within your "
                "own run's slots.\n"
            )
            return 1, target
        error = _reuse_worktree(context, existing, args.branch, args.run)
    else:
        error = _create_worktree(context, target, args.branch, args.run)
    if error is not None:
        sys.stderr.write(f"worktree acquire refused: {error}\n")
        return 1, target

    store_leases(
        context.ledger_path,
        WorktreeLeaseLedger(
            leases={
                **ledger.leases,
                resolved_target.as_posix(): WorktreeLease(
                    worktree=resolved_target,
                    run_id=args.run,
                    holder_pid=os.getpid(),
                    holder_host=platform.node(),
                    acquired_at=utc_now(),
                ),
            }
        ),
    )
    return 0, target


def _sweep(context: _CliContext) -> SweepResult:
    return sweep_stale_worktrees(
        context.repo_root,
        agent_root=context.agent_root,
        ledger_path=context.ledger_path,
    )


def _cmd_acquire(args: argparse.Namespace) -> int:
    _validate_name(args.name)
    context = _resolve_context()
    _validate_branch(context, args.branch)
    _validate_branch(context, args.run)
    with capacity_lock(context.lock_path):
        if not args.authoring:
            sys.stderr.write(format_removed(_sweep(context)))
        exit_code, target = _acquire_locked(context, args)
    if exit_code == 0:
        _print_path(target)
    return exit_code


def _cmd_status(args: argparse.Namespace) -> int:
    context = _resolve_context()
    with capacity_lock(context.lock_path):
        sweep = _sweep(context)
        ledger = load_leases(context.ledger_path)
        snapshot = capacity_snapshot(
            context.repo_root,
            config_path=context.config_path,
            records_dir=context.records_dir,
        )
    sweep_report = format_removed(sweep) + format_kept(sweep)
    if args.run is None:
        sys.stdout.write(
            _format_inventory(snapshot, ledger, agent_root=context.agent_root)
        )
        sys.stdout.write(sweep_report)
        return 0
    _validate_branch(context, args.run)
    view = run_capacity_view(
        snapshot,
        ledger=ledger,
        run_id=args.run,
        agent_root=context.agent_root,
    )
    sys.stdout.write(_format_run_picture(view))
    sys.stdout.write(sweep_report)
    return 0


def _matches_landed_head(target: Path, branch: str, expected: str) -> bool:
    return (
        _git(target, "rev-parse", "HEAD").stdout.strip() == expected
        and _git(target, "symbolic-ref", "--short", "HEAD").stdout.strip() == branch
    )


def _release_durability_error(target: Path, *, dirty: bool, leased: bool) -> str | None:
    probed = _branch_reachable_head(target)
    if isinstance(probed, str):
        return f"cannot inspect {target.as_posix()}: {probed}"
    decision = durability_decision(
        "remove", has_uncommitted_work=dirty, head_probe=probed
    )
    if decision.allowed:
        return None
    if not leased or not dirty:
        return f"{target.as_posix()}: {decision.reason}"
    note = _detached_head_note(target) or _commit_uncommitted_work(
        target, _RELEASE_COMMIT_MESSAGE
    )
    if note is not None:
        return f"{target.as_posix()}: {decision.reason} {note}"
    return None


def _cmd_release(args: argparse.Namespace) -> int:
    _validate_name(args.name)
    context = _resolve_context()
    _validate_branch(context, args.run)
    with capacity_lock(context.lock_path):
        entries = parse_worktree_list(run_git_worktree_list(context.repo_root))
        target = context.agent_root / args.name
        resolved_target = resolve_fail_closed(
            target, description="--name worktree path"
        )
        listed_paths = {
            resolve_fail_closed(entry.path, description="listed worktree path")
            for entry in entries
        }
        if resolved_target not in listed_paths:
            sys.stderr.write(
                f"worktree release refused: no worktree at {target.as_posix()} "
                "in `git worktree list`; nothing to release.\n"
            )
            return 1
        ledger = load_leases(context.ledger_path)
        leases_by_path = {
            resolve_fail_closed(
                holder.worktree, description="lease worktree path"
            ): holder
            for holder in ledger.leases.values()
        }
        lease = leases_by_path.get(resolved_target)
        if lease is None:
            owner = integration_exemption_owners(
                entries, records_dir=context.records_dir
            ).get(resolved_target)
            if owner is not None and owner != args.run:
                sys.stderr.write(
                    f"worktree release refused: {target.as_posix()} is the "
                    f"integration worktree of run {owner}; your run "
                    f"({args.run}) never touches another run's worktree.\n"
                )
                return 1
        elif lease.run_id != args.run:
            sys.stderr.write(
                f"worktree release refused: {target.as_posix()} is held by "
                f"run {lease.run_id}; your run ({args.run}) never touches "
                "another run's worktree.\n"
            )
            return 1
        status = _git(target, "status", "--porcelain")
        if status.returncode != 0:
            sys.stderr.write(
                f"worktree release refused: cannot inspect {target.as_posix()}: "
                f"{status.stderr.strip()}\n"
            )
            return 1
        if args.landed_head and (
            lease is None
            or status.stdout
            or not _matches_landed_head(target, args.run, args.landed_head)
        ):
            sys.stderr.write(
                f"Landing retained {target}: dirty, moved, detached or unowned checkout.\n"
            )
            return 1
        issue = _release_durability_error(
            target, dirty=bool(status.stdout.strip()), leased=lease is not None
        )
        if issue is not None:
            sys.stderr.write(f"worktree release refused: {issue}\n")
            return 1
        if args.landed_head:
            note = _remove_worktree(context, target)
            if note:
                sys.stderr.write(f"worktree release refused: {target}: {note}\n")
                return 1
        store_leases(
            context.ledger_path,
            WorktreeLeaseLedger(
                leases={
                    key: holder
                    for key, holder in ledger.leases.items()
                    if key != resolved_target.as_posix()
                }
            ),
        )
        note = None if args.landed_head else _remove_worktree(context, target)
        if note is not None:
            sys.stderr.write(f"worktree release refused: {target.as_posix()}: {note}\n")
            return 1
    _print_path(target)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="worktree_acquire",
        description=(
            "Mediate agent-worktree creation, inspection, and removal against "
            "the per-run cap N. acquire prints the worktree path on stdout; "
            "exit 0 succeeded, 1 was refused (actionable stderr), 2 hit "
            "undecidable input."
        ),
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    acquire_parser = subparsers.add_parser(
        "acquire", help="Take a worktree slot for your run (reuse or create)."
    )
    acquire_parser.add_argument(
        "--name",
        required=True,
        help="Worktree directory name under .agents.worktrees/.",
    )
    acquire_parser.add_argument(
        "--branch",
        required=True,
        help="Branch for the worktree: attached to when it exists, else "
        "created at the run's branch (--run).",
    )
    acquire_parser.add_argument(
        "--run",
        required=True,
        help="The acquiring run's branch name: the cap counts your run's "
        "leases only, the lease records this identity, and a new --branch "
        "starts here (this branch must already exist).",
    )
    acquire_parser.add_argument(
        "--authoring",
        action="store_true",
        help="Acquire the spec workspace without sweeping unrelated work.",
    )
    status_parser = subparsers.add_parser(
        "status",
        help="Print the worktree picture (with --run: your run's slots).",
    )
    status_parser.add_argument(
        "--run",
        required=False,
        help="Your run's branch name; prints your run's slots and holders.",
    )
    release_parser = subparsers.add_parser(
        "release",
        help="Remove your run's worktree (durability-gated) and drop its lease.",
    )
    release_parser.add_argument(
        "--name",
        required=True,
        help="Worktree directory name under .agents.worktrees/.",
    )
    release_parser.add_argument(
        "--run",
        required=True,
        help="The calling run's branch name; only your run's leases can be released.",
    )
    release_parser.add_argument(
        "--landed-head",
        help="Release only a clean, leased checkout at this exact merged PR head.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "acquire":
            return _cmd_acquire(args)
        if args.command == "status":
            return _cmd_status(args)
        return _cmd_release(args)
    except WorktreeCapacityError as error:
        sys.stderr.write(
            f"worktree {args.command} failed on undecidable input, failing "
            f"closed: {error}\n"
        )
        return 2
    except OSError as error:
        sys.stderr.write(
            f"worktree {args.command} could not persist the lease ledger or "
            f"lock file, failing closed: {error}\n"
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
