"""Bind post-landing remote branch cleanup to the configured GitHub origin."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from agentic_workflows.github_client import (
    AutoMergeRequest,
    BranchDeletionAttempt,
    ChangedFile,
    GithubPrClient,
    LandingPullRequest,
    MergeCommit,
    RemoteCleanup,
)
from agentic_workflows.spec_workflow.bundle import BundleError
from agentic_workflows.spec_workflow.repository import git

# Match canonical GitHub HTTPS, standard SSH, and SSH config aliases for GitHub
# (such as `git@github.com-work:owner/repo.git` or `ssh://git@github.com-work/owner/repo`).
_GITHUB_ORIGIN_URL = re.compile(
    r"^(?:https://github\.com/|git@github\.com(?:-[a-z0-9._-]+)?:|ssh://git@github\.com(?:-[a-z0-9._-]+)?/)([^/\s]+/[^/\s]+?)(?:\.git)?$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class LandedPullRequest:
    number: int
    state: str
    url: str
    baseRefName: str
    headRefName: str
    headRefOid: str
    isCrossRepository: bool
    isDraft: bool
    mergeCommit: MergeCommit | None
    autoMergeRequest: AutoMergeRequest | None
    changedFiles: int
    files: list[ChangedFile]
    remote_cleanup: RemoteCleanup
    main_synced: Literal[True] = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "number": self.number,
            "state": self.state,
            "url": self.url,
            "baseRefName": self.baseRefName,
            "headRefName": self.headRefName,
            "headRefOid": self.headRefOid,
            "isCrossRepository": self.isCrossRepository,
            "isDraft": self.isDraft,
            "mergeCommit": (
                {"oid": self.mergeCommit.oid} if self.mergeCommit is not None else None
            ),
            "autoMergeRequest": (
                {"enabledAt": self.autoMergeRequest.enabledAt}
                if self.autoMergeRequest is not None
                else None
            ),
            "changedFiles": self.changedFiles,
            "files": [{"path": f.path} for f in self.files],
            "main_synced": self.main_synced,
            "remote_cleanup": {
                "status": self.remote_cleanup.status,
                "reason": self.remote_cleanup.reason,
            },
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict())


def _matches_github_repo(url: str, repository: str) -> bool:
    match = _GITHUB_ORIGIN_URL.fullmatch(url.strip())
    return match is not None and match.group(1).casefold() == repository.casefold()


def _verify_origin(root: Path, pr: LandingPullRequest) -> None:
    repository = pr.url.removeprefix("https://github.com/").rsplit("/pull/", 1)[0]
    fetch = git(root, "remote", "get-url", "origin").decode().splitlines()
    push = (
        git(root, "remote", "get-url", "--push", "--all", "origin")
        .decode()
        .splitlines()
    )
    if any(
        len(urls) != 1 or not _matches_github_repo(urls[0], repository)
        for urls in (fetch, push)
    ):
        raise BundleError(
            "Cannot verify a single origin destination for this GitHub repository"
        )
    if (
        git(
            root,
            "config",
            "--type=bool",
            "--default=false",
            "--get",
            "remote.origin.mirror",
        ).strip()
        != b"false"
    ):
        raise BundleError(
            "Preserved branch because origin is configured for mirror pushes"
        )


async def cleanup_remote(
    root: Path,
    client: GithubPrClient,
    pr: LandingPullRequest,
    record_attempt: Callable[[BranchDeletionAttempt], None],
) -> RemoteCleanup:
    if not pr.headRefName.startswith(("agent/", "plan/", "sdd/")):
        return RemoteCleanup(
            status="retained", reason="Outside managed branch namespaces"
        )
    git(root, "check-ref-format", f"refs/heads/{pr.headRefName}")
    _verify_origin(root, pr)
    return await client.delete_merged_branch(pr, record_attempt)
