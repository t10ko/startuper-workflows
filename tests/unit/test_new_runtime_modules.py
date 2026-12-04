"""Unit tests for the ported stdlib-only workflow runtime modules."""

from __future__ import annotations

import datetime
import json
import os
from pathlib import Path

import pytest

from agentic_workflows.carried_findings.ledger import (
    closest,
    nearby,
    read_ledger,
    render_note,
)
from agentic_workflows.carried_findings.models import LEDGER_DIR, CarriedKind, CarriedNote
from agentic_workflows.code_packet.python_source import SourceFile, signature
from agentic_workflows.design_records import parse_note, parse_spec
from agentic_workflows.frontmatter import parse_simple_yaml_mapping, split_front_matter
from agentic_workflows.git_commit_verify_policy import commit_no_verify_is_dangerous
from agentic_workflows.host_hook_bridge.translate import (
    AntigravityToolEvent,
    CodexToolEvent,
    OmpToolEvent,
    antigravity_calls,
    codex_calls,
    omp_calls,
)
from agentic_workflows.implement_run.admission import Refusal, admit
from agentic_workflows.implement_run.lean_progress import render_lean_progress
from agentic_workflows.project_config import load_project_commands
from agentic_workflows.repeat_read_guard.guard import build_repeat_read_block_message
from agentic_workflows.sizing_profile import SizingProfile, limits
from agentic_workflows.usage_guard import (
    LIMIT_NOT_LIFTED,
    Verdict,
    judge_reading,
    limit_verdict,
)
from agentic_workflows.workflow_queue.quota import DesktopReading, Watch


def test_frontmatter_parses_scalars_dates_and_lists() -> None:
    """Fails when stdlib YAML frontmatter parsing drops scalars, dates, or list items."""
    text = (
        "---\n"
        "status: accepted\n"
        "date: 2026-11-20\n"
        "related_files:\n"
        '  - "pkg/core.py"\n'
        "  - pkg/other.py\n"
        "built_decisions: [D1, D2]\n"
        "---\n\n# Body\n"
    )
    raw, body = split_front_matter(text)
    assert raw is not None
    assert body.strip() == "# Body"
    parsed = parse_simple_yaml_mapping(raw)
    assert parsed["status"] == "accepted"
    assert parsed["date"] == datetime.date(2026, 11, 20)
    assert parsed["related_files"] == ["pkg/core.py", "pkg/other.py"]
    assert parsed["built_decisions"] == ["D1", "D2"]


def test_project_config_prefers_local_toml_override(tmp_path: Path) -> None:
    """Fails when .agents.local.toml does not override .agents/config.toml [project] commands."""
    (tmp_path / ".agents").mkdir()
    (tmp_path / ".agents/config.toml").write_text(
        '[project]\nverify_cmd = "make verify"\n', encoding="utf-8"
    )
    (tmp_path / ".agents.local.toml").write_text(
        '[project]\nverify_cmd = "cargo test"\nquick_check_cmd = "cargo clippy"\ntest_cmd = "cargo test --lib"\n',
        encoding="utf-8",
    )
    cmds = load_project_commands(tmp_path)
    assert cmds.verify_cmd == ("cargo", "test")
    assert cmds.quick_check_cmd == ("cargo", "clippy")
    assert cmds.test_cmd == ("cargo", "test", "--lib")


@pytest.mark.parametrize(
    ("args", "linked", "expected_dangerous"),
    [
        (["--no-verify", "-m", "wip: save"], True, False),
        (["-n", "-m", "test(red): fail first"], True, False),
        (["--no-verify", "-m", "worktree-acquire: init"], True, False),
        (["--no-verify", "-m", "wip: save"], False, True),
        (["--no-verify", "-m", "feat: complete feature"], True, True),
        (["--amend", "--no-verify"], True, True),
        (["-m", "feat: normal gated commit"], False, False),
    ],
)
def test_commit_no_verify_policy(
    args: list[str], linked: bool, expected_dangerous: bool
) -> None:
    """Fails when intermediate checkpoint --no-verify policy drifts."""
    tokens = ["git", "commit", *args]
    assert (
        commit_no_verify_is_dangerous(tokens, args, acts_on_linked_worktree=linked)
        is expected_dangerous
    )


