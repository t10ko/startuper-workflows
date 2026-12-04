"""Hand a rendered lean progress block back to the model for visible delivery.

Claude Desktop shows the owner neither tool output nor a hook's systemMessage,
and it rewrites multi-line text written mid-turn into prose. Mid-run, only a
one-line message reaches a phone on Remote Control and only a widget keeps the
full block on Desktop, so this hook hands the model both, ready to copy, the
moment the renderer prints, wherever its call sits in a chained or piped
command. A turn's final reply keeps its formatting, so the completion block
goes there instead.
"""

from __future__ import annotations

import html
import json
import sys

MILESTONE = (
    "Show the owner this lean milestone before the next stage's first tool call. "
    "Claude Desktop "
    "rewrites multi-line text written mid-turn and shows neither tool output nor "
    "hook messages, so write the line below as visible text (a phone on Remote "
    "Control sees only that), then call mcp__visualize__show_widget with the "
    "widget code below (call mcp__visualize__read_me first if you have not yet "
    "this session). Without that tool, write the block in a ```text fence instead."
)
COMPLETION = (
    "Show the owner this lean completion block in a ```text fence in your final "
    "reply, where its formatting survives."
)
WIDGET = (
    '<h2 class="sr-only">{line}</h2><pre style="font-family: var(--font-mono); '
    "font-size: 13px; line-height: 1.6; margin: 0; padding: 1rem 1.25rem; "
    "background: var(--bg-neutral); border-radius: var(--radius); "
    'color: var(--text-primary); white-space: pre; overflow-x: auto;">{block}</pre>'
)


def progress_block(stdout: str) -> str | None:
    """Return the last rendered block, from its bar line to its next-milestone line."""
    lines = stdout.splitlines()
    starts = [i for i, line in enumerate(lines) if line.startswith("Steps done    : ")]
    if not starts:
        return None
    for end in range(starts[-1], len(lines)):
        if lines[end].startswith("Next milestone: "):
            return "\n".join(lines[starts[-1] : end + 1])
    return None


def field(block: str, label: str) -> str:
    """Return the value printed after one aligned label, such as ``Phase``."""
    prefix = f"{label:<14}: "
    return next(
        line[len(prefix) :] for line in block.splitlines() if line.startswith(prefix)
    )


def delivery(block: str) -> str:
    """Build the reminder: final-reply text at completion, else a line plus a widget."""
    if field(block, "Phase") == "complete":
        return f"{COMPLETION}\n\n{block}"
    progress = field(block, "Steps done").split("] ", 1)[1].strip()
    line = (
        f"Lean {progress}: {field(block, 'Finished')}; "
        f"next: {field(block, 'Next milestone')}"
    )
    widget = WIDGET.format(line=html.escape(line), block=html.escape(block))
    return f"{MILESTONE}\n\nLine: {line}\n\nWidget code: {widget}\n\nBlock:\n{block}"


def main() -> None:
    event = json.load(sys.stdin)
    command = event["tool_input"]["command"]
    block = None
    if "lean-progress" in command:
        block = progress_block(event["tool_response"]["stdout"])
    message: dict[str, object] = {}
    if block:
        message["hookSpecificOutput"] = {
            "hookEventName": "PostToolUse",
            "additionalContext": delivery(block),
        }
    json.dump(message, sys.stdout)


if __name__ == "__main__":
    main()
