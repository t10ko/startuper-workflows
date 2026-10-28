---
trigger: glob
globs: "**/*.py"
paths:
  - "**/*.py"
---

# Python Antipatterns & Best Fixes

This document catalogs common antipatterns observed during development (especially during `ruff`/`pyright` hardening) and outlines project-preferred solutions.

Each section below states its core. Its complete fix (under "Full fixes"), the symptoms that identify it, why it hurts, and the mistakes that repeated are in `.agents/references/rule-background/python-antipatterns.md` under the same section number, and the complete fix governs where it says more than the core. Read it before classifying a finding, when a fix's scope is unclear, or when a comment cites a section's detail.

## 0. The "Best Solution" Invariant [Repeated: 3 times]
Fix why the type system or test failed at the source — the producer or the underlying model — so the flow is strictly typed; a surface-level patch is never the best fix.

## 0.1 Boundary Invariant (THE "FAIL-FAST" RULE)
Business logic operates only on strongly typed models: validate at the entry point, raise `ValidationError` on invalid data, and never pass raw dictionaries into internal helpers.

## 1. Cast & Type Escapes (Rule 1, 2, 14, 15)
Define a `Protocol`, `TypedDict`, or Pydantic model and fix producer return types instead of casting at call sites; `Model.model_validate()` loose boundaries, never `Any` or a string literal as a cast target. One concrete `LEGIT_BOUNDARY` cast is allowed only for a structurally incompatible third-party SDK signature; an ignore comment is a single-line, rule-specific, documented last resort.

## 2. Abstraction Overhead (Rule 3, 7)
Use `dict` and `list` for structural hints (`Callable`, `Awaitable`, `Iterable` stay fine); pass dictionaries directly, with `.copy()` only for an explicit clone.

## 3. Defensive String & Path Handling (Rule 4, 5, 13)
Keep `Path` and strong types until the system edge, `path.as_posix()` only at conversion boundaries, and fix producers to return `Path` consistently.

## 3.1 Project Asset Path Relativity
Project asset paths are relative `Path` values rooted at `project_folder` (the only absolute path) wherever stored, passed, or exposed; resolve to absolute only at the filesystem IO boundary, and model an absolute import source as its own field.

## 4. Loose Type Placeholders (Rule 11, 12)
Define structure at the first parsing boundary, preferring Pydantic `BaseModel` over `TypedDict`. `JSONValue` is valid only at raw deserialization before shape validation, never in logic (4.1); replacing `JSONDict` with `dict[str, object]` is always a regression (4.2); an LLM tool schema enters validated once at the tool-definition boundary, straight from the project's schema-serialization output — never as a raw `JSONDict` cast into the tool contract (4.3).

## 5. Attribute & Validation Crutches (Rule 6, 19) [Repeated: 1 time]
Type through `Protocol` or `BaseModel` and validate whole shapes with a module-level `TypeAdapter` or DTO; `isinstance()` is for domain branching, never defensive recovery, and no bare `getattr` on unknown objects.

## 6. Contract & State Hygiene (Rule 8, 18, 20)
Use `Literal` or `Enum` for constraints, make needed parameters required, and type Pydantic fields exactly as logic uses them.

## 7. Performance & Tooling (Rule 9, 17)
Define each `TypeAdapter` once at module level and reuse it; dump with `TypeAdapter.model_dump(mode="json")`.

## 8. Modular & Signature Hygiene (Rule 10, 16, 21, 22, 23) [Repeated: 3 times]
Fail fast on missing deps; re-export by explicit assignment or an `__init__.py` with `__all__`; a wrapper exposes the wrapped API's typed parameters, never `**kwargs: object`. A model or helper both lower and higher layers need moves to the lower owner or an independent leaf module, never an upward local import, and a module split into files becomes a package named after it.

## 9. Rule 22: Signature Integrity
Read local signatures before planning mocks or tests; never assume legacy parameter names.

## 10. Rule 23: Mock Fidelity [Repeated: 1 time]
Test data uses real Pydantic models, or mocks whose shape satisfies 0.1's ingress validation.

## 11. Inline Prompt Loading (Rule 11)
Prompt prose belongs in `.md` prompt files, never Python source: system messages, runtime instructions, reviewer instructions, and retry feedback load through the project's canonical prompt-loading utility, with template substitution for dynamic values.
*Standalone degradation: upstream loads them with `src.utils.prompts.load_prompt`; this repo has no such utility yet — keep the prose in `.md` files and never inline it.*

## 12. The "Fat Model" / Optional Overload (Rule 24)
A model with many mutually exclusive optional fields becomes a discriminated union.

## 13. Union Type Bleed into Strict SDK Models (Rule 25)
Narrow a loose internal schema explicitly at the mapping boundary before it reaches a strict SDK model.

## 14. Cast over Comprehension / Native Typing (Rule 1, 26)
Type variables natively at inception and filter `None` in comprehensions, so no cast is needed.

## 15. SDK Schema Guessing (Rule 27)
Introspect a third-party SDK's model with a `verify/` script before hardcoding its payload shape.

## 16. The "Patch and Stop" / Incomplete Scope Remediation (Rule 28) [Repeated: 2 times]
One instance means more: after editing, `rg` the file for `cast(`, `object`, `Any`, `Mapping[`, `dict(`, `model_dump(`, `getattr(` before calling it hardened.
