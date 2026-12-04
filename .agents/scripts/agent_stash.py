#!/usr/bin/env python3
"""Save or drop an agent-tagged entry on the shared git stash stack."""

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

from agentic_workflows.agent_stash import main

if __name__ == "__main__":
    raise SystemExit(main())
