# Spec document template

The structure every specification instantiates, preceded by the rules its writer follows and its critics check. Sections 1, 2, 4 and 5 are the approved part — scope, behavior with its scenarios, and the decisions list (questions still open included); the other sections and the appendix are written for the agents that build it, and an appendix part exists only when its trigger fires. `.agents/skills/spec/SKILL.md` §7's completion report shows only the approved part.

## Size

The size class budget (`SKILL.md` §1) is hard and counts the whole file, appendix included. Cite the research reports by path instead of copying them, write an appendix part only when its trigger fires, and never write a placeholder `N/A`, a table that repeats IDs already listed, or a requirement restated in another section.

## Writing rules

- Draft from known facts. Apply a low-risk default only when it is conventional, supported by the repository, and does not materially affect behavior, security, data semantics, compatibility, or operations — a structural repository convention (a pattern the codebase enforces broadly) counts; the shape of one example's content does not. Record each default as an `Accepted` coordinator decision in the decisions list, its Decision line naming the default applied.
- Use stable IDs (`REQ-`, `AC-`, `D-`), and one canonical term per concept.
- Write one requirement per behavior a user or caller can observe — never one per sentence, file, or function; the requirement's scenarios carry its detail.
- Replace vague adjectives with verifiable outcomes; do not invent targets or legal requirements, and keep assumptions separate from decisions.
- Never bury a permission or data rule only in prose; when the change touches one, write the appendix part its trigger names.
- State the underlying concept a fixed pattern, threshold, or rule enforces, not just the shape of the current example, and flag it when it is unverified against the system's known input diversity.
- Write every choice into the one decision list (§5): every owner question carries its recommended option as `Tentative`, and every coordinator decision is marked as such.

## Scenarios are the test plan

Each requirement's scenario lines are the change's whole test plan: `/implement` writes one test per flow's main path and one per distinct failure case, several scenarios of one flow sharing one test, and no other new test (`.agents/references/test-admission-gate.md`).

- **A scenario is distinct** when its starting state, its actor or action, a dependency's behavior, or the order of events differs from every other scenario's, **and** the required outcome — or the path the system takes to reach it — differs too. Each distinct scenario is its own `AC-` line, so different real situations are always covered, not only different values; **every scenario of one flow names the same `Check:` command** — one check per flow, because one flow's scenarios share one test.
- **A value variant is not a scenario.** Inputs that take the same path to the same kind of outcome — several malformed strings, both sides of one boundary handled by one check — are rows of one parameterized test, listed on that scenario's line as `Variants: ...`.
- **Find scenarios from the Flows dimensions below, never from files or functions:** the primary path, each alternate valid path, each failure the requirement must handle, each dependency failure it must survive, the repetition or concurrency it must tolerate, and the existing data it must convert. Two labels for one case are one scenario.
- **Each scenario names its flow** — a `Flow: <short name>` before its `Check:`, shared verbatim by every scenario of that flow, across requirements too; a flow is a grouping tag for testing and cutting, never a numbered section of its own.
- **Test through the entry point a user or caller uses** — a command, a route, a public function, a prompt the product loads — never an internal helper, so a refactor that keeps the behavior keeps the test.
- **End every scenario line with a `Check:` segment** in one of three forms: one backticked runnable command — fail-first: the task that delivers the scenario writes the test that satisfies it and sees it fail before writing the change that turns it green; the word `keep-passing` plus exactly one backticked command — a keep-passing check that guards existing behavior, seen passing before its task starts, with no fail-first requirement; or `manual — <how a person checks it>`. A runnable check's command writes only ignored paths — a check that leaves an unignored file poisons its worktree.
- **When a scenario's boundary differs from its requirement's own**, name which downstream consumer verifies against it next.

## Flows

Model the change as `actor × permission × entry point × starting state × action × input class × dependency condition × timing/repetition × outcome`, and find distinct outcomes rather than a combinatorial list: merge cases with identical required behavior, and bound the set by t-way coverage (t≥2) of the interactions among actor, state, input, and dependency conditions. Consider, when relevant:

