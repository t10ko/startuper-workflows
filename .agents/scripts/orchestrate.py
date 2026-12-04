#!/usr/bin/env python3
"""Entry point for native Claude Desktop workflow orchestration.

Delegates to `agentic_workflows.workflow_queue.orchestrate.main`.
"""

from __future__ import annotations

import sys
from pathlib import Path


def _bootstrap() -> None:
    here = Path(__file__).resolve()
    for parent in (here.parent, *here.parents):
        if (parent / "agentic_workflows" / "__init__.py").is_file():
            if str(parent) not in sys.path:
                sys.path.insert(0, str(parent))
            return


_bootstrap()

from agentic_workflows.workflow_queue.orchestrate import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
