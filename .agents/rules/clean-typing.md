---
trigger: glob
globs: "**/*.py"
paths:
  - "**/*.py"
---

# Clean Typing Rules

These rules enforce clean, honest typing as required by
the active review workflow.

- Do not use `Any` in project source.
- Do not use `object` as a type hint in project source.
- Do not use `cast(...)` to hide Pyright or Ruff issues.
- Fix actual producer/consumer contracts instead of lying to type checker.
- If runtime value is `dict`, annotate it as `dict[...]`; if it must be model,
  construct model with `model_validate(...)` or normal initializer.
- Use `pathlib.Path`; do not use `os.path` or `str` path handling in project source.
- Do not use `hasattr(x, "model_dump")` as a guard.
- Validate LLM tool outputs with dedicated Pydantic DTOs and `model_validate(...)`.
- Prefer `Protocol`, `TypedDict`, generics, or concrete model types over loose
  unions that blur contract boundaries.
- Do not leave Pyright suppressions or type ignores in place when proper typing
  fix is possible.
- Use the shared file-I/O helpers (`agentic_workflows/file_io.py`) and `Path`
  methods (`read_text`, `write_bytes`) for file I/O; direct `open()` in
  business logic is discouraged.

## Python style and tests

- Use `isinstance()` not `type() ==`.
- No mutable default arguments (`def f(x=[])` → `def f(x=None)`).
- Use `"".join()` not string concatenation in loops.
- `value is None` not `value == None`.
- No shadowing builtins (`list`, `dict`, `str`).
- Import order: stdlib → third-party → local. Remove unused imports.
- Framework: **pytest** only. No `unittest.TestCase`. Test functions, not classes.
- Use `tmp_path`, `monkeypatch`, and `pytest.fixture` for isolation.
- `@pytest.mark.unit` for fast tests, `@pytest.mark.integration` for external deps.
- No trivial tests — every test must prove a real behavior.
- Never mock the function under test — only mock external boundaries (network, disk, time).
- 80%+ coverage (unit + integration) is a tracked health indicator, never itself a reason to add a test — `.agents/references/test-admission-gate.md` is the sole authority on which tests get written; a plan may ship below 80% when every remaining gap fails that gate.