- primary success and alternate valid paths;
- missing, malformed, duplicate, minimum, maximum, and adjacent-boundary inputs;
- unauthenticated, unauthorized, revoked, cross-tenant, and field-redaction cases;
- empty, pending, stale, unavailable, degraded, and offline states;
- dependency timeout, rate limit, malformed response, delayed response, and outage;
- failure before, during, and after mutation, and unknown outcome;
- retry, recovery, cancellation, rollback, and compensation;
- duplicate requests, idempotency, races, stale writes, concurrent edits, and reordered events;
- expired, deleted, archived, restored, and invalid transitions;
- existing projects' stored data and the migration that converts every one of them (`.agents/rules/migrate-projects-never-shim.md`), never a mixed-version state;
- loading, optimistic update and its rollback, and in-progress or streaming states, when the task has a UI surface.

For every error or failure class the change must handle, define its trigger, externally visible result, state afterward, whether it is retryable, and its recovery path — on its scenario line, or in appendix part D when several scenarios share it.

A flow found here appears in the specification only as the `Flow:` tag on its scenarios, never as a section of its own.

## Coverage checklist

The writer covers each item and the quality critic marks each `Clear`, `Partial`, `Missing`, or `Not relevant`; an item that is `Not relevant` needs no section:

1. problem, outcome, scope, non-goals, and unchanged behavior;
2. actors, identities, operations, ownership, tenancy, and permission matrix;
3. domain terminology and business rules;
4. entities, identity, cardinality, lifecycle, retention, and source of truth;
5. states, transitions, invariants, and primary, alternate, error, and recovery flows;
6. inputs, boundaries, validation, outputs, and error contract;
7. external interfaces, events, dependencies, and partial failure;
8. consistency, transaction semantics, concurrency, duplication, idempotency, and conflict behavior;
9. security, privacy, sensitive fields, abuse, audit, and disclosure behavior;
10. accessibility, localization, performance, reliability, capacity, observability, and compatibility;
11. existing-project migration and rollout constraints;
12. material engineering design decisions, with rejected alternatives cited by report path rather than restated;
13. scenario coverage — every distinct scenario present once, no value variant posing as a scenario — contradictions, and unresolved placeholders;
14. project-documented hard invariants and any conflict with the requested task;
15. UI and frontend coverage: keyboard, focus, screen reader, color contrast and motion, and component or template reuse;
16. the asynchronous or background-job execution model: spawn semantics, buffering or chunking, and detached-versus-awaited behavior;
17. the generalization basis for any pattern, threshold, or rule the specification relies on;
18. cost, and third-party content rights or licensing;
19. for a defect: the abstract broken contract, its sibling instances, and the in-scope or out-of-scope decision for each.

## Appendix triggers

| Part | Write it when the change |
|---|---|
| A. Actors and authorization | adds or changes who may do what to which resource |
| B. States and transitions | adds a state, a transition, or an invariant over them |
| C. Data, persistence, and migration | adds or changes stored data, or the shape of existing projects' stored data |
| D. Inputs, outputs, and errors | adds or changes an input, an output, or an error a user or caller sees, shared by several scenarios |
| E. External contracts and dependencies | calls an outside service, or changes an API, event, CLI, configuration value, or LLM call site |
| F. Concurrency and partial failure | mutates state that can be retried, duplicated, raced, or interrupted |
| G. Quality attributes | must meet a measurable accessibility, performance, cost, security, privacy, or observability requirement — accessibility always, for a UI surface |

## Build hints

Synthesize §6 from the research already collected — shared tables or entities, shared permission-check paths, shared modules or contracts, shared flows, and hard ordering constraints from the design decisions and the migration. Name each as a **shared contract**, a **file many requirements touch**, or a **known ordering need**, never file paths, function names, or steps, and never a task list. This section alone may also list **requirement groups**: requirement ids that touch separate areas, grouped, each group with a rough line count, labeled non-binding input to the cut; it is the one relaxation of the ban on estimates and parallel grouping. Cutting tasks is `/implement`'s job. The section is advisory and gates no readiness level.

## The template

