"""Single owner of Claude Code rule-projection exclusions.

Shared by `install.sh` and `tests/unit/test_claude_projection.py` so consumer
installation does not depend on importing from `tests/`.
"""

from __future__ import annotations

# Each excluded file stays in `.agents/rules/` (consumers may read it directly)
# but is deliberately not projected into `.claude/rules/` for ambient auto-load:
#   - block-git-mutations.md: enforced by a live PreToolUse hook.
#   - auto-skills.md: key lines live in AGENTS.md, citing sections on demand.
#   - checks-must-earn-their-stop.md, consent-empty-answer.md,
#     execution-continuity.md, host-app-detection.md, llm-call-architecture.md,
#     outside-tool-requests.md, value-changes-reach-every-reader.md:
#     cited directly by the gates and workflows where they apply.
#   - response-contract.md: re-injected on every UserPromptSubmit turn.
#   - README.md: table of contents, not a rule.
CLAUDE_RULES_EXCLUDED: frozenset[str] = frozenset(
    {
        "auto-skills.md",
        "block-git-mutations.md",
        "checks-must-earn-their-stop.md",
        "consent-empty-answer.md",
        "execution-continuity.md",
        "host-app-detection.md",
        "llm-call-architecture.md",
        "outside-tool-requests.md",
        "README.md",
        "response-contract.md",
        "value-changes-reach-every-reader.md",
    }
)
