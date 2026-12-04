"""Preflight the complete group against its proposed main contents before landing any PR."""

from __future__ import annotations

import json
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from agentic_workflows.design_records import parse_spec
from agentic_workflows.file_io import write_text_atomic
from agentic_workflows.github_client import GithubPrClient
from agentic_workflows.implement_run.admission import MAX_SPECS, Admission, admit
from agentic_workflows.spec_workflow.bundle import (
    Bundle,
    BundleError,
    approved_digest,
    canonical,
)
from agentic_workflows.spec_workflow.landing import land, sync_main, verify_bundle
from agentic_workflows.spec_workflow.remote_cleanup import LandedPullRequest
from agentic_workflows.spec_workflow.repository import Repository, git


def select(paths: list[str], bundles: list[Bundle]) -> list[Bundle]:
    if not 1 <= len(paths) <= MAX_SPECS or len(set(paths)) != len(paths):
        raise BundleError(f"Select 1 to {MAX_SPECS} distinct spec paths")
    chosen: dict[str, Bundle] = {}
    for path in paths:
        if canonical(path).parent != Path("docs/specs") or Path(path).suffix != ".md":
            raise BundleError(f"Expected a canonical spec path: {path}")
        matches = [
            bundle for bundle in bundles if not bundle.closed and path in bundle.members
        ]
        if len(matches) > 1:
            raise BundleError(f"Competing authoring sessions for {path}")
        if matches:
            bundle = matches[0]
            if not bundle.head or not bundle.pr:
                raise BundleError(
                    f"Authoring session is not sealed: {', '.join(bundle.members)}"
                )
            chosen[bundle.session] = bundle
    return list(chosen.values())


def preflight(
    repo: Repository, paths: list[str], bundles: list[Bundle], target: Path
) -> dict[str, str]:
    main = git(repo.main, "rev-parse", "refs/remotes/origin/main").decode().strip()
    overlays: dict[str, str] = {}
    for bundle in bundles:
        for name in bundle.files:
            if name in overlays:
                raise BundleError(f"Overlapping spec publications: {name}")
            overlays[name] = bundle.head

    def materialize(name: str) -> bytes:
        local = target / canonical(name)
        data = git(repo.main, "show", f"{overlays.get(name, main)}:{name}")
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_bytes(data)
        return data

    expected: dict[str, str] = {}
    for path in paths:
        data = materialize(path)
        expected[path] = approved_digest(data)
        spec = parse_spec(path, data.decode())
        for linked in [*spec.depends_on, *(note.note_path for note in spec.realizes)]:
            materialize(linked)
    for name in (
        git(repo.main, "ls-tree", "-rz", "--name-only", main, "--", "docs/runs")
        .decode()
        .split("\0")
    ):
        if name.endswith("/tasks.md"):
            materialize(name)
    admit(target, list(map(Path, paths)))
    return expected


@dataclass(frozen=True)
class Claim:
    owner: str
    mode: Literal["implement", "lean"]
    paths: list[str]

    def to_dict(self) -> dict[str, object]:
        return {"owner": self.owner, "mode": self.mode, "paths": list(self.paths)}

    @classmethod
    def from_payload(cls, data: object) -> Claim:
        if not isinstance(data, dict):
            raise BundleError("Claim must be a JSON object")
        owner = data.get("owner")
        mode = data.get("mode")
        paths = data.get("paths")
        if (
            not isinstance(owner, str)
            or mode not in ("implement", "lean")
            or not isinstance(paths, list)
            or not all(isinstance(p, str) for p in paths)
        ):
            raise BundleError("Malformed build claim")
        return cls(owner=owner, mode=mode, paths=list(paths))


@dataclass
class Claims:
    root: dict[str, Claim] = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps({k: v.to_dict() for k, v in self.root.items()})

    @classmethod
    def from_json(cls, raw: bytes | str) -> Claims:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise BundleError("Build claims ledger must be a JSON object")
        return cls(root={k: Claim.from_payload(v) for k, v in data.items()})


def checked_claims(
    ledger: Path, paths: list[str], owner: str, mode: Literal["implement", "lean"]
) -> tuple[Claims, Claim]:
    if not owner.strip():
        raise BundleError("A stable session owner is required for build admission")
    claims = Claims.from_json(ledger.read_bytes()) if ledger.exists() else Claims({})
    claim = Claim(owner=owner, mode=mode, paths=sorted(paths))
    for path in paths:
        previous = claims.root.get(path)
        if previous and previous != claim:
            raise BundleError(
                f"{path} already claimed by {previous.owner} in {previous.mode} mode for {previous.paths}"
            )
    return claims, claim


def require_claim(
    repo: Repository, paths: list[str], owner: str, mode: Literal["implement", "lean"]
) -> Claims:
    claims, claim = checked_claims(repo.state / "build-claims.json", paths, owner, mode)
    if not paths or not all(claims.root.get(path) == claim for path in paths):
        raise BundleError(
            "No complete build claim for this owner, mode and exact group"
        )
    return claims


def release_claim(
    repo: Repository, paths: list[str], owner: str, mode: Literal["implement", "lean"]
) -> None:
    claims = require_claim(repo, paths, owner, mode)
    for path in paths:
        del claims.root[path]
    write_text_atomic(repo.state / "build-claims.json", claims.to_json())


async def handoff(
    repo: Repository,
    client: GithubPrClient,
    paths: list[str],
    report_landed: Callable[[LandedPullRequest], None],
    *,
    owner: str,
    mode: Literal["implement", "lean"],
) -> Admission:
    ledger = repo.state / "build-claims.json"
    claims, claim = checked_claims(ledger, paths, owner, mode)
    known = repo.bundles()
    bundles = select(paths, known)
    bindings = {(b.pr, b.branch) for b in bundles}
    for number, branch in await client.open_spec_branches():
        if repo.is_author_branch(branch) and (number, branch) not in bindings:
            overlap = set(paths).intersection(await client.changed_paths(number))
            if overlap:
                raise BundleError(
                    f"Missing or competing authoring receipt for #{number}: {sorted(overlap)}"
                )
    git(repo.main, "fetch", "origin", "main")
    for bundle in bundles:
        if bundle.pr is None:
            raise BundleError("Missing PR binding")
        verify_bundle(repo, await client.inspect_landing(bundle.pr), bundle)
    with tempfile.TemporaryDirectory(prefix="spec-admit-") as directory:
        expected = preflight(repo, paths, bundles, Path(directory))
    for bundle in bundles:
        if bundle.pr is not None:
            report_landed(await land(repo, client, bundle.pr, bundle.head))
    if not bundles:
        sync_main(repo, None)
    for name, digest in expected.items():
        if approved_digest((repo.main / name).read_bytes()) != digest:
            raise BundleError(f"Landed main differs from approved {name}")
    admitted = admit(repo.main, list(map(Path, paths)))
    for path in paths:
        claims.root[path] = claim
    write_text_atomic(ledger, claims.to_json())
    return admitted
