"""GitHub pull-request operations for the landing workflow, via the `gh` CLI.

The one seam between the landing workflow and the forge. Everything here
shells out to `gh` (authenticated ahead of time with `gh auth login`); no
tokens are read, stored, or logged by this module.

Only `GithubPrClient.land_expected_head` can request a merge. It conditions
the request on the authorized commit and reconciles GitHub's state before
local cleanup. Every invocation passes `-R owner/repo`, derived from the
origin remote's URL path rather than its host, so SSH config aliases work
cleanly.

Every PR-facing text call secret-scans its fields first
(`scan_text_for_secrets`) and refuses the call — naming the finding's
location or type, never the matched value.
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import Any, Literal
from urllib.parse import quote

from agentic_workflows.secret_scan import scan_text_for_secrets

_BASE_BRANCH = "main"
_GH_TIMEOUT_SECONDS = 30.0
_MIN_OWNER_REPO_SEGMENTS = 2
_SHA40_RE = re.compile(r"^[0-9a-f]{40}$")

# The only PR state that means "still open, safe to push more commits to."
OPEN_PULL_REQUEST_STATE = "OPEN"


class GitHubClientError(RuntimeError):
    """A `gh` invocation failed, or returned an undecidable answer."""


# Alias for callers expecting the upstream spelling.
GithubPrClientError = GitHubClientError


class GitHubSecretScanError(RuntimeError):
    """A PR text field contained a credential-shaped value; the call was
    refused. The message names fields and match locations, never values."""


GithubSecretScanError = GitHubSecretScanError


@dataclass(frozen=True)
class PullRequestInfo:
    """The slice of a PR the sync landing helpers read or write."""

    number: int
    state: str
    url: str
    title: str


def _require_non_empty(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value.strip()


def _require_sha40(value: object, name: str) -> str:
    if not isinstance(value, str) or not _SHA40_RE.fullmatch(value):
        raise ValueError(f"{name} must be a 40-character lowercase hex commit SHA")
    return value


def _require_bool(value: object, name: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be a bool")
    return value


def _require_int(value: object, name: str, *, min_value: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    if min_value is not None and value < min_value:
        raise ValueError(f"{name} must be >= {min_value}")
    return value


@dataclass(frozen=True)
class ChangedFile:
    path: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "path", _require_non_empty(self.path, "path"))


@dataclass(frozen=True)
class MergeCommit:
    oid: str

    def __post_init__(self) -> None:
        _require_sha40(self.oid, "oid")


@dataclass(frozen=True)
class AutoMergeRequest:
    enabledAt: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "enabledAt", _require_non_empty(self.enabledAt, "enabledAt")
        )


@dataclass(frozen=True)
class LandingPullRequest:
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

    _JSON_FIELDS: tuple[str, ...] = (
        "number",
        "state",
        "url",
        "baseRefName",
        "headRefName",
        "headRefOid",
        "isCrossRepository",
        "isDraft",
        "mergeCommit",
        "autoMergeRequest",
        "changedFiles",
        "files",
    )

    def __post_init__(self) -> None:
        _require_int(self.number, "number")
        object.__setattr__(
            self, "headRefName", _require_non_empty(self.headRefName, "headRefName")
        )
        _require_sha40(self.headRefOid, "headRefOid")
        _require_bool(self.isCrossRepository, "isCrossRepository")
        _require_bool(self.isDraft, "isDraft")
        _require_int(self.changedFiles, "changedFiles", min_value=0)

    @classmethod
    def from_json(cls, raw: str) -> LandingPullRequest:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("LandingPullRequest payload must be a JSON object")
        raw_merge = data.get("mergeCommit")
        merge_commit = (
            MergeCommit(oid=raw_merge["oid"])
            if isinstance(raw_merge, dict) and raw_merge.get("oid") is not None
            else None
        )
        raw_auto = data.get("autoMergeRequest")
        auto_merge = (
            AutoMergeRequest(enabledAt=raw_auto["enabledAt"])
            if isinstance(raw_auto, dict) and raw_auto.get("enabledAt") is not None
            else None
        )
        raw_files = data.get("files")
        if not isinstance(raw_files, list):
            raise ValueError("files must be a list")
        files = [
            ChangedFile(path=entry["path"])
            for entry in raw_files
            if isinstance(entry, dict)
        ]
        if len(files) != len(raw_files):
            raise ValueError("every entry in files must be an object with path")
        return cls(
            number=_require_int(data.get("number"), "number"),
            state=str(data["state"]),
            url=str(data["url"]),
            baseRefName=str(data["baseRefName"]),
            headRefName=_require_non_empty(data.get("headRefName"), "headRefName"),
            headRefOid=_require_sha40(data.get("headRefOid"), "headRefOid"),
            isCrossRepository=_require_bool(
                data.get("isCrossRepository"), "isCrossRepository"
            ),
            isDraft=_require_bool(data.get("isDraft"), "isDraft"),
            mergeCommit=merge_commit,
            autoMergeRequest=auto_merge,
            changedFiles=_require_int(
                data.get("changedFiles"), "changedFiles", min_value=0
            ),
            files=files,
        )


@dataclass
class RemoteCleanup:
    status: Literal["deleted", "absent", "retained", "unconfirmed"]
    reason: str


@dataclass(frozen=True)
class BranchDeletionAttempt:
    repository_id: str
    branch: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "repository_id",
            _require_non_empty(self.repository_id, "repository_id"),
        )
        object.__setattr__(self, "branch", _require_non_empty(self.branch, "branch"))

    def to_dict(self) -> dict[str, str]:
        return {"repository_id": self.repository_id, "branch": self.branch}

    @classmethod
    def from_payload(cls, data: object) -> BranchDeletionAttempt:
        if not isinstance(data, dict):
            raise ValueError("BranchDeletionAttempt must be an object")
        return cls(
            repository_id=_require_non_empty(
                data.get("repository_id"), "repository_id"
            ),
            branch=_require_non_empty(data.get("branch"), "branch"),
        )


@dataclass(frozen=True)
class _HeadRef:
    oid: str
    associated_open_prs: int


@dataclass(frozen=True)
class _BranchRepository:
    id: str
    nameWithOwner: str
    default_branch: str
    ref: _HeadRef | None
    base_open_prs: int

    @classmethod
    def from_json(cls, raw: str) -> _BranchRepository:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("repository GraphQL payload must be an object")
        default_ref = data.get("defaultBranchRef")
        if not isinstance(default_ref, dict):
            raise ValueError("defaultBranchRef missing")
        raw_ref = data.get("ref")
        ref: _HeadRef | None = None
        if raw_ref is not None:
            if not isinstance(raw_ref, dict):
                raise ValueError("ref must be an object or null")
            target = raw_ref.get("target")
            assoc = raw_ref.get("associatedPullRequests")
            if not isinstance(target, dict) or not isinstance(assoc, dict):
                raise ValueError("ref target/associatedPullRequests malformed")
            ref = _HeadRef(
                oid=_require_sha40(target.get("oid"), "ref.target.oid"),
                associated_open_prs=_require_int(
                    assoc.get("totalCount"), "associatedPullRequests.totalCount", min_value=0
                ),
            )
        pulls = data.get("pullRequests")
        if not isinstance(pulls, dict):
            raise ValueError("pullRequests missing")
        return cls(
            id=_require_non_empty(data.get("id"), "id"),
            nameWithOwner=_require_non_empty(
                data.get("nameWithOwner"), "nameWithOwner"
            ),
            default_branch=_require_non_empty(
                default_ref.get("name"), "defaultBranchRef.name"
            ),
            ref=ref,
            base_open_prs=_require_int(
                pulls.get("totalCount"), "pullRequests.totalCount", min_value=0
            ),
        )


@dataclass(frozen=True)
class GhProcessResult:
    """Everything one `gh` invocation came back with."""

    returncode: int
    stdout: str
    stderr: str


GhRunner = Callable[[list[str]], Awaitable[GhProcessResult]]


# ---------------------------------------------------------------------------
# Sync helpers (preserved API)
# ---------------------------------------------------------------------------


def _run_gh_sync(args: list[str], *, repo: str | None) -> str:
    command = ["gh"]
    if repo is not None:
        command += ["-R", repo]
    command += args
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=True,
        )
    except FileNotFoundError as error:
        raise GitHubClientError(
            "gh CLI not found in PATH; install it (https://cli.github.com) "
            "and authenticate with `gh auth login` before landing a run."
        ) from error
    except subprocess.CalledProcessError as error:
        raise GitHubClientError(
            f"`gh {' '.join(args[:2])}...` failed: "
            f"{error.stderr.strip() or error}"
        ) from error
    return result.stdout


def _refuse_if_secrets_found(field_name: str, text: str) -> None:
    matches = scan_text_for_secrets(text)
    if matches:
        locations = ", ".join(f"{m.secret_type} on line {m.line_number}" for m in matches)
        raise GitHubSecretScanError(
            f"refusing the PR call: {field_name} contains credential-shaped "
            f"value(s) ({locations}). Remove or redact them; the values "
            "themselves are deliberately not repeated here."
        )


def find_open_pull_request(
    branch: str,
    *,
    repo: str | None = None,
    base: str = _BASE_BRANCH,
) -> PullRequestInfo | None:
    """The open PR whose head is `branch`, or None when none exists."""
    out = _run_gh_sync(
        [
            "pr",
            "list",
            "--head",
            branch,
            "--base",
            base,
            "--state",
            "open",
            "--json",
            "number,state,url,title",
        ],
        repo=repo,
    )
    try:
        payload = json.loads(out)
    except json.JSONDecodeError as error:
        raise GitHubClientError(f"undecidable `gh pr list` output: {error}") from error
    if not isinstance(payload, list) or not payload:
        return None
    entry = payload[0]
    return PullRequestInfo(
        number=int(entry["number"]),
        state=str(entry["state"]),
        url=str(entry["url"]),
        title=str(entry.get("title", "")),
    )


def create_pull_request(
    *,
    title: str,
    body: str,
    base: str = _BASE_BRANCH,
    head: str,
    repo: str | None = None,
) -> PullRequestInfo:
    """Open one PR; refuses before any network call if title or body scans dirty."""
    _refuse_if_secrets_found("PR title", title)
    _refuse_if_secrets_found("PR body", body)
    out = _run_gh_sync(
        [
            "pr",
            "create",
            "--title",
            title,
            "--body",
            body,
            "--base",
            base,
            "--head",
            head,
        ],
        repo=repo,
    )
    url = out.strip().splitlines()[-1].strip() if out.strip() else ""
    created = find_open_pull_request(head, repo=repo, base=base)
    if created is None:
        raise GitHubClientError(
            f"`gh pr create` returned {url!r} but no open PR is visible for "
            f"head branch {head!r}; refusing to report an unverifiable PR."
        )
    return created


def get_pull_request_state(pr_id: int, *, repo: str | None = None) -> str:
    """The PR's state: exactly one of `OPEN`, `MERGED`, `CLOSED`."""
    out = _run_gh_sync(
        ["pr", "view", str(pr_id), "--json", "state"],
        repo=repo,
    )
    try:
        payload = json.loads(out)
    except json.JSONDecodeError as error:
        raise GitHubClientError(f"undecidable `gh pr view` output: {error}") from error
    state = payload.get("state") if isinstance(payload, dict) else None
    if not isinstance(state, str) or not state:
        raise GitHubClientError(
            f"`gh pr view` returned no usable state for PR {pr_id}: {payload!r}"
        )
    return state