```markdown
# Task Specification: <title>

**Status:** Draft
**Readiness:** Requirements incomplete | Requirements ready | Engineering-ready
**Mode:** Requirements-only | Adaptive | Design
**Size class:** Small | Medium
**Source:** <ticket, issue, request, or conversation>
**Created:** YYYY-MM-DD
**Updated:** YYYY-MM-DD

## 1. Problem and intended outcome

### Problem
...

### Intended outcome
...

## 2. Scope

### In scope
- ...

### Out of scope
- ...

### Must remain unchanged
- ...

## 3. Current behavior and repository constraints
<Only what the requirements depend on; cite the grounding artifact and research reports by path instead of copying them.>

## 4. Behavior and scenarios
<One block per requirement; its scenario lines are the test plan ("Scenarios are the test plan"). The section ends with the **Suite-cost delta:** line — net test count and approximate net suite judged seconds this change adds or removes, with paired retirements named (`.agents/rules/test-suite-hygiene.md`); a positive delta without an owner waiver is a review defect.>

### REQ-001 — <behavior name>
The system MUST ...

- **AC-001:** Given <starting state>, when <action>, then <outcome>. Variants: <values that take this same path>. Flow: <name>. Check: `pytest tests/unit/test_example.py -q`
- **AC-002:** Given <a different starting state, actor, dependency behavior, or order of events>, when ..., then <its own outcome>. Flow: <name>. Check: manual — <how a person checks it>
- **AC-003:** Given <existing behavior this change must keep>, when ..., then ... Flow: <name>. Check: keep-passing `pytest tests/unit/test_existing_example.py -q`

- **Suite-cost delta:** +N tests / ~Ms suite judged seconds; retirements: <files/tests deleted or migrated, or "none — waiver recorded in D-xxx">

## 5. Decisions
<The one list for every choice — open questions, applied defaults, and deliberate builder discretion are statuses here, never separate sections. Each owner question carries its level while open, and its recommended option inside the Decision line.>

### D-001 — <decision title>
- **Status:** Open (Level 1|2|3) | Tentative (Level 1|2|3) | Accepted | Parked | Implementation discretion
- **Decided by:** owner | coordinator
- **Decision:** <the choice; while Open or Tentative, the question itself with its recommended option>
- **Reason:** <one line — the rule, evidence, or tradeoff that settles it>
- **Affects:** <REQ and AC ids>
- **Evidence:** <path of the analyst, critic, or spike report that settled it or holds the rejected alternatives, when one exists>

## 6. Build hints
<Advisory only, for whoever builds next. Never file paths, function names, steps, or a task list.>

- **Shared contracts:** ...
- **Files many requirements touch:** ...
- **Known ordering needs:** ...
- **Requirement groups (non-binding):** <REQ ids grouped by area, each group with a rough line count>

## 7. Readiness
<One line: the blockers left, or `none`, and the residual risks.>

## Appendix
<Write only the parts whose trigger fires ("Appendix triggers"); omit every other part without a placeholder.>

### A. Actors and authorization
| Operation | Actor / identity | Resource scope | Ownership / tenant condition | Required state | Allow or deny | Observable denial behavior |
|---|---|---|---|---|---|---|

| Sensitive field or data class | Who may view | Who may modify | Redaction or disclosure rule |
|---|---|---|---|

### B. States and transitions
| From state | Trigger | Guard / permission | To state | Side effects | Invalid-transition behavior |
|---|---|---|---|---|---|

### C. Data, persistence, and migration
<Entities and relationships, identity and cardinality, source of truth, mutability and audit, lifecycle and retention, consistency and atomicity, access patterns and scale, sensitive-data classification — only what the change touches. Existing projects, per `.agents/rules/migrate-projects-never-shim.md`: every stored shape that changes, how the migration converts every existing project, and, for a value that cannot be converted, which part is cleared and which step re-produces it. Never a compatibility path, a mixed-version state, or an old project that fails to open. No DDL.>

### D. Inputs, outputs, and errors
<Per shared error class: trigger, what the user or caller sees, state afterward, whether it is retryable, and the recovery path. State what a user-facing message must convey and what action it should prompt; exact wording is implementation discretion.>

### E. External contracts and dependencies
<Interface shape, ordering, versioning, and delivery semantics. Per dependency: timeout, retry and backoff, fallback, and any cost or rate-limit budget. Configuration and secrets: the source of truth for each value and the behavior when one is missing or invalid. For a new or materially changed LLM call site the feature ships: the model setting it reads, its sampling temperature, its structured-output validation, and the project's prompt-authoring rules — never the model any agent runs on, which `.agents/rules/model-assignment.md` alone owns.>

### F. Concurrency and partial failure
| Situation | Required outcome | State afterward | Retry / recovery | User or operator visibility |
|---|---|---|---|---|

### G. Quality attributes
<Only measurable requirements that apply. For a UI surface: keyboard operability, focus management, screen-reader labeling, and color contrast and motion — Blocker-level, not polish. A kill switch only when `.agents/rules/no-unjustified-killswitches.md` names its operational reason.>
```
