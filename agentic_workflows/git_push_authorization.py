"""Authorization for the one `git push` shape this workflow can ever run.

Two chains, split by who owns the branch. A branch in a namespace the build
workflow owns (`plan/`, `sdd/`) is pushed only on a plan run's record. Any
other branch (including `agent/`) is pushed on facts the guard reads from git
itself at push time, so no agent needs a record to publish its own work: the
branch is the one checked out here, HEAD is not a checkpoint commit, and no
commit the push would publish adds a credential-shaped value.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from agentic_workflows.git_checkout_resolution import main_checkout_root
from agentic_workflows.git_commit_verify_policy import is_checkpoint_commit_subject
from agentic_workflows.plan_run_state import (
    PlanRunState,
    parse_plan_run_state,
    record_path_for_branch,
)

if TYPE_CHECKING:
    from agentic_workflows.secret_scan import SecretMatch

# The protected default branch a push may never target.
DEFAULT_BRANCH = "main"

# Branch namespaces the build workflow owns. A push of one needs a run's
# record; force-deleting one is the workflow's own cleanup, and force-deleting
# anything else destroys someone else's work.
AGENT_BRANCH_PREFIXES = ("plan/", "sdd/")

# The namespace an agent session's own branch lives in. Its push is a session
# push (no run record), but force-deleting it after a squash merge is cleanup.
SESSION_BRANCH_PREFIX = "agent/"
FORCE_DELETABLE_BRANCH_PREFIXES = (*AGENT_BRANCH_PREFIXES, SESSION_BRANCH_PREFIX)

# Bounds on a session push's reads; each fails closed rather than letting the
# hook's own timeout decide.
_BRANCH_READ_TIMEOUT_SECONDS = 5
_OUTGOING_READ_TIMEOUT_SECONDS = 30
_OUTGOING_PATCH_LINE_LIMIT = 50_000

# Exact token count of the only legitimate push form,
# `git push -u origin HEAD:<branch>` -> ["-u", "origin", "HEAD:<branch>"].
_CANONICAL_PUSH_ARG_COUNT = 3

# A bare trailing output-redirect operator (`>`, `>>`, `1>`, `2>`, `2>>`, ...);
# the shell consumes it (for `2>&1`, splitting `&1` into its own segment)
# before git ever sees argv, so a push's recognized shape cannot depend on it.
_TRAILING_REDIRECT_OPERATOR = re.compile(r"^\d*>{1,2}$")


def _parse_canonical_push_branch(args: list[str]) -> str | None:
    """Return `<branch>` only for the single legitimate push shape,
    `git push -u origin HEAD:<branch>` (exactly `["-u", "origin",
    "HEAD:<non-empty>"]`)."""

    core, tail = args[:_CANONICAL_PUSH_ARG_COUNT], args[_CANONICAL_PUSH_ARG_COUNT:]
    if len(core) != _CANONICAL_PUSH_ARG_COUNT or core[0] != "-u" or core[1] != "origin":
        return None
    if tail and not all(_TRAILING_REDIRECT_OPERATOR.match(token) for token in tail):
        return None

    prefix = "HEAD:"
    if not core[2].startswith(prefix):
        return None

    branch = core[2][len(prefix) :]
    return branch or None


def _resolve_pushed_head_sha(
    location: Path,
    rev_parse_head: Callable[[Path], str | None] | None,
) -> str | None:
    """Resolve the commit `HEAD` points at in `location` — the commit a push
    would send. Fails closed (None) on missing git, OS error, timeout, or
    non-zero exit."""

    if rev_parse_head is not None:
        return rev_parse_head(location)

    git_executable = shutil.which("git")
    if git_executable is None:
        return None

    try:
        result = subprocess.run(
            [git_executable, "rev-parse", "HEAD"],
            cwd=location,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None

    if result.returncode != 0:
        return None

    return result.stdout.strip()


def _recorded_commit_established(
    location: Path,
    sha: str,
    sha_resolves: Callable[[Path, str], bool] | None,
) -> bool:
    """True when a recorded SHA names a commit that exists in the repository at
    `location`. Refuses values starting with `-` before any resolution attempt."""

    if sha.startswith("-"):
        return False

    if sha_resolves is not None:
        return sha_resolves(location, sha)

    git_executable = shutil.which("git")
    if git_executable is None:
        return False

    try:
        result = subprocess.run(
            [git_executable, "cat-file", "-e", f"{sha}^{{commit}}"],
            cwd=location,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False

    return result.returncode == 0


def _record_establishment_reason(
    record: PlanRunState,
    location: Path,
    sha_resolves: Callable[[Path, str], bool] | None,
) -> str:
    """Denial reason for the first recorded fact that fails to establish, or
    "" when all stand."""

    if not record.verify_status_sha:
        return "push denied: this round's record carries no verify-status SHA"
    if not record.secret_scan_clean_sha:
        return "push denied: this round's record carries no secret-scan-clean SHA"

    if not _recorded_commit_established(
        location, record.verify_status_sha, sha_resolves
    ):
        return (
            "push denied: this round's verify-status SHA does not resolve to "
            "a commit in this repository"
        )
    if not _recorded_commit_established(
        location, record.secret_scan_clean_sha, sha_resolves
    ):
        return (
            "push denied: this round's secret-scan-clean SHA does not resolve "
            "to a commit in this repository"
        )

    return ""


def _read_branch_record(
    record_path: Path,
    branch: str,
) -> tuple[PlanRunState | None, str]:
    """The plan-run record for `branch`, or `(None, reason)` on any read/parse
    or branch mismatch failure."""

    try:
        record_text = record_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None, "push denied: branch not recorded as owned by an active run"
    except UnicodeDecodeError:
        return None, (
            "push denied: the plan-run record for this branch is not valid UTF-8 text"
        )
    except (OSError, ValueError) as read_error:
        return None, (
            "push denied: the plan-run record for this branch could not be read "
            f"({type(read_error).__name__})"
        )
    record = parse_plan_run_state(record_text)
    if record is None:
        return None, (
            "push denied: the plan-run record for this branch exists but "
            "could not be parsed"
        )
    if record.branch != branch:
        return None, (
            "push denied: the plan-run record for this branch names a different branch"
        )
    return record, ""


def _git_output(location: Path, *args: str, timeout_seconds: int) -> str | None:
    """stdout of `git <args>` run in `location`. None on missing git, OS error,
    timeout, or non-zero exit, so every caller fails closed."""

    git_executable = shutil.which("git")
    if git_executable is None:
        return None

    try:
        result = subprocess.run(
            [git_executable, *args],
            cwd=location,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None

    if result.returncode != 0:
        return None

    return result.stdout


def _commit_and_file_of(patch: str, line_number: int) -> tuple[str, str]:
    """The commit and file a 1-indexed line of `git log -p` output belongs to,
    read from the nearest `commit` and `+++ b/` headers above it."""

    commit = ""
    path = ""
    for index, line in enumerate(patch.splitlines(), start=1):
        if index > line_number:
            break
        if line.startswith("commit "):
            commit = line.removeprefix("commit ")[:12]
        elif line.startswith("+++ b/"):
            path = line.removeprefix("+++ b/")
    return commit, path


def _credential_denial_reason(patch: str, matches: list[SecretMatch]) -> str:
    """Names the first credential-shaped value's type, file and commit and the
    count of the rest — never the value, which `SecretMatch` does not carry."""

    first = matches[0]
    commit, path = _commit_and_file_of(patch, first.line_number)
    more = f" (and {len(matches) - 1} more)" if len(matches) > 1 else ""
    return (
        f"push denied: this push would publish a credential-shaped value "
        f"({first.secret_type}) added in {path} by commit {commit}{more}; remove "
        "it from every outgoing commit — the value is not shown here"
    )


def _session_push_denial_reason(branch: str, location: Path | None) -> str:
    """Denial reason for a push of a branch no plan run owns, or "" when the
    guard establishes all facts itself: `branch` is checked out at `location`,
    HEAD is not an unverified checkpoint commit, and no commit between
    `origin/main` and HEAD adds a credential-shaped value."""

    if location is None:
        return "push denied: could not resolve the checkout being pushed from"

    checked_out = _git_output(
        location,
        "rev-parse",
        "--abbrev-ref",
        "HEAD",
        timeout_seconds=_BRANCH_READ_TIMEOUT_SECONDS,
    )
    if checked_out is None:
        return "push denied: could not resolve the branch checked out here"
    checked_out = checked_out.strip()
    if checked_out == "HEAD":
        return (
            "push denied: no branch is checked out here (detached HEAD), so "
            "there is no branch to push"
        )
    if checked_out != branch:
        return (
            "push denied: only the branch checked out here can be pushed "
            f"({checked_out} is checked out; the push names {branch})"
        )

    head_subject = _git_output(
        location,
        "log",
        "-1",
        "--format=%s",
        "HEAD",
        timeout_seconds=_BRANCH_READ_TIMEOUT_SECONDS,
    )
    if head_subject is None:
        return "push denied: could not read the tip commit subject at HEAD"
    head_subject = head_subject.strip()
    if is_checkpoint_commit_subject(head_subject):
        return (
            f"push denied: HEAD is an unverified checkpoint commit ({head_subject!r}); "
            "make a final commit without --no-verify before pushing"
        )

    base = f"origin/{DEFAULT_BRANCH}"
    patch = _git_output(
        location,
        "log",
        "-p",
        "--no-color",
        "--no-ext-diff",
        "--no-textconv",
        "--src-prefix=a/",
        "--dst-prefix=b/",
        "--format=commit %H",
        f"{base}..HEAD",
        timeout_seconds=_OUTGOING_READ_TIMEOUT_SECONDS,
    )
    if patch is None:
        return (
            f"push denied: could not read what this branch adds over {base}, so "
            "its commits cannot be scanned for credentials (run `git fetch`?)"
        )
    if patch.count("\n") > _OUTGOING_PATCH_LINE_LIMIT:
        return (
            f"push denied: this branch adds more than {_OUTGOING_PATCH_LINE_LIMIT} "
            f"patch lines over {base}, which cannot be scanned within the hook's "
            "time budget (run `git fetch` if origin/main is stale, else push by hand)"
        )

    # Load lazily: this module runs on every Bash hook, while secret scanning
    # is needed only on a session push.
    from agentic_workflows.secret_scan import (  # noqa: PLC0415  # LEGIT_BOUNDARY: lazy import, hook latency
        scan_diff_for_secrets,
    )

    matches = scan_diff_for_secrets(patch)
    if matches:
        return _credential_denial_reason(patch, matches)

    return ""


def push_denial_reason(
    args: list[str],
    effective_location: Path | None,
    rev_parse_head: Callable[[Path], str | None] | None,
    sha_resolves: Callable[[Path, str], bool] | None,
) -> str:
    """Authorization chain for `git push`. Returns "" only for the canonical
    form on a non-default branch, split by branch ownership: build-workflow
    branches (`AGENT_BRANCH_PREFIXES`) require an active plan-run record with
    matching verify and secret-scan SHAs; other branches (including `agent/`)
    are authorized by `_session_push_denial_reason`."""

    branch = _parse_canonical_push_branch(args)
    if branch is None:
        return (
            "push denied: not the canonical push form "
            "(git push -u origin HEAD:<branch>)"
        )
    if branch == DEFAULT_BRANCH:
        return "push denied: cannot push to main"
    if not branch.startswith(AGENT_BRANCH_PREFIXES):
        return _session_push_denial_reason(branch, effective_location)

    main_root = main_checkout_root(effective_location)
    if main_root is None:
        return "push denied: could not resolve main checkout location"

    record_path = main_root / record_path_for_branch(branch)
    record, read_reason = _read_branch_record(record_path, branch)
    if record is None:
        return read_reason

    if record.status != "InProgress":
        return (
            "push denied: this branch's plan run is finished, so its record "
            "no longer authorizes a push"
        )

    if effective_location is None:
        return "push denied: could not resolve the commit being pushed"

    establishment = _record_establishment_reason(
        record, effective_location, sha_resolves
    )
    if establishment:
        return establishment

    pushed_sha = _resolve_pushed_head_sha(effective_location, rev_parse_head)
    if pushed_sha is None:
        return "push denied: could not resolve the commit being pushed"

    if pushed_sha != record.verify_status_sha:
        return (
            "push denied: pushed commit does not match this round's verify-status SHA"
        )
    if pushed_sha != record.secret_scan_clean_sha:
        return (
            "push denied: pushed commit does not match this round's "
            "secret-scan-clean SHA"
        )

    return ""
