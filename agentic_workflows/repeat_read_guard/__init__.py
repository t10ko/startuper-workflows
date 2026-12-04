"""Block a read of file lines the agent already holds, on every host whose transcript it can read."""

from agentic_workflows.repeat_read_guard.core import BLOCK_MARKER
from agentic_workflows.repeat_read_guard.guard import build_repeat_read_block_message

__all__ = ["BLOCK_MARKER", "build_repeat_read_block_message"]
