"""The deep code review runs once, at the very end, over the whole combined diff.

Two different activities were both called "review": the findings the build
holds while tasks run, and `code-review-fix-loop`, which re-reads the entire
diff once at landing. The collision made "held as they appear" and "only once
at the end" both look true. These tests pin the separation and the single run.
"""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
LOOP_SKILL = REPO / ".agents/skills/code-review-fix-loop/SKILL.md"
LANDING = REPO / ".agents/skills/implement/references/landing-and-pr.md"
BUILD_LOOP = REPO / ".agents/skills/implement/references/build-loop.md"
IMPLEMENT_STEPS = sorted(
    str(path)
    for path in (REPO / ".agents/skills/implement").rglob("*.md")
    if path.name != "landing-and-pr.md"
) + [str(LOOP_SKILL.relative_to(REPO))]


def _single_line(path: Path) -> str:
    return re.sub(r"\s+", " ", path.read_text())


def test_skill_description_carries_the_once_invariant() -> None:
    """The description is all an orchestrator reads before deciding to invoke it."""
    description = (
        _single_line(LOOP_SKILL).split("description:")[1].split("disable-model")[0]
    )

    assert "RUNS EXACTLY ONCE PER BODY OF WORK, AT THE VERY END" in description
    for split in ("never per task", "never per task group", "never per worktree"):
        assert split in description, f"description must rule out {split!r}"
    assert "never a second round" in description


def test_skill_body_forbids_every_partial_run() -> None:
    body = _single_line(LOOP_SKILL)

    assert "Run this once, at the very end, over everything combined" in body
    assert "never once per worktree, never once per wave" in body
    assert "cannot be seen at all until they are combined" in body


def test_landing_owns_when_the_loop_runs() -> None:
    body = _single_line(LANDING)

    assert "Invoke the `code-review-fix-loop` skill once" in body
    assert "It runs one review round, never a second" in body


def test_build_holds_findings_instead_of_reviewing() -> None:
    body = _single_line(BUILD_LOOP)

    assert "The build fixes nothing that was only noticed." in body
    assert "held for the review's one fix wave" in body
    assert "never one task or one fixer per finding" in body


def test_no_step_before_landing_dispatches_the_loop() -> None:
    """A prohibition may name the dispatch; an instruction to perform it may not."""
    negations = ("never", "not", "nothing", "no ", "forbidden", "only")
    offending = []
    for relpath in IMPLEMENT_STEPS:
        text = _single_line(REPO / relpath)
        offending.extend(
            f"{relpath}: {sentence}"
            for sentence in text.split(". ")
            if "code-review-fix-loop" in sentence
            and "Invoke" in sentence
            and not any(word in sentence.lower() for word in negations)
        )

    assert offending == [], (
        f"a pre-landing step instructs a loop dispatch: {offending}"
    )
