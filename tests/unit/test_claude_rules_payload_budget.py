"""Cap the always-on rules payload and pin the deferred-rule glob set.

Claude Code reads every projected rule that declares no effective `paths:`
globs in full at session start. This module OWNS the deferred set (README's
pointer target): which rules are deferred, and behind which globs. It caps
the always-on byte total so the payload cannot creep back unnoticed, and
asserts every declared glob still reaches at least one real file — a glob
that matches nothing defers a rule into a black hole where no session can
ever load it.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLAUDE_RULES_DIR = ROOT / ".claude/rules"
AGENTS_RULES_DIR = ROOT / ".agents/rules"

# Deliberately above the measured always-on total but tight enough that
# adding an always-loaded rule fails loudly here instead of silently growing
# every session's cached prefix. Deferral is the lever: a new rule that only
# matters for certain files should declare `paths:` and land in
# EXPECTED_DEFERRED_RULE_GLOBS.
MAX_ALWAYS_LOADED_BYTES = 90_000

# Universal language-agnostic source and test globs so consumer repos in any
# stack (Python, JS/TS, Go, Rust, JVM, Ruby, Swift, C/C++/C#) trigger deferred
# universal engineering rules automatically without bloating startup payload.
UNIVERSAL_SOURCE_GLOBS: list[str] = [
    "**/*.py",
    "**/*.ts",
    "**/*.tsx",
    "**/*.js",
    "**/*.jsx",
    "**/*.go",
    "**/*.rs",
    "**/*.java",
    "**/*.kt",
    "**/*.rb",
    "**/*.swift",
    "**/*.c",
    "**/*.cpp",
    "**/*.cs",
]

UNIVERSAL_TEST_GLOBS: list[str] = [
    "tests/**",
    "test/**",
    "**/__tests__/**",
    "**/*.test.*",
    "**/*.spec.*",
    "**/*_test.*",
]

# The single owner of the deferral set (`.agents/rules/README.md` points
# here). Keyed by rule filename; values are the rule's declared `paths:`
# globs, in declaration order. Claude Code defers the file until it reads a
# path matching any glob.
EXPECTED_DEFERRED_RULE_GLOBS: dict[str, list[str]] = {
    "a-field-must-earn-its-place.md": [
        *UNIVERSAL_SOURCE_GLOBS,
        "**/.agents/skills/spec/**",
    ],
    "agent-worktrees.md": [
        "**/.agents/skills/implement/**",
        "**/.agents/skills/code-review-fix-loop/**",
        "**/.agents/scripts/worktree_acquire.py",
        "**/agentic_workflows/worktree_capacity.py",
        "**/agentic_workflows/worktree_sweep.py",
        "**/agentic_workflows/git_write_guard.py",
        "**/agentic_workflows/git_state_scope.py",
        "**/.agents/hooks/block_git_mutations.py",
        "**/.agents/config.toml",
    ],
    "architectural-reliability.md": list(UNIVERSAL_SOURCE_GLOBS),
    "clean-typing.md": ["**/*.py"],
    "deliver-closed-domains-to-producers.md": list(UNIVERSAL_SOURCE_GLOBS),
    "findings-go-in-decision-notes.md": [
        "**/docs/decision-notes/**",
        "**/.agents/scripts/carried_findings.py",
    ],
    "github-pr-cli.md": [
        ".agents/skills/implement/**",
        ".agents/skills/land-pr/**",
        ".agents/skills/lean/**",
        ".agents/workflows/**",
        "agentic_workflows/github_client.py",
        "agentic_workflows/secret_scan.py",
    ],
    "llm-tool-output-validation.md": list(UNIVERSAL_SOURCE_GLOBS),
    "memory-consent.md": [
        "**/MEMORIES.md",
        "**/.agents/rules/**",
        "**/.agents/open-gaps.md",
    ],
    "migrate-projects-never-shim.md": list(UNIVERSAL_SOURCE_GLOBS),
    "model-assignment.md": [
        "**/.agents/specialists/**",
        "**/.agents/skills/implement/**",
    ],
    "no-hardcoded-pattern-names-in-prompts.md": [
        "**/.agents/workflows/**",
        "**/.agents/specialists/**",
    ],
    "no-overfitted-fixes.md": list(UNIVERSAL_SOURCE_GLOBS),
    "no-real-api-calls-in-tests.md": list(UNIVERSAL_TEST_GLOBS),
    "no-terminal-sign-in.md": [
        "**/.agents/skills/**",
        "**/.agents/workflows/**",
        "**/.agents/hooks/**",
        "**/.agents/scripts/orchestrate.py",
        "**/agentic_workflows/usage_guard.py",
    ],
    "no-unjustified-fallbacks.md": list(UNIVERSAL_SOURCE_GLOBS),
    "no-unjustified-killswitches.md": ["**/.agents/config.toml"],
    "prompt-authoring.md": [
        "**/.agents/skills/**",
        "**/.agents/specialists/**",
        "**/.agents/rules/**",
        "**/.agents/workflows/**",
        "**/AGENTS.md",
    ],
    "provider-schema-transport-fidelity.md": list(UNIVERSAL_SOURCE_GLOBS),
    "python-antipatterns.md": ["**/*.py"],
    "review-loops-remember-and-end.md": [
        "**/.agents/skills/implement/**",
        "**/.agents/skills/code-review-fix-loop/**",
    ],
    "root-cause-before-guardrails.md": list(UNIVERSAL_SOURCE_GLOBS),
    "single-source-of-truth.md": list(UNIVERSAL_SOURCE_GLOBS),
    "sizing-agent-work.md": [
        "**/.agents/skills/implement/**",
        "**/.agents/skills/spec/**",
        "**/.agents/skills/code-review-fix-loop/**",
        "**/.claude/agents/**",
    ],
    "test-speed-and-warnings.md": list(UNIVERSAL_TEST_GLOBS),
    "test-suite-hygiene.md": list(UNIVERSAL_TEST_GLOBS),
}

_PATHS_BLOCK = re.compile(r"^paths:\n((?:\s+- .*\n)+)", re.M)


def _declared_paths(text: str) -> list[str]:
    """The rule's declared `paths:` globs, or [] when it declares none."""
    match = _PATHS_BLOCK.search(text)
    if not match:
        return []
    globs = []
    for line in match.group(1).strip().splitlines():
        item = line.strip()
        if item.startswith("- "):
            item = item[2:]
        globs.append(item.strip().strip('"').strip("'"))
    return globs


