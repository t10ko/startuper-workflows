---
trigger: glob
globs: "**/*.py"
paths:
  - "**/*.py"
---

# Clean Typing Rules

Typing rigor for every `.py` edit. Casts, producer/consumer contracts, loose
types, suppressions and LLM-output validation are owned by
`.agents/rules/python-antipatterns.md` and `.agents/rules/llm-tool-output-validation.md`;
basic style (`is None`, mutable defaults, builtin shadowing, import order) by
the project's linter config (`[tool.ruff.lint]` in `pyproject.toml`); test
admission and coverage by `.agents/references/test-admission-gate.md`.

- Do not use `Any` or `object` as a type hint in project source.
- Use `pathlib.Path`; do not use `os.path` or `str` path handling in project source.
- Do not use `hasattr(x, "model_dump")` as a guard.
- Use the project's shared file-I/O helpers (where present) and `Path` methods
  (`read_text`, `write_bytes`) for file I/O; direct `open()` in business logic
  is discouraged.
- Use `"".join()` not string concatenation in loops.
- Prefer plain `pytest` test functions over `unittest.TestCase` classes when
  writing Python tests.
