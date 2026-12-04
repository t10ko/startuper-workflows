"""Land a proven GitHub revision before touching its main checkout or local branch."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from agentic_workflows.file_io import write_text_atomic
from agentic_workflows.git_checkout_resolution import AGENT_WORKTREE_ROOT
from agentic_workflows.github_client import (
    BranchDeletionAttempt,
    GithubPrClient,
    GithubPrClientError,
    LandingPullRequest,
    RemoteCleanup,
)
from agentic_workflows.spec_workflow.bundle import Bundle, BundleError, approved_digest
from agentic_workflows.spec_workflow.remote_cleanup import (
    LandedPullRequest,
    cleanup_remote,
)
from agentic_workflows.spec_workflow.repository import Repository, git
from agentic_workflows.worktree_capacity import (
    WorktreeLeaseLedger,
    capacity_lock,
    load_leases,
    parse_worktree_list,
    store_leases,
)


def _parse_cleanup_receipt(
    raw: bytes,
) -> BranchDeletionAttempt | RemoteCleanup:
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise BundleError("Cleanup receipt must be a JSON object")
    if "status" in data and "reason" in data:
        status = data["status"]
        if status not in ("deleted", "absent", "retained", "unconfirmed"):
            raise BundleError(f"Unknown cleanup status: {status!r}")
        return RemoteCleanup(status=status, reason=str(data["reason"]))
    return BranchDeletionAttempt.from_payload(data)


def verify_bundle(
    repo: Repository, pr: LandingPullRequest, bundle: Bundle | None
) -> None:
    if bundle is None:
        if Repository.is_author_branch(pr.headRefName):
            raise BundleError(f"Missing authoring receipt for #{pr.number}")
        return
    if (
        not bundle.head
        or bundle.head != pr.headRefOid
        or bundle.pr != pr.number
        or bundle.branch != pr.headRefName
        or pr.url.lower()
        != f"https://github.com/{bundle.repository}/pull/{pr.number}".lower()
        or sorted(file.path for file in pr.files) != sorted(bundle.files)
    ):
        raise BundleError(
            f"PR #{pr.number}: pending or changed publication ({', '.join(bundle.members)})"
        )
    bundle.validate_files(bundle.files)
    for path, member in bundle.members.items():
        if (
            approved_digest(git(repo.main, "show", f"{bundle.head}:{path}"))
            != member.approved
        ):
            raise BundleError(f"PR #{pr.number}: approval differs for {path}")
    if repo.tree(bundle).exists() and git(repo.tree(bundle), "status", "--porcelain"):
        raise BundleError(f"Unpublished changes in {repo.tree(bundle)}")


def sync_main(repo: Repository, merge_commit: str | None) -> None:
    """Fast-forward actual main like a plain pull."""
    root = repo.main
    if git(root, "branch", "--show-current").strip() != b"main":
        raise BundleError("Actual main is checked out on another branch")
    git(root, "fetch", "origin", "main")
    remote = git(root, "rev-parse", "refs/remotes/origin/main").decode().strip()
    if merge_commit:
        git(root, "merge-base", "--is-ancestor", merge_commit, remote)
    git(root, "merge-base", "--is-ancestor", "HEAD", remote)
    try:
        git(root, "merge", "--ff-only", "--no-overwrite-ignore", remote)
    except BundleError as refused:
        raise BundleError(
            "Uncommitted changes in the main checkout are in the pull's way; "
            f"ask the owner what to do with them, and touch none of them unasked:\n{refused}"
        ) from refused


def cleanup(repo: Repository, pr: LandingPullRequest) -> None:
    branch = pr.headRefName
    if not branch.startswith(("agent/", "plan/", "sdd/")):
        return
    ref = f"refs/heads/{branch}"
    local = git(repo.main, "branch", "--list", branch)
    if local and git(repo.main, "rev-parse", ref).decode().strip() != pr.headRefOid:
        raise BundleError(f"Preserved moved local branch {branch}")
    managed = repo.main / AGENT_WORKTREE_ROOT
    entries = parse_worktree_list(
        git(repo.main, "worktree", "list", "--porcelain").decode()
    )
    for entry in entries:
        if entry.branch != branch:
            continue
        if entry.path.resolve().parent != managed.resolve():
            raise BundleError(f"Preserved externally managed checkout {entry.path}")
        subprocess.run(
            [
                sys.executable,
                str(repo.main / ".agents/scripts/worktree_acquire.py"),
                "release",
                "--run",
                branch,
                "--name",
                entry.path.name,
                "--landed-head",
                pr.headRefOid,
            ],
            cwd=repo.main,
            check=True,
        )
    with capacity_lock(managed / "acquire.lock"):
        ledger = load_leases(managed / "leases.json")
        for holder in ledger.leases.values():
            if holder.run_id != branch:
                continue
            if (
                holder.worktree.resolve().parent != managed.resolve()
                or holder.worktree.exists()
                or any(
                    entry.path.resolve() == holder.worktree.resolve()
                    for entry in entries
                )
            ):
                raise BundleError(
                    f"Preserved {branch}: retained checkout {holder.worktree}"
                )
            store_leases(
                managed / "leases.json",
                WorktreeLeaseLedger(
                    leases={
                        key: lease
                        for key, lease in load_leases(
                            managed / "leases.json"
                        ).leases.items()
                        if lease != holder
                    }
                ),
            )
        if any(
            entry.branch == branch
            for entry in parse_worktree_list(
                git(repo.main, "worktree", "list", "--porcelain").decode()
            )
        ):
            raise BundleError(f"Preserved newly checked-out branch {branch}")
        if local:
            git(repo.main, "update-ref", "-d", ref, pr.headRefOid)
        elif git(repo.main, "branch", "--list", branch):
            raise BundleError(f"Preserved newly created local branch {branch}")


async def land(
    repo: Repository, client: GithubPrClient, number: int, expected: str | None
) -> LandedPullRequest:
    pr = await client.inspect_landing(number)
    matching = [
        b for b in repo.bundles() if b.pr == number or b.branch == pr.headRefName
    ]
    if len(matching) > 1:
        raise BundleError(f"Competing receipts for PR #{number}")
    bundle = next(iter(matching), None)
    verify_bundle(repo, pr, bundle)
    intent = repo.state / f"landing-{approved_digest(pr.url.encode())}.head"
    authorized = expected or (
        intent.read_text().strip() if intent.exists() else pr.headRefOid
    )
    if pr.headRefOid != authorized:
        raise BundleError(
            f"PR #{number}: head changed; review and authorize the new head explicitly"
        )
    write_text_atomic(intent, authorized)
    merged = await client.land_expected_head(number, authorized)
    if merged.mergeCommit is None:
        raise BundleError(f"Missing GitHub merge commit for #{number}")
    if merged.headRefName != pr.headRefName:
        raise BundleError(
            f"PR #{number}: branch changed during landing; retained checkout and remote branch"
        )
    try:
        sync_main(repo, merged.mergeCommit.oid)
    except BundleError as stopped:
        raise BundleError(
            f"PR #{merged.number} MERGED; main not synced: {stopped}"
        ) from stopped
    if bundle and not bundle.closed:
        for path, member in bundle.members.items():
            if approved_digest((repo.main / path).read_bytes()) != member.approved:
                raise BundleError(
                    f"Actual main differs from the approved version of {path}; retained authoring checkout"
                )
    completed = intent.with_suffix(f".{authorized}.remote.json")
    remote = await _finish_cleanup(repo, client, merged, bundle, completed)
    return LandedPullRequest(
        number=merged.number,
        state=merged.state,
        url=merged.url,
        baseRefName=merged.baseRefName,
        headRefName=merged.headRefName,
        headRefOid=merged.headRefOid,
        isCrossRepository=merged.isCrossRepository,
        isDraft=merged.isDraft,
        mergeCommit=merged.mergeCommit,
        autoMergeRequest=merged.autoMergeRequest,
        changedFiles=merged.changedFiles,
        files=merged.files,
        remote_cleanup=remote,
    )


async def _finish_cleanup(
    repo: Repository,
    client: GithubPrClient,
    merged: LandingPullRequest,
    bundle: Bundle | None,
    completed: Path,
) -> RemoteCleanup:
    try:
        recorded = completed.read_bytes()
    except FileNotFoundError:
        recorded = None
    previous = _parse_cleanup_receipt(recorded) if recorded is not None else None
    if isinstance(previous, RemoteCleanup):
        previous.reason = f"Completed in an earlier landing. {previous.reason}"
        return previous
    if previous is None:
        try:
            cleanup(repo, merged)
        except (OSError, ValueError, subprocess.CalledProcessError) as exc:
            raise BundleError(
                f"PR #{merged.number} MERGED and main synced; remote cleanup retained: {exc}"
            ) from exc
        if bundle:
            bundle.closed = True
            repo.save(bundle)

        def record_attempt(attempt: BranchDeletionAttempt) -> None:
            write_text_atomic(completed, json.dumps(attempt.to_dict()))

        try:
            remote = await cleanup_remote(repo.main, client, merged, record_attempt)
        except (OSError, ValueError, GithubPrClientError) as exc:
            remote = RemoteCleanup(status="retained", reason=str(exc))
    else:
        remote = await client.reconcile_branch_deletion(previous)
    if remote.status in {"deleted", "absent"}:
        try:
            write_text_atomic(
                completed,
                json.dumps({"status": remote.status, "reason": remote.reason}),
            )
        except OSError as exc:
            raise BundleError(
                f"PR #{merged.number} MERGED and main synced; remote cleanup {remote.status}, "
                f"but recording its completion failed: {exc}"
            ) from exc
    return remote


async def resolve(
    repo: Repository, client: GithubPrClient, explicit: int | None, bound: int | None
) -> int:
    for number in (explicit, bound):
        if number is not None:
            if number <= 0:
                raise BundleError(f"Invalid PR number: {number}")
            return number
    branch = git(repo.cwd, "branch", "--show-current").decode().strip()
    if branch and branch != "main":
        numbers = await client.branch_numbers(branch)
        if len(numbers) == 1:
            return numbers[0]
    raise BundleError(
        "Provide the exact PR number; the conversation and branch do not identify one PR"
    )
