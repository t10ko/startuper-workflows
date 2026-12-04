"""The handback contract injected into every read-only subagent at
`SubagentStart`.

An agent that stops early for ANY reason — a blocker, its own judgement, a
budget some caller imposes — should say what it did not reach. That makes an
incomplete report honest instead of indistinguishable from a complete one.

Stated limit: `SubagentStart` is context-only. It cannot change a subagent's
model, tools, or prompt, and it cannot refuse the spawn. It makes the
instruction reliably PRESENT, not BINDING.
"""

from __future__ import annotations

# Read-only roles only. `general-purpose`, `workflow-subagent`,
# `sdd-implementer`, `code-simplifier`, and `final-check` may edit files.
READ_ONLY_AGENT_TYPES = frozenset(
    {
        "Explore",
        "explore",
        "Plan",
        "code-reviewer",
        "diff-scout",
        "dimension-reviewer",
        "incident-debugger",
        "plan-scout",
        "pr-test-analyzer",
        "prose-accuracy-reviewer",
        "security-reviewer",
        "silent-failure-hunter",
        "typing-contract-reviewer",
        "web-researcher",
    }
)

# Spec analysis and audit subagents are read-only (writing only their single report path).
READ_ONLY_AGENT_PREFIXES = ("spec-",)

_HANDBACK_CONTEXT = (
    "Your final report is bounded: use the shape your own role's output "
    "contract defines, not a running account of the work. If you stop before "
    "covering everything in your assigned scope -- for any reason -- name the "
    "exact surface you did not reach in a 'Not covered' section. An incomplete "
    "report that says what it missed is correct; one that reads as complete "
    "when it is not is a defect. Do not pad the run to look thorough, and do "
    "not stop early to look efficient."
)


def is_read_only_agent_type(agent_type: str) -> bool:
    """True when this agent type only reads and reports.

    Fails closed: an unrecognized type is treated as one that may edit, so a
    new implementer role never picks this up by accident.
    """
    if agent_type in READ_ONLY_AGENT_TYPES:
        return True
    return agent_type.startswith(READ_ONLY_AGENT_PREFIXES)


def build_handback_contract_context(agent_type: str | None) -> str | None:
    """The contract text to inject for this agent type, or None to inject
    nothing."""
    if agent_type is None:
        return None
    if not is_read_only_agent_type(agent_type):
        return None
    return _HANDBACK_CONTEXT
