# Orchestration and parallelism

This reference belongs to the spec workflow's dispatch mechanics — read it when dispatching any specialist, writer, or critic.

The main conversation is the **spec coordinator**. It owns the owner conversation, every decision, and the specification file.

## Who writes what

- The `document-writer` writes the specification's one draft; after it, only the coordinator edits the specification (`SKILL.md` §4).
- Each specialist writes only its own report — the scout `docs/specs/grounding/<spec-slug>.md`, an analyst `docs/specs/audits/<spec-slug>-<role>.md`, a critic `docs/specs/audits/<spec-slug>-critic-<lens>.md` — and modifies no other file.
- Only the coordinator calls `AskUserQuestion`; no question is delegated.
- Every writer uses its assigned paths in the outer coordinator's spec worktree. Only the outer coordinator operates Git or publishes the shared PR.

## The specialists

- `spec-discovery-scout`: current behavior, terminology, constraints, tests, schemas, interfaces, evidence, and failure-class sibling sweeps for defects.
- `spec-contract-analyst`: actors, state flows, transitions, authorization matrices, data semantics, lifecycle, UI and accessibility requirements, and `.agents/rules/prompt-authoring.md` compliance.
- `spec-risk-analyst`: security, privacy, abuse, dependencies, failure modes, concurrency, compatibility, operational risk, candidate approach generation, and decision evaluation.
- `spec-adversarial-critic`: the specification-quality audit and the implementation-readiness simulation.

These specialists are registered in this repository. If one is unavailable, state that once — it signals a registration gap, not an expected state — then dispatch a read-only Explore agent under the same brief file at `.agents/skills/spec/agents/<role>.md`: the prompt carries that brief's repo-root-relative path, tells the worker to read it first and operate under it, and states the repository root so the path resolves without a cwd assumption.

## Delegation package

Every dispatch carries only what the worker needs:

- the task statement and its source;
- the specification path, if it exists, and its size class;
- the coordinator's decisions relevant to the lens;
- relevant repository areas already identified — the areas framing named — the area packet's path (`tmp/spec-packets/<spec-slug>.md`), and the history packet's path (`tmp/spec-packets/<spec-slug>-history.md`), read before opening any source (`SKILL.md` §1);
- for the scout, the grounding artifact path with its fixed first two lines and its writing target (`SKILL.md` §2), so every later reader can run the freshness check instead of re-reading source;
- the lens, given as the brief file path — `.agents/skills/spec/agents/<role>.md`, repo-root-relative with the repository root stated — never as inlined brief text;
- the single report path the worker writes, and the bounded card it returns; an analyst's report also ends with an **Open decisions** section listing each choice the specification must make, candidate comparison per `.agents/skills/spec/agents/risk-analyst.md` (and `.agents/workflows/architect.md` for structural candidates), a recommendation, and whether the choice is the owner's;
- the explicit instruction to modify no file except that report;
- `If you stop before covering everything in your assigned scope — for any reason — name the exact surface you did not reach in a "Not covered" section. An incomplete report that says what it missed is correct; one that reads as complete when it is not is a defect.`

The coordinator itself never reads or inlines brief text: the brief reaches the worker either as a registered agent type's own definition (harness-loaded) or as the brief path above, which the worker reads first.

**Do not put a tool-call budget in a delegation prompt.** A cap truncates most read-only agents before they finish, and truncation is not free, because the coordinator re-dispatches against the gap and the replacement pays a fresh cold prefix — costing more than the cap saves.

The handback contract survives on its own merit, because it costs nothing and makes an incomplete report honest. `.agents/hooks/inject_subagent_handback_contract.py` injects it at `SubagentStart` for every `spec-*` type, so it arrives even when a delegation prompt omits it — that hook is context-only and cannot bind an agent to anything, so keep the line in the prompt too.

Require workers to label claims as `Confirmed` (supported by task text or repository evidence), `Inferred` (reasoned but not directly established), `Unknown` (a material gap), or `Recommendation` (advisory, not a settled requirement), and to cite durable evidence: relative paths, symbols, tests, schemas, or document sections.

## Fitting a wave into the slots

A wave's agents are dispatched together, in one response, so they run at once. The slot count is N (`.agents/config.toml`, `[worktrees] max_concurrent`; `.agents/AGENTS.md`'s Agent Orchestration section). When more agents apply than N, combine lenses — one agent's brief names two — so the wave still starts whole. When a queue is ever unavoidable, a queued batch starts as soon as a slot frees (one completion or one merge), never only after the whole running batch drains.

## Fan-in

Once a wave's cards are in: deduplicate overlap, resolve disagreements with evidence, integrate only supported findings, and never paste raw reports into chat or the specification.

## Status readouts

At each stage change the coordinator posts a one-line readout — the stage, the agents running, and the open items — so the owner is never left without progress during a long wave. A `status` or `progress` message from the owner asks for one on demand.
