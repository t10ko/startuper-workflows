"""PreToolUse(Read) cost guard: block reads of unchanged lines already in context."""

from __future__ import annotations

import sys
from pathlib import Path


def _bootstrap_runtime() -> None:
    here = Path(__file__).resolve().parent
    for candidate in (here, *here.parents):
        if (candidate / "agentic_workflows" / "__init__.py").is_file():
            sys.path.insert(0, str(candidate))
            return
    sys.stderr.write(
        "agentic_workflows runtime not found relative to "
        f"{Path(__file__).resolve()}; repeat-read guard skipped.\n"
    )
    raise SystemExit(1)


_bootstrap_runtime()

from agentic_workflows.repeat_read_guard import build_repeat_read_block_message


def main() -> None:
    message = build_repeat_read_block_message(sys.stdin.read())

    if message is None:
        return

    sys.stderr.write(f"{message}\n")
    raise SystemExit(2)


if __name__ == "__main__":
    main()
