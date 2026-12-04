"""Where a plan run's authorization record lives on disk.

Split out of `plan_run_state` so a guard can name that location without paying
for the record's *writer* (`plan_run_state` imports `file_io` and the
front-matter/state machinery). Keeping this leaf module tiny keeps every
`PreToolUse` `Edit`/`Write` hook fast and isolates the guard from unrelated
import failures.

`RUNS_DIR` has exactly one definition, here, naming the run-artifact root as
the single owner of that path (`.agents/rules/single-source-of-truth.md`).
`PLAN_RUNS_DIR` derives from it rather than restating the path. `plan_run_state`
imports both: `RUNS_DIR` to derive `LEGACY_RUN_STATE_PATH`, and `PLAN_RUNS_DIR`
for `record_path_for_branch`'s default; both are re-exported for the readers
that already import them from there.
"""

from __future__ import annotations

from pathlib import Path

# Root of every run-scoped artifact this repository tracks, in the main
# working tree — never inside a group's worktree or the integration worktree.
RUNS_DIR = Path("docs/runs")

# Run-scoped, one file per run.
PLAN_RUNS_DIR = RUNS_DIR / "plan-runs"
