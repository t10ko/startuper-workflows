"""Read consumer-configurable project commands from `.agents.local.toml` / `.agents/config.toml`.

Every workflow script stays language- and repo-agnostic by reading the project's
verification, quick-check, and targeted-test commands from `[project]` instead
of hardcoding `uv`, `pytest`, or any repository-specific tooling.
"""

from __future__ import annotations

import shlex
import shutil
import tomllib
from dataclasses import dataclass
from pathlib import Path

from agentic_workflows.worktree_capacity import CONFIG_PATH, LOCAL_CONFIG_PATH

DEFAULT_VERIFY_CMD = "make verify"


@dataclass(frozen=True)
class ProjectCommands:
    """Commands configured under `[project]` for the current repository."""

    verify_cmd: tuple[str, ...]
    quick_check_cmd: tuple[str, ...] | None
    test_cmd: tuple[str, ...] | None


def _split_optional_cmd(raw: object, *, key: str, source: Path) -> tuple[str, ...] | None:
    if raw is None:
        return None
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"{source.as_posix()}: [project].{key} must be a non-empty string")
    return tuple(shlex.split(raw))


def _load_project_section(config_path: Path) -> dict[str, object]:
    if not config_path.is_file():
        return {}
    loaded = tomllib.loads(config_path.read_text(encoding="utf-8"))
    section = loaded.get("project", {})
    return section if isinstance(section, dict) else {}


def load_project_commands(repo_root: Path) -> ProjectCommands:
    """Load `[project]` commands from `.agents/config.toml` overlaid with `.agents.local.toml`."""
    base_path = repo_root / CONFIG_PATH
    local_path = repo_root / LOCAL_CONFIG_PATH
    data: dict[str, object] = {}
    sources: dict[str, Path] = {}
    for path in (base_path, local_path):
        for key, value in _load_project_section(path).items():
            data[key] = value
            sources[key] = path

    verify = _split_optional_cmd(
        data.get("verify_cmd"), key="verify_cmd", source=sources.get("verify_cmd", base_path)
    )
    quick = _split_optional_cmd(
        data.get("quick_check_cmd"),
        key="quick_check_cmd",
        source=sources.get("quick_check_cmd", base_path),
    )
    test = _split_optional_cmd(
        data.get("test_cmd"), key="test_cmd", source=sources.get("test_cmd", base_path)
    )
    return ProjectCommands(
        verify_cmd=verify or tuple(shlex.split(DEFAULT_VERIFY_CMD)),
        quick_check_cmd=quick,
        test_cmd=test,
    )


def default_quick_check_command(repo_root: Path) -> tuple[str, ...] | None:
    """Resolve the fast changed-files check command for a repository.

    Reads `[project].quick_check_cmd` when configured; otherwise uses
    `pre-commit run --files` if the checkout has `.pre-commit-config.yaml` and
    `pre-commit` is installed. Returns None when no fast check command applies.
    """
    configured = load_project_commands(repo_root).quick_check_cmd
    if configured is not None:
        return configured
    if (repo_root / ".pre-commit-config.yaml").is_file() and shutil.which("pre-commit"):
        return ("pre-commit", "run", "--files")
    return None


def default_test_command(
    repo_root: Path, *, targets: tuple[Path, ...] | list[Path] | None = None
) -> tuple[str, ...] | None:
    """Resolve the targeted test runner prefix for a repository.

    Reads `[project].test_cmd` when configured; otherwise falls back to
    `pytest -q` ONLY when `pytest` is available on PATH AND either all supplied
    `targets` are Python files (`.py`) or no targets were specified and the repo
    declares Python configuration (`pyproject.toml`, `pytest.ini`, `setup.cfg`).
    Non-Python consumer repos configure `[project].test_cmd` explicitly instead of
    being fed to `pytest`.
    """
    configured = load_project_commands(repo_root).test_cmd
    if configured is not None:
        return configured
    if not shutil.which("pytest"):
        return None
    if targets is not None:
        return ("pytest", "-q") if targets and all(p.suffix == ".py" for p in targets) else None
    if any(
        (repo_root / marker).is_file()
        for marker in ("pyproject.toml", "pytest.ini", "setup.cfg")
    ):
        return ("pytest", "-q")
    return None
