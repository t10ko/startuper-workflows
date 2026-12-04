"""Command entry point for spec authoring, landing and build handoff."""

from __future__ import annotations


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

import argparse
import asyncio
import subprocess
import sys
from pathlib import Path

from agentic_workflows.github_client import GithubPrClient, GithubPrClientError
from agentic_workflows.implement_run.admission import Refusal
from agentic_workflows.spec_workflow.handoff import (
    handoff,
    release_claim,
    require_claim,
)
from agentic_workflows.spec_workflow.landing import land, resolve
from agentic_workflows.spec_workflow.remote_cleanup import LandedPullRequest
from agentic_workflows.spec_workflow.repository import Repository
from agentic_workflows.worktree_capacity import capacity_lock


def report_landed(pr: LandedPullRequest) -> None:
    sys.stdout.write(pr.to_json() + "\n")
    sys.stdout.flush()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    for action in ("start", "claim", "review", "approve", "seal"):
        command = subs.add_parser(action)
        command.add_argument("--session", required=True)
        if action in {"claim", "review", "approve"}:
            command.add_argument("--spec", required=True)
        if action == "claim":
            command.add_argument("--path", action="append", default=[])
            command.add_argument("--writer", required=True)
        if action == "seal":
            command.add_argument("--pr", type=int, required=True)
    for action in ("handoff", "check-claim", "release-claim"):
        build = subs.add_parser(action)
        build.add_argument("--spec", action="append", required=True)
        build.add_argument("--owner", required=True)
        build.add_argument("--mode", choices=("implement", "lean"), required=True)
    landing = subs.add_parser("land")
    landing.add_argument("--pr", type=int)
    landing.add_argument("--bound-pr", type=int)
    landing.add_argument("--expected-head")
    args = parser.parse_args()
    try:
        repo = Repository(Path.cwd())
        if args.action == "check-claim":
            with capacity_lock(repo.state / "publication.lock"):
                require_claim(repo, args.spec, args.owner, args.mode)
            sys.stdout.write("Matched the admitted build claim\n")
        elif args.action == "release-claim":
            with capacity_lock(repo.state / "publication.lock"):
                release_claim(repo, args.spec, args.owner, args.mode)
        elif args.action == "handoff":
            with capacity_lock(repo.state / "publication.lock"):
                admission = asyncio.run(
                    handoff(
                        repo,
                        GithubPrClient(),
                        args.spec,
                        report_landed,
                        owner=args.owner,
                        mode=args.mode,
                    )
                )
            sys.stdout.write(f"{admission.slug}\n{admission.header}\n")
        elif args.action == "land":
            client = GithubPrClient()
            number = asyncio.run(resolve(repo, client, args.pr, args.bound_pr))
            with capacity_lock(repo.state / "publication.lock"):
                result = asyncio.run(land(repo, client, number, args.expected_head))
            sys.stdout.write(result.to_json() + "\n")
        elif args.action == "start":
            sys.stdout.write(f"{repo.start(args.session)}\n")
        else:
            repo.author(
                args.session,
                args.action,
                getattr(args, "spec", ""),
                getattr(args, "path", []),
                getattr(args, "pr", None),
                getattr(args, "writer", ""),
            )
        return 0
    except (
        OSError,
        ValueError,
        Refusal,
        GithubPrClientError,
        subprocess.CalledProcessError,
    ) as exc:
        sys.stderr.write(f"{exc}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