def test_sizing_profiles_have_ordered_bounds() -> None:
    """Fails when sizing profile constants invert floors and ceilings."""
    claude = limits(SizingProfile.CLAUDE)
    flash = limits(SizingProfile.FLASH)
    assert claude.build_floor > 0
    assert flash.build_floor > 0
    assert flash.build_ceiling is not None and flash.build_ceiling >= flash.build_floor
    assert flash.fix_max_files is not None and flash.fix_max_files >= 1


def test_usage_guard_verdicts_and_limit_log_totals() -> None:
    """Fails when usage thresholds or 5-hour pause accounting drift."""
    assert judge_reading(percent=50.0, extra_spent=0.0, baseline=0.0) is Verdict.OK
    assert (
        judge_reading(percent=92.0, extra_spent=0.0, baseline=0.0)
        is Verdict.NO_DISPATCH
    )
    assert judge_reading(percent=97.0, extra_spent=0.0, baseline=0.0) is Verdict.STOP
    assert judge_reading(percent=40.0, extra_spent=1.5, baseline=1.0) is Verdict.STOP

    now = datetime.datetime(2026, 11, 20, 16, 0, tzinfo=datetime.UTC)
    short_log = "- 2026-11-20 15:30Z usage-limit pause T-01\n"
    assert limit_verdict(short_log, now=now).startswith("wait ")

    long_log = "- 2026-11-20 10:00Z usage-limit pause T-01\n"
    assert limit_verdict(long_log, now=now).startswith(LIMIT_NOT_LIFTED)


def test_carried_findings_ledger_round_trip_near_and_closest(tmp_path: Path) -> None:
    """Fails when carried findings cannot round-trip or rank nearby/closest notes."""
    ledger_dir = tmp_path / LEDGER_DIR
    ledger_dir.mkdir(parents=True)

    note_near = CarriedNote(
        id="run-a--f01",
        recorded_on=datetime.date(2026, 11, 20),
        kind=CarriedKind.DEFECT,
        related_files=("pkg/alpha/mod.py",),
        where="pkg/alpha/mod.py:10",
        found_by="run-a F-01",
        title="Near defect",
    )
    note_far = CarriedNote(
        id="run-b--f01",
        recorded_on=datetime.date(2026, 11, 19),
        kind=CarriedKind.DEFECT,
        related_files=("pkg/beta/mod.py",),
        where="pkg/beta/mod.py:20",
        found_by="run-b F-01",
        title="Neighbor defect",
    )
    for note in (note_near, note_far):
        (ledger_dir / f"{note.id}.md").write_text(
            render_note(
                note,
                what="Breaks edge case",
                severity="High",
                why_not_fixed="Out of scope",
            ),
            encoding="utf-8",
        )

    loaded = read_ledger(tmp_path)
    assert len(loaded) == 2
    assert [n.id for n in nearby(loaded, changed=("pkg/alpha/other.py",))] == [
        "run-a--f01"
    ]
    assert [
        n.id for n in closest(loaded, changed=("pkg/alpha/other.py",), count=2)
    ] == ["run-b--f01"]


