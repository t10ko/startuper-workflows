"""Share one durable authoring receipt across the repository's linked checkouts."""

from __future__ import annotations

import asyncio
import hashlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

from agentic_workflows.file_io import write_text_atomic
from agentic_workflows.git_checkout_resolution import AGENT_WORKTREE_ROOT
from agentic_workflows.github_client import GithubPrClient, repo_spec_from_origin_url
from agentic_workflows.spec_workflow.bundle import Bundle, BundleError, approved_digest
from agentic_workflows.worktree_capacity import (
    capacity_lock,
    load_leases,
    parse_worktree_list,
)


def git(root: Path, *args: str) -> bytes:
    executable = shutil.which("git")
    if not executable:
        raise BundleError("Git executable is unavailable")
    result = subprocess.run(
        [executable, *args], cwd=root, capture_output=True, check=False
    )
    if result.returncode:
        raise BundleError(
            result.stderr.decode(errors="replace").strip() or f"git {args[0]} failed"
        )
    return result.stdout


class Repository:
    def __init__(self, cwd: Path) -> None:
        self.cwd = cwd.resolve()
        self.main = parse_worktree_list(
            git(cwd, "worktree", "list", "--porcelain").decode()
        )[0].path
        common = (
            git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")
            .decode()
            .strip()
        )
        self.state = Path(common) / "spec-bundles"

    @staticmethod
    def is_author_branch(branch: str) -> bool:
        return re.fullmatch(r"agent/spec-[0-9a-f]{24}", branch) is not None

    def path(self, session: str) -> Path:
        if not session.strip():
            raise BundleError("The outer session ID is required")
        key = hashlib.sha256(session.encode()).hexdigest()
        return self.state / f"spec-{key[:24]}.json"

    def bundles(self) -> list[Bundle]:
        if not self.state.is_dir():
            return []
        return [
            Bundle.from_json(path.read_bytes())
            for path in self.state.glob("spec-*.json")
        ]

    def save(self, bundle: Bundle) -> None:
        write_text_atomic(self.path(bundle.session), bundle.to_json())

    def tree(self, bundle: Bundle) -> Path:
        return self.main / AGENT_WORKTREE_ROOT / self.path(bundle.session).stem

    def start(self, session: str) -> Path:
        path = self.path(session)
        with capacity_lock(self.state / "publication.lock"):
            if path.exists():
                bundle = Bundle.from_json(path.read_bytes())
                if bundle.closed:
                    raise BundleError("Session publication has already landed")
            else:
                origin = git(self.main, "remote", "get-url", "origin").decode().strip()
                bundle = Bundle(
                    session=session,
                    branch=f"agent/{path.stem}",
                    repository=repo_spec_from_origin_url(origin),
                )
                if (
                    git(self.main, "branch", "--list", bundle.branch)
                    or self.tree(bundle).exists()
                ):
                    raise BundleError(
                        f"Unbound existing branch or worktree: {bundle.branch}"
                    )
                git(self.main, "fetch", "origin", "main")
                self.save(bundle)
            tree = self.tree(bundle)
            if not tree.exists():
                if not git(self.main, "branch", "--list", bundle.branch):
                    git(self.main, "branch", bundle.branch, "refs/remotes/origin/main")
                subprocess.run(
                    [
                        sys.executable,
                        "-B",
                        str(self.main / ".agents/scripts/worktree_acquire.py"),
                        "acquire",
                        "--name",
                        tree.name,
                        "--branch",
                        bundle.branch,
                        "--run",
                        bundle.branch,
                        "--authoring",
                    ],
                    cwd=self.main,
                    check=True,
                    stdout=subprocess.DEVNULL,
                )
            self.require_tree(bundle, tree)
            return tree

    def require_tree(self, bundle: Bundle, tree: Path) -> None:
        leases = load_leases(self.tree(bundle).parent / "leases.json")
        lease = leases.leases.get(str(tree.resolve())) or leases.leases.get(str(tree))
        if (
            tree.resolve() != self.tree(bundle).resolve()
            or not lease
            or lease.run_id != bundle.branch
            or (git(tree, "branch", "--show-current").decode().strip() != bundle.branch)
        ):
            raise BundleError(
                f"Missing matching checkout, branch or lease for {bundle.session}"
            )

    def _seal(
        self, bundle: Bundle, number: int | None, client: GithubPrClient | None
    ) -> None:
        if not number or number < 1 or bundle.pr not in (None, number):
            raise BundleError("Expected this session's sole PR number")
        if git(self.cwd, "status", "--porcelain"):
            raise BundleError("Commit the approved files before sealing")
        files = git(
            self.cwd, "diff", "--no-renames", "--name-only", "-z", "origin/main...HEAD"
        )
        bundle.files = files.decode().split("\0")[:-1]
        bundle.validate_files(bundle.files)
        for member_spec, member in bundle.members.items():
            if (
                approved_digest(git(self.cwd, "show", f"HEAD:{member_spec}"))
                != member.approved
            ):
                raise BundleError(
                    f"{member_spec}: committed content differs from approval"
                )
        bundle.head = git(self.cwd, "rev-parse", "HEAD").decode().strip()
        remote = asyncio.run((client or GithubPrClient()).inspect_landing(number))
        if (
            remote.state != "OPEN"
            or remote.headRefName != bundle.branch
            or remote.headRefOid != bundle.head
            or remote.url.lower()
            != f"https://github.com/{bundle.repository}/pull/{number}".lower()
            or sorted(file.path for file in remote.files) != sorted(bundle.files)
        ):
            raise BundleError(
                f"Published PR #{number} does not match the completed bundle"
            )
        bundle.pr = number

    def author(
        self,
        session: str,
        action: str,
        spec: str,
        paths: list[str],
        number: int | None,
        writer: str,
        client: GithubPrClient | None = None,
    ) -> None:
        with capacity_lock(self.state / "publication.lock"):
            bundle = Bundle.from_json(self.path(session).read_bytes())
            self.require_tree(bundle, self.cwd)
            if bundle.closed:
                raise BundleError("The publication has landed")
            if action == "claim":
                for value in (spec, *paths):
                    target = self.cwd / value
                    if target.resolve() != target.absolute():
                        raise BundleError(
                            f"Symlinked or noncanonical writer path: {value}"
                        )
                bundle.claim(spec, paths, writer)
            elif action == "review":
                bundle.review(self.cwd, spec)
            elif action == "approve":
                bundle.approve(self.cwd, spec)
            elif action == "seal":
                self._seal(bundle, number, client)
            else:
                raise BundleError(f"Unknown authoring action: {action}")
            self.save(bundle)