def update_pull_request_description(
    pr_id: int,
    body: str,
    *,
    repo: str | None = None,
) -> None:
    """Replace the PR body; refuses before any network call if it scans dirty."""
    _refuse_if_secrets_found("PR body", body)
    _run_gh_sync(["pr", "edit", str(pr_id), "--body", body], repo=repo)


# ---------------------------------------------------------------------------
# Async client for guarded landing, remote cleanup, and spec branches
# ---------------------------------------------------------------------------


def _operation(arguments: list[str]) -> str:
    return " ".join(arguments[:2])


async def _run_gh_async(arguments: list[str]) -> GhProcessResult:
    """Run one `gh` invocation, killing it if it outlives the timeout."""
    process = await asyncio.create_subprocess_exec(
        "gh",
        *arguments,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout_bytes, stderr_bytes = await asyncio.wait_for(
            process.communicate(),
            timeout=_GH_TIMEOUT_SECONDS,
        )
    except TimeoutError:
        process.kill()
        await process.communicate()
        raise GitHubClientError(
            f"gh {_operation(arguments)} timed out after "
            f"{_GH_TIMEOUT_SECONDS} seconds.",
        ) from None

    if process.returncode is None:
        raise GitHubClientError(
            f"gh {_operation(arguments)} exited without a return code.",
        )
    return GhProcessResult(
        returncode=process.returncode,
        stdout=stdout_bytes.decode(),
        stderr=stderr_bytes.decode(),
    )


def _pr_url_from_stdout(stdout: str) -> str:
    lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    if not lines or not lines[-1].startswith("https://"):
        raise GitHubClientError(
            f"gh pr create did not return a pull request URL; stdout: {stdout!r}",
        )
    return lines[-1]


def repo_spec_from_origin_url(url: str) -> str:
    """owner/repo read from the remote URL's path — the one part every URL
    shape (plain SSH, SSH config alias such as `git@github.com-work:owner/repo.git`,
    and HTTPS) agrees on."""
    segments = [
        segment
        for segment in url.strip().replace(":", "/").removesuffix(".git").split("/")
        if segment
    ]
    if (
        len(segments) < _MIN_OWNER_REPO_SEGMENTS
        or "@" in segments[-2]
        or "@" in segments[-1]
    ):
        raise GitHubClientError(
            f"cannot read owner/repo from the origin remote URL: {url.strip()!r}",
        )
    return f"{segments[-2]}/{segments[-1]}"


def _resolve_repo_spec(explicit: str | None) -> str:
    if explicit is not None:
        return explicit
    git_executable = shutil.which("git")
    if git_executable is None:
        raise GitHubClientError(
            "cannot resolve the GitHub repository: git is not on PATH.",
        )
    completed = subprocess.run(
        [git_executable, "remote", "get-url", "origin"],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise GitHubClientError(
            "cannot resolve the GitHub repository: `git remote get-url origin` "
            f"failed ({completed.stderr.strip()}); run inside the checkout or "
            "pass repo_spec explicitly.",
        )
    return repo_spec_from_origin_url(completed.stdout)


class GithubPrClient:
    """Async `gh` client supporting guarded landing and conditional remote cleanup."""

    def __init__(
        self, runner: GhRunner | None = None, repo_spec: str | None = None
    ) -> None:
        self._run = runner or _run_gh_async
        self._repo_spec = _resolve_repo_spec(repo_spec)

    def _arguments(self, arguments: list[str]) -> list[str]:
        return [arguments[0], arguments[1], "-R", self._repo_spec, *arguments[2:]]

    async def _run_gh_successfully(self, arguments: list[str]) -> GhProcessResult:
        result = await self._run(self._arguments(arguments))
        if result.returncode != 0:
            raise GitHubClientError(
                f"gh {_operation(arguments)} failed "
                f"(exit {result.returncode}): {result.stderr.strip()}",
            )
        return result

    async def branch_numbers(self, branch: str) -> list[int]:
        result = await self._run_gh_successfully(
            [
                "pr",
                "list",
                "--head",
                branch,
                "--base",
                _BASE_BRANCH,
                "--state",
                "all",
                "--limit",
                "2",
                "--json",
                "number",
                "--jq",
                ".[].number",
            ]
        )
        return [int(line) for line in result.stdout.splitlines() if line.strip()]

    async def _api_lines(self, args: list[str]) -> list[str]:
        result = await self._run(["api", *args])
        if result.returncode:
            raise GitHubClientError(
                f"GitHub API request failed: {result.stderr.strip()}"
            )
        return result.stdout.splitlines()

    async def open_spec_branches(self) -> list[tuple[int, str]]:
        lines = await self._api_lines(
            [
                "--paginate",
                f"repos/{self._repo_spec}/pulls?state=open&base=main&per_page=100",
                "--jq",
                '.[] | select(.head.ref | startswith("agent/spec-")) | [.number,.head.ref] | @tsv',
            ]
        )
        result: list[tuple[int, str]] = []
        for line in lines:
            if not line.strip():
                continue
            number, branch = line.split("\t", 1)
            result.append((int(number), branch))
        return result

    async def changed_paths(self, number: int) -> list[str]:
        return await self._api_lines(
            [
                "--paginate",
                f"repos/{self._repo_spec}/pulls/{number}/files?per_page=100",
                "--jq",
                ".[].filename",
            ]
        )

    async def _branch_repository(self, branch: str) -> _BranchRepository:
        owner, name = self._repo_spec.split("/")
        lines = await self._api_lines(
            [
                "--hostname",
                "github.com",
                "graphql",
                "-f",
                "query=query($owner:String!,$name:String!,$branch:String!,$ref:String!){"
                "repository(owner:$owner,name:$name){id nameWithOwner defaultBranchRef{name} "
                "ref(qualifiedName:$ref){target{oid} associatedPullRequests(states:[OPEN],first:1){totalCount}} "
                "pullRequests(states:[OPEN],baseRefName:$branch,first:1){totalCount}}}",
                "-f",
                f"owner={owner}",
                "-f",
                f"name={name}",
                "-f",
                f"branch={branch}",
                "-f",
                f"ref=refs/heads/{branch}",
                "--jq",
                ".data.repository",
            ]
        )
        repo = _BranchRepository.from_json("\n".join(lines))
        if repo.nameWithOwner.casefold() != self._repo_spec.casefold():
            raise GitHubClientError(
                "GitHub returned a different repository for branch cleanup"
            )
        return repo

    async def reconcile_branch_deletion(
        self, attempt: BranchDeletionAttempt
    ) -> RemoteCleanup:
        """Verify state after an earlier conditional branch deletion attempt."""
        try:
            current = await self._branch_repository(attempt.branch)
        except (OSError, ValueError, GitHubClientError) as exc:
            return RemoteCleanup(
                status="unconfirmed",
                reason=f"Cannot verify the earlier deletion attempt: {exc}",
            )
        if current.id != attempt.repository_id:
            return RemoteCleanup(
                status="unconfirmed",
                reason="Repository identity changed since the earlier deletion attempt",
            )
        if current.ref is None:
            return RemoteCleanup(
                status="absent",
                reason="Branch confirmed absent after an earlier deletion attempt",
            )
        return RemoteCleanup(
            status="retained",
            reason="Branch present after an earlier deletion attempt; preserved on retry",
        )

    async def delete_merged_branch(
        self,
        pr: LandingPullRequest,
        record_attempt: Callable[[BranchDeletionAttempt], None],
    ) -> RemoteCleanup:
        """Pin the mutation to one repository node, full ref, and merged commit."""
        branch = pr.headRefName
        if (
            pr.state != "MERGED"
            or pr.baseRefName != _BASE_BRANCH
            or pr.isCrossRepository
            or pr.mergeCommit is None
            or not branch.startswith(("agent/", "plan/", "sdd/"))
            or pr.url.casefold()
            != f"https://github.com/{self._repo_spec}/pull/{pr.number}".casefold()
        ):
            raise GitHubClientError(
                "Cannot verify a merged, same-repository managed branch to main"
            )
        repo = await self._branch_repository(branch)
        if repo.ref is None:
            return RemoteCleanup(
                status="absent", reason="Branch already absent from GitHub"
            )
        if repo.ref.oid != pr.headRefOid:
            return RemoteCleanup(
                status="retained", reason="Remote head differs from the merged PR head"
            )
        if repo.default_branch == branch:
            return RemoteCleanup(status="retained", reason="Repository default branch")
        if repo.ref.associated_open_prs or repo.base_open_prs:
            return RemoteCleanup(
                status="retained", reason="Branch is the head or base of an open PR"
            )
        protected = await self._api_lines(
            [
                "--hostname",
                "github.com",
                f"repos/{self._repo_spec}/branches/{quote(branch, safe='')}",
                "--jq",
                ".protected",
            ]
        )
        if protected == ["true"]:
            return RemoteCleanup(status="retained", reason="GitHub protected branch")
        if protected != ["false"]:
            raise GitHubClientError("Cannot verify GitHub branch protection")
        attempt = BranchDeletionAttempt(repository_id=repo.id, branch=branch)
        record_attempt(attempt)
        try:
            confirmation = await self._api_lines(
                [
                    "--hostname",
                    "github.com",
                    "graphql",
                    "-f",
                    "query=mutation($repository:ID!,$ref:GitRefname!,$head:GitObjectID!,$receipt:String!){"
                    "updateRefs(input:{repositoryId:$repository,clientMutationId:$receipt,"
                    'refUpdates:[{name:$ref,beforeOid:$head,afterOid:"0000000000000000000000000000000000000000"}]}){clientMutationId}}',
                    "-f",
                    f"repository={repo.id}",
                    "-f",
                    f"ref=refs/heads/{branch}",
                    "-f",
                    f"head={pr.headRefOid}",
                    "-f",
                    f"receipt={pr.headRefOid}",
                    "--jq",
                    ".data.updateRefs.clientMutationId",
                ]
            )
            if confirmation != [pr.headRefOid]:
                raise GitHubClientError(
                    "GitHub did not acknowledge the conditional branch deletion"
                )
        except (OSError, ValueError, GitHubClientError) as exc:
            observed = await self.reconcile_branch_deletion(attempt)
            observed.reason = f"{exc}. {observed.reason}"
            return observed
        return RemoteCleanup(
            status="deleted", reason="Deleted the merged PR head from GitHub"
        )

    async def _queue(self, number: int) -> tuple[str, str]:
        owner, name = self._repo_spec.split("/")
        lines = await self._api_lines(
            [
                "graphql",
                "-f",
                "query=query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name){pullRequest(number:$number){id isInMergeQueue isMergeQueueEnabled}}}",
                "-f",
                f"owner={owner}",
                "-f",
                f"name={name}",
                "-F",
                f"number={number}",
                "--jq",
                '.data.repository.pullRequest | [.id, (if .isInMergeQueue then "pending" elif .isMergeQueueEnabled then "required" else "direct" end)] | @tsv',
            ]
        )
        fields = lines[0].split("\t") if len(lines) == 1 else []
        if (
            len(fields) != 2
            or not fields[0]
            or fields[1] not in {"pending", "required", "direct"}
        ):
            raise GitHubClientError(
                f"Cannot establish merge queue state for PR #{number}"
            )
        return fields[0], fields[1]

    async def inspect_landing(self, number: int) -> LandingPullRequest:
        result = await self._run_gh_successfully(
            [
                "pr",
                "view",
                str(number),
                "--json",
                ",".join(LandingPullRequest._JSON_FIELDS),
            ]
        )
        pr = LandingPullRequest.from_json(result.stdout)
        if len(pr.files) < pr.changedFiles:
            lines = await self._api_lines(
                [
                    "--paginate",
                    f"repos/{self._repo_spec}/pulls/{number}/files?per_page=100",
                    "--jq",
                    ".[].filename",
                ]
            )
            pr = replace(pr, files=[ChangedFile(path=p) for p in lines if p.strip()])
        if (
            pr.number != number
            or pr.url.lower()
            != f"https://github.com/{self._repo_spec}/pull/{number}".lower()
            or pr.baseRefName != _BASE_BRANCH
            or pr.isCrossRepository
            or pr.state not in {"OPEN", "MERGED"}
            or pr.isDraft
            or len(pr.files) != pr.changedFiles
        ):
            raise GitHubClientError(
                f"PR #{number}: cannot verify a complete, same-repository PR to main ({pr.state})"
            )
        return pr

    async def land_expected_head(self, number: int, head: str) -> LandingPullRequest:
        """Condition the only remote write on the exact approved revision."""
        pr = await self.inspect_landing(number)
        if not _SHA40_RE.fullmatch(head) or pr.headRefOid != head:
            raise GitHubClientError(
                f"PR #{number} head differs from the authorized revision"
            )
        if pr.state == "OPEN" and pr.autoMergeRequest is None:
            node, queue = await self._queue(number)
            if queue == "pending":
                raise GitHubClientError(f"PR #{number}: merge queue pending")
            if queue == "required":
                await self._api_lines(
                    [
                        "graphql",
                        "-f",
                        "query=mutation($id:ID!,$head:GitObjectID!){enqueuePullRequest(input:{pullRequestId:$id,expectedHeadOid:$head}){mergeQueueEntry{id}}}",
                        "-f",
                        f"id={node}",
                        "-f",
                        f"head={head}",
                    ]
                )
                raise GitHubClientError(
                    f"PR #{number}: submitted the verified head to the merge queue"
                )
            try:
                await self._run_gh_successfully(
                    [
                        "pr",
                        "merge",
                        str(number),
                        "--squash",
                        "--match-head-commit",
                        head,
                    ]
                )
            except GitHubClientError:
                pr = await self.inspect_landing(number)
                if pr.state != "MERGED":
                    raise
            else:
                pr = await self.inspect_landing(number)
        if pr.headRefOid != head or pr.state != "MERGED" or pr.mergeCommit is None:
            raise GitHubClientError(
                f"PR #{number}: merge pending or changed head; checkout retained"
            )
        return pr

    async def find_open_pull_request(self, branch: str) -> str | None:
        result = await self._run_gh_successfully(
            [
                "pr",
                "list",
                "--head",
                branch,
                "--state",
                "open",
                "--json",
                "url,state",
            ],
        )
        raw: Any = json.loads(result.stdout)
        if not isinstance(raw, list):
            raise GitHubClientError("undecidable `gh pr list` payload")
        for entry in raw:
            if (
                isinstance(entry, dict)
                and entry.get("state") == OPEN_PULL_REQUEST_STATE
                and isinstance(entry.get("url"), str)
                and entry["url"].strip()
            ):
                return entry["url"].strip()
        return None

    async def create_pull_request(
        self,
        branch: str,
        title: str,
        description: str,
    ) -> str:
        _refuse_if_secrets_found("title", title)
        _refuse_if_secrets_found("description", description)
        result = await self._run_gh_successfully(
            [
                "pr",
                "create",
                "--base",
                _BASE_BRANCH,
                "--head",
                branch,
                "--title",
                title,
                "--body",
                description,
            ],
        )
        return _pr_url_from_stdout(result.stdout)

    async def update_pull_request_description(
        self,
        pr_id: str,
        description: str,
    ) -> None:
        _refuse_if_secrets_found("description", description)
        await self._run_gh_successfully(["pr", "edit", pr_id, "--body", description])

    async def get_pull_request_state(self, pr_id: str) -> str:
        result = await self._run_gh_successfully(
            ["pr", "view", pr_id, "--json", "state"]
        )
        payload = json.loads(result.stdout)
        if not isinstance(payload, dict) or not isinstance(payload.get("state"), str):
            raise GitHubClientError(f"undecidable `gh pr view` payload for {pr_id}")
        return payload["state"].strip()