def test_design_records_and_spec_admission(tmp_path: Path) -> None:
    """Fails when spec admission accepts missing Entry: or fails a valid spec."""
    note_rel = "docs/decision-notes/2026-11-20-demo.md"
    (tmp_path / note_rel).parent.mkdir(parents=True)
    (tmp_path / note_rel).write_text(
        "---\nstatus: accepted\ndate: 2026-11-20\ntopic: demo\n---\n\n"
        "# Deliberation: Demo\n\n## Decisions\n\n- **D1 - Keep it simple**\n",
        encoding="utf-8",
    )
    note = parse_note(note_rel, (tmp_path / note_rel).read_text(encoding="utf-8"))
    assert note.unbuilt_decisions == ("D1",)

    spec_rel = Path("docs/specs/2026-11-21-demo-feature.md")
    (tmp_path / spec_rel).parent.mkdir(parents=True)
    valid_spec = (
        "# Task Specification: Demo\n\n"
        "**Status:** Approved\n"
        "**Readiness:** Engineering-ready\n"
        f"**Realizes:** {note_rel} D1\n\n"
        "## 4. Behavior and scenarios\n\n"
        "### REQ-001 — Run demo\n"
        "- **AC-001:** Given input, when run, then succeeds. Flow: demo. "
        "Entry: command `pkg/cli.py::main`. Check: `pytest tests/unit/test_demo.py -q`\n"
    )
    (tmp_path / spec_rel).write_text(valid_spec, encoding="utf-8")

    parsed = parse_spec(spec_rel.as_posix(), valid_spec)
    assert parsed.status == "Approved"

    admission = admit(tmp_path, [spec_rel])
    assert admission.slug == "demo-feature"
    assert admission.specs == {"a": spec_rel}

    bad_spec_rel = Path("docs/specs/2026-11-21-missing-entry.md")
    (tmp_path / bad_spec_rel).write_text(
        "# Task Specification: Bad\n\n"
        "**Status:** Approved\n"
        "**Readiness:** Engineering-ready\n\n"
        "### REQ-001 — Missing entry\n"
        "- **AC-001:** Given input, when run, then fails. Check: `pytest -q`\n",
        encoding="utf-8",
    )
    with pytest.raises(Refusal, match="Entry:"):
        admit(tmp_path, [bad_spec_rel])


def test_lean_progress_renders_exact_bar_and_refuses_zero(tmp_path: Path) -> None:
    """Fails when lean-progress bar arithmetic drifts or --done 0 is permitted."""
    rendered = render_lean_progress(
        tmp_path,
        done=1,
        total=5,
        checks_passing=2,
        checks_total=4,
        manual_acs=1,
        findings=1,
        phase="build",
        finished="REQ-001 green",
        next_milestone="REQ-002 slice",
    )
    assert "[████░░░░░░░░░░░░░░░░]  20% (1/5 steps done)" in rendered
    assert "Acceptance    : 2/4 checks passing" in rendered
    assert "Manual ACs    : 1 " in rendered

    with pytest.raises(ValueError, match="0%"):
        render_lean_progress(
            tmp_path,
            done=0,
            total=5,
            checks_passing=0,
            checks_total=4,
            phase="build",
            finished="none",
            next_milestone="slice 1",
        )


def test_repeat_read_guard_blocks_unchanged_repeat_and_allows_after_edit(
    tmp_path: Path,
) -> None:
    """Fails when repeat_read_guard misses an unchanged repeat or fails to allow after mtime bump."""
    sample = tmp_path / "sample.py"
    sample.write_text("line1\nline2\nline3\n", encoding="utf-8")
    os.utime(sample, (1_700_000_000, 1_700_000_000))

    transcript = tmp_path / "transcript.jsonl"
    earlier_use = {
        "type": "assistant",
        "timestamp": "2024-01-01T00:00:00Z",
        "message": {
            "content": [
                {
                    "type": "tool_use",
                    "id": "call-1",
                    "name": "Read",
                    "input": {"file_path": str(sample)},
                }
            ]
        },
    }
    earlier_result = {
        "type": "user",
        "timestamp": "2024-01-01T00:00:05Z",
        "message": {
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": "call-1",
                    "is_error": False,
                    "content": "1\tline1\n2\tline2\n3\tline3\n",
                }
            ]
        },
    }
    transcript.write_text(
        json.dumps(earlier_use) + "\n" + json.dumps(earlier_result) + "\n",
        encoding="utf-8",
    )

    payload = json.dumps(
        {
            "transcript_path": str(transcript),
            "tool_input": {"file_path": str(sample)},
            "tool_use_id": "call-2",
        }
    )
    blocked = build_repeat_read_block_message(payload)
    assert blocked is not None

    os.utime(sample, (1_800_000_000, 1_800_000_000))
    assert build_repeat_read_block_message(payload) is None