def _rule_frontmatter_and_body(rule_path: Path) -> str:
    return rule_path.read_text(encoding="utf-8")


def test_deferred_set_matches_the_declared_frontmatter() -> None:
    for name, expected_globs in EXPECTED_DEFERRED_RULE_GLOBS.items():
        rule_path = AGENTS_RULES_DIR / name
        assert rule_path.is_file(), (
            f"{name} is in EXPECTED_DEFERRED_RULE_GLOBS but does not exist "
            "under .agents/rules -- update the set"
        )
        declared = _declared_paths(
            _rule_frontmatter_and_body(rule_path)
        )
        assert declared == expected_globs, (
            f"{name} declares paths {declared} but the owner set holds "
            f"{expected_globs}; one of them is stale, and README points at "
            "this set as the single source of it"
        )


def test_no_undeclared_deferral_or_unowned_declaration() -> None:
    for path in sorted(AGENTS_RULES_DIR.glob("*.md")):
        if path.name in ("README.md", "block-git-mutations.md"):
            continue
        declared = _declared_paths(_rule_frontmatter_and_body(path))
        if path.name in EXPECTED_DEFERRED_RULE_GLOBS:
            continue
        assert not declared, (
            f"{path.name} declares paths {declared} but is not in "
            "EXPECTED_DEFERRED_RULE_GLOBS -- a rule cannot defer without "
            "being owned by the set README points at"
        )


_CROSS_LANGUAGE_CONSUMER_GLOBS = frozenset(UNIVERSAL_SOURCE_GLOBS) | frozenset(
    UNIVERSAL_TEST_GLOBS
)


def test_every_declared_glob_reaches_at_least_one_real_file() -> None:
    for name, globs in EXPECTED_DEFERRED_RULE_GLOBS.items():
        any_match = False
        for pattern in globs:
            matches = sorted(ROOT.glob(pattern))
            if matches:
                any_match = True
            elif pattern not in _CROSS_LANGUAGE_CONSUMER_GLOBS:
                raise AssertionError(
                    f"{name} defers behind repo glob {pattern!r}, which matches no "
                    "file in this repository -- fix the glob or retire the rule"
                )
        assert any_match, (
            f"{name} defers behind globs {globs!r}, none of which match any "
            "file in this repository -- the rule can never load"
        )


def test_always_loaded_payload_stays_under_the_cap() -> None:
    total = 0
    for path in sorted(CLAUDE_RULES_DIR.glob("*.md")):
        if path.name in EXPECTED_DEFERRED_RULE_GLOBS:
            continue
        total += path.stat().st_size
    assert total <= MAX_ALWAYS_LOADED_BYTES, (
        f"the always-on rules payload is {total} bytes, over the "
        f"{MAX_ALWAYS_LOADED_BYTES}-byte cap; defer a rule behind `paths:` "
        "(and add it to EXPECTED_DEFERRED_RULE_GLOBS) or shrink the rules"
    )