def test_host_hook_bridge_translates_codex_omp_and_antigravity_payloads(
    tmp_path: Path,
) -> None:
    """Fails when Codex, OMP, or Antigravity tool events stop translating to guard payloads."""
    codex_events = codex_calls(
        CodexToolEvent(
            tool_name="Bash",
            tool_use_id="codex-call-1",
            tool_input={"command": "git status"},
            cwd=tmp_path,
            session_id="codex-1",
        )
    )
    assert len(codex_events) == 1
    assert codex_events[0].tool_name == "Bash"
    assert codex_events[0].payload["tool_input"]["command"] == "git status"

    omp_events = omp_calls(
        OmpToolEvent(
            tool_name="bash",
            tool_call_id="omp-1",
            tool_input={"command": "git status"},
            cwd=tmp_path,
            session_id="omp-session",
        )
    )
    assert len(omp_events) == 1
    assert omp_events[0].tool_name == "Bash"

    agy_events = antigravity_calls(
        AntigravityToolEvent(
            tool_name="run_command",
            tool_args={"CommandLine": "git status"},
            workspace_paths=[tmp_path],
            conversation_id="agy-1",
        )
    )
    assert len(agy_events) == 1
    assert agy_events[0].tool_name == "Bash"
    assert agy_events[0].payload["host"] == "antigravity"


def test_code_packet_source_file_extracts_signatures_and_handles_non_python(
    tmp_path: Path,
) -> None:
    """Fails when code_packet breaks on Python signatures or crashes on non-Python files."""
    from agentic_workflows.code_packet.packet import Packet

    mod = tmp_path / "demo.py"
    mod.write_text("def greet(name: str) -> str:\n    return f'hi {name}'\n", encoding="utf-8")
    source = SourceFile(tmp_path, Path("demo.py"))
    defn = source.find("greet")
    assert signature(defn.node) == "def greet(name: str) -> str:"

    ts_mod = tmp_path / "demo.ts"
    ts_mod.write_text("export function greet(name: string): string {\n  return name;\n}\n", encoding="utf-8")
    sections = Packet(tmp_path).signature_sections(["demo.ts::greet"])
    assert len(sections) == 1
    assert "export function greet" in sections[0].text


def test_non_python_targets_do_not_default_to_pytest_and_duplication_is_agnostic(
    tmp_path: Path,
) -> None:
    """Fails when JS/TS tests fall back to pytest or duplication_scanner hardcodes src-ui."""
    from agentic_workflows.duplication_scanner.reporting import _resolve_npx_cwd
    from agentic_workflows.duplication_scanner.scope import is_supported_scannable_path
    from agentic_workflows.project_config import default_test_command

    ts_test = tmp_path / "widget.test.ts"
    ts_test.write_text("test('ok', () => {});\n", encoding="utf-8")
    assert default_test_command(tmp_path, targets=[Path("widget.test.ts")]) is None

    go_file = tmp_path / "main.go"
    go_file.write_text("package main\n", encoding="utf-8")
    assert is_supported_scannable_path(go_file) is True
    assert _resolve_npx_cwd(tmp_path) == tmp_path.resolve()


def test_workflow_queue_desktop_reading_parses_windows() -> None:
    """Fails when Desktop get_usage plan parsing breaks on standard session + weekly windows."""
    now = datetime.datetime(2026, 11, 20, 12, 0, tzinfo=datetime.UTC)
    reading = DesktopReading.from_payload(
        {
            "status": "ok",
            "windows": [
                {
                    "label": "5-hour limit",
                    "percentUsed": 42,
                    "resetsAt": "2026-11-20T16:00:00+00:00",
                },
                {
                    "label": "Weekly · sonnet",
                    "percentUsed": 18,
                    "resetsAt": "2026-11-26T00:00:00+00:00",
                },
            ],
            "extraUsage": {"enabled": False},
        }
    )
    watch = Watch(armed=True)
    watch.read(reading, now=now)
    assert watch.verdict is Verdict.OK
    assert watch.models["sonnet"].percent == 18.0
    assert watch.allowed(now) is True
