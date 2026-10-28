---
name: spec
description: Create or refine one task-specific, repository-grounded, engineering-ready specification. Specialists research in parallel once, one writer drafts the spec once, critics audit the draft once while the owner answers every question the repository cannot settle; a size budget keeps a small change a small spec. Never implements and never writes a task plan; on approval its completion report names the exact `/implement <spec>` command to start the build.
disable-model-invocation: true
effort: high
---

# Task specification and design workflow

Turn the task in `$ARGUMENTS` into a precise specification for one coherent change. The goal is not a long document: it is removing the behavioral, security, data, contract, and high-cost design ambiguities an implementer would otherwise discover while coding.

The session running this skill is the spec **coordinator**. It frames the work, dispatches the specialists, decides every choice that is not the owner's, edits the specification, and is the only agent that asks the owner anything.

## The flow, start to finish

Every stage runs once. A simple change must never turn into a book-length specification after days of rewrite passes and one-at-a-time questions.

1. **Frame and size** — the document, the task's size class, and its budget (§1).
2. **Research wave** — every relevant specialist at once (§2).
3. **Decide** — the coordinator settles every choice that is not the owner's and picks up the ledger (§3).
4. **Write once** — one writer drafts the whole specification (§4).
5. **Audit and ask together** — critics audit the draft while the owner answers the batched questions (§5).
6. **Close gaps** — targeted edits for every verified finding and answer (§6).
7. **Approve and hand off** (§7).

## Flags

Parse and remove these before reading the task:

- `--requirements-only`: specify behavior and contracts only; record engineering choices as `Open (Level 3)` decisions instead of making them.
- `--design`: force the engineering-design layer once behavior is clear.
- `--workshop`: take the owner's consequential decisions through a decision workshop instead of the batched questions.

Without `--requirements-only` or `--design`, use **adaptive mode**: fully resolve behavior, authorization, data semantics, external contracts, and acceptance criteria; resolve a design decision inside the specification only when leaving it open would force an implementer to invent important semantics, create substantial rework, or add material correctness, security, migration, performance, or operational risk; leave small, local, reversible coding choices to the implementer.

If `$ARGUMENTS` is empty after removing flags, use the task already described in the conversation; ask for one only when neither holds it.

The saved specification is the source of truth across turns: re-read it from disk at session start and after a compaction, and then only the sections about to change. After the draft lands, the coordinator is its only writer and its own edit record is authoritative, so it never re-reads merely to reconstruct what it just wrote; once the conversation holds far more than the saved specification captures, it suggests a compaction.

## Hard boundaries

- Write exactly one specification for the task. The only other files this workflow creates are the specialists' research reports (§2, §5) and ledger notes (§3), each written by its named owner.
- Never modify application code, tests, configuration, dependencies, schemas, migrations, branches, worktrees, commits, or pull requests.
- Never write an implementation task list, a file-by-file plan, estimates, or code. The **Build hints** section is the one exception: shared contracts, files many requirements touch, and known ordering needs, at requirement and flow granularity — never file paths, function names, or steps — and, labeled non-binding, groups of requirement ids that touch separate areas, each group with a rough line count, as input to the cut. That is the one relaxation of the ban on estimates and parallel grouping. Cutting tasks is `/implement`'s job.
- Read code, tests, schemas, and documentation only to discover current behavior, constraints, and established patterns; never turn an incidental detail into a requirement merely because it exists today.
- Name no classes, functions, file layout, or line-by-line algorithms unless an external compatibility constraint makes one part of the contract. A data-model outline, API or event contract, transaction boundary, storage choice, migration strategy, or architecture decision is allowed when material; DDL, migration scripts, and endpoint code are not.
- Never claim every possible case was found: cover every materially distinct behavior and record residual uncertainty.

## 1. Frame and size

1. **Resolve the document.** Update an explicitly named specification; else reuse an existing specification for the same task; else create `docs/specs/<YYYY-MM-DD>-<short-slug>.md`, keeping a ticket identifier in the name when there is one. Read accessible ticket contents instead of asking the owner to repeat them.
2. **Note mode** lives at `.agents/skills/spec/references/note-mode.md` — read it when the task source is an accepted decision note under `docs/decision-notes/`, before step 2.
3. **Reuse.** When reusing a specification, check its cited evidence against the current repository: before reading any grounding artifact body, follow `.agents/references/grounding-freshness.md`, the single owner of the staleness-check protocol and of what each exit code obliges you to do. When material evidence moved, re-dispatch `spec-discovery-scout` scoped to exactly that evidence instead of reading it in the coordinator's own context. A `Confirmed` claim the fresh evidence contradicts becomes an open choice again.
4. **One concern per specification.** When the task bundles distinct concerns — different actors, data domains, or acceptance criteria that share no flow — split it into separate specifications before anything else.
5. **Size class.** Pick one and state it in the specification's header. The budget is hard and counts the whole file, appendix included; a scenario is one `AC-` line:

| Class | Fits when | Budget |
|---|---|---|
| Small | one behavior change, a defect fix, or a contained addition | ≤ 150 lines, ≤ 15 KB, and ≤ 8 scenarios |
| Medium | several flows, or one new contract | ≤ 350 lines, ≤ 35 KB, and ≤ 20 scenarios |
| Too big | more than a medium specification holds | split into specifications that each fit, each buildable in about a day |

A specification exceeds its class only on the owner's explicit yes, asked with the owner's other questions (§5); without it, the coordinator cuts scope or splits.

6. **Name the areas, then pack them.** List the files the change touches — `rg -l` over the task's own terms, reading no bodies — and write them into one area packet at `tmp/spec-packets/<spec-slug>.md`: for each file, its outline and the regions the task's own terms name, quoted, not restated. Every specialist, the writer, and the critics read that packet first instead of each rediscovering the same files: 58–61% of the helpers' first-time reading in the October specs repeated a file another helper of the same spec had already read. *Standalone degradation: upstream assembles this packet with `code_packet.py`; here the coordinator writes it directly.*
7. **A tiny change runs no wave.** When the change touches only files the coordinator can read in full itself and adds no actor, state, persisted data, or external contract, it skips the research wave (§2) and the critic wave (§5), writes the specification from what it read, and asks the readiness question (`references/quality-audit.md`) of its own draft; the owner can still ask for the full flow.

## 2. Research wave

The dispatch mechanics — the delegation package, the report paths, fitting a wave into the free slots, and status readouts — live at `.agents/skills/spec/references/orchestration-and-parallelism.md` — read it when dispatching any specialist, writer, or critic.

Dispatch every relevant specialist in **one wave, all at once**:

- `spec-discovery-scout` — always: current behavior, terminology, tests, schemas, interfaces, and the project's stated invariants; plus the failure-class sweep whenever the task is a defect.
- `spec-contract-analyst` — whenever the task alters flows, authorization, persistence, a UI surface, or an LLM call site.
- `spec-risk-analyst` — whenever the task touches dependencies, security boundaries, concurrency, cost budgets, or a material engineering design decision; it also proposes two to four distinct candidate approaches for each such decision.

The wave fits the slot count N (`.agents/config.toml`, `[worktrees] max_concurrent`): when more specialists apply than there are free slots, one agent takes two lenses, so the whole wave still starts at once.

Each lens has its own analysis reference, passed by path to the specialist that owns it and later to the writer:

- **Authorization** lives at `.agents/skills/spec/references/authorization-analysis.md` — read it when the task involves a resource that needs an authorization decision.
- **Data and persistence** lives at `.agents/skills/spec/references/data-persistence-analysis.md` — read it when the task involves data that persists.
- **UI and frontend** lives at `.agents/skills/spec/references/ui-frontend-analysis.md` — read it when the task has a UI or frontend surface.
- **Failure class** lives at `.agents/skills/spec/references/failure-class-analysis.md` — read it when the task under specification is a defect.

**The scout writes `docs/specs/grounding/<spec-slug>.md` itself** and returns a bounded card naming that path. That file is the shared grounding artifact: file inventory, symbol map, and the excerpts the scout actually used. Its first two lines are exactly:

```text
Derived-from-commit: <full sha>
Written: <YYYY-MM-DD>
```

That syntax is fixed, because `scripts/spec_staleness.py` parses `Derived-from-commit:` to anchor every later freshness check. Write to a 20,000-character target and never trim, thin, or drop a real finding to reach it, because that number is a writing budget and never a ceiling on what the record may carry.

The coordinator records the path and does not read the body. The writer, the critics, and `/implement`'s builders read it instead of re-reading source, and every later stage verifies against source only for the specific claim under test. Measurement history: design-notes.md §The grounding artifact file-read measurement. Each analyst writes its report to `docs/specs/audits/<spec-slug>-<role>.md` in at most 8,000 characters: one line or short paragraph per finding, each citing `file:line` and the evidence for it, never restating what the grounding artifact or the source already says — a reader opens the cited line instead — and ending with an **Open decisions** section.

**Why one wave.** The owner chose it on 2026-10-06: a scout-first queue made every specification wait on one agent before the rest could start. The cost is some repeated reading, kept small by the size budget, by the areas framing already named (§1), and by each analyst reading source for its own lens only — mapping current behavior in general is the scout's job alone. The scout's findings are one agent's reading, not ground truth: any later agent whose own reading contradicts the record reports the contradiction rather than deferring to it.

## 3. Decide

When every card is in:

1. **Read only the decisions.** The coordinator reads the cards and each analyst report's **Open decisions** section — never the rest of a body.
2. **Pick up the ledger.** List the carried findings near the files the scout's inventory says the change touches — search `docs/decision-notes/carried/` for notes whose related files share a folder with one of those files — and give each note one ending: the specification takes it on (scope plus its own scenario under the requirement that delivers it, so the build that delivers it deletes the note); the evidence proves it already resolved — fixed directly, made moot by an architectural change, or no longer reproducing — or not real, so the note is deleted and the completion report names the tree fact that proves it; or it stays for a later run. *Standalone degradation: upstream lists and removes notes with `carried_findings.py`; here the coordinator searches and edits the note files directly.*
3. **Carry what lies outside.** A real defect the research found outside what the specification takes on becomes one ledger note under `docs/decision-notes/carried/` (`.agents/rules/findings-go-in-decision-notes.md`).
4. **Classify** every open choice by level — the four levels and who answers each live at `.agents/skills/spec/references/questioning-protocol.md` — read it when a choice needs classifying or before asking the owner anything.
5. **Decide what is not the owner's.** Every choice the repository's rules, evidence, or established patterns settle is decided now and logged as a coordinator decision the owner can override at approval.
6. **Collect the owner's decisions** — every choice step 5 could not settle, however many, each with a recommended option.
7. **Empirical choices** live at `.agents/skills/spec/references/decisions.md` — read it when a choice depends on runtime behavior, when a spike brief returns, or when applying the owner's answers.

## 4. Write once

**A document body over 8,000 characters is written by a dispatched `document-writer`** (`.agents/specialists/document-writer.md`), which returns only the path it wrote and that file's byte size; the orchestrator then reads back only the sections it must act on. The threshold is exclusive: a body of exactly 8,000 characters is written by the orchestrator itself, and only a body above that reaches the writer. It decides who writes the document, never how long the document may be, and no real finding is ever trimmed, thinned, or dropped to land on either side of it.

The writer is dispatched **once per specification**. Every later change is the coordinator's own targeted edit to the named section, never a second full rewrite.

The writer's brief carries the template at `.agents/skills/spec/references/spec-template.md` — read it when drafting or auditing a specification; it holds the writing rules, how scenarios become the test plan, the flow and coverage checklists, the ten sections, and the appendix triggers — plus the size class and budget, the research report paths, the coordinator's decisions, each owner question with its recommended option written in as `Tentative`, the ledger notes taken on, and the mode.

## 5. Audit and ask together

1. **Critics first, in the background.** The critic wave lives at `.agents/skills/spec/references/quality-audit.md` — read it when dispatching the critics or acting on their findings. A small specification gets one `spec-adversarial-critic`; a medium one up to three at once, one lens each.
2. **Then the owner's questions.** Save the specification, then ask every owner decision in back-to-back `AskUserQuestion` batches (`references/questioning-protocol.md`); the critics keep working while the owner answers.
3. **No owner decisions** — skip asking.

## 6. Close gaps

1. **Apply the answers** in targeted edits to every section each one touches (`references/decisions.md`).
2. **Verify every critic finding** against the specification and the repository. Fix each evidence-backed one with a targeted edit and drop unsupported speculation. A finding that needs a choice is decided by the coordinator and logged for override at approval when the repository settles it; otherwise it goes to the owner as one more batch (`references/questioning-protocol.md`).
3. **No re-audit by default.** Only when an answer or fix changed scope, permissions, state or data semantics, or a contract materially, re-dispatch the one specialist that owns the changed sections, once, on those sections only.
4. **Check the budget.** Measure the file with `wc -lc` before the approval question. Over its class without the owner's yes, cut the appendix first by citing the research reports instead of restating them, then cut scope, or split.

## 7. Approve and hand off

### Readiness

- **`Readiness: Requirements incomplete`** — while any Level 1 or 2 blocker, permission blocker, contradiction, or major acceptance gap remains.
- **`Readiness: Requirements ready`** — behavior, scope, permissions, data semantics, contracts, flows, failures, UI and accessibility requirements where applicable, and acceptance criteria are complete; no Level 1 or 2 blocker remains; every critic finding is closed; remaining Level 3 decisions are listed. This is the maximum in `--requirements-only` mode.
- **`Readiness: Engineering-ready`** — in adaptive or `--design` mode, everything above holds; material Level 3 decisions are accepted or deferred with a safe boundary; storage, transaction, contract, integration, migration, and operational choices are constrained where relevant; the readiness lens found no unresolved blocker. It never means code was planned.

### Approval

Before moving `Status` past `Draft` or `Ready for review`, ask one explicit final `AskUserQuestion` — "Approve this specification for handoff to implementation?" — naming the coordinator's own decisions the owner may override, and set `Status: Approved` only on an explicit yes. Reaching `Readiness: Engineering-ready` never implies approval, and an empty or auto-resolved answer is not that yes (`.agents/rules/consent-empty-answer.md`).

### Completion report

Respond briefly with:

- the specification path, status, readiness, mode, and size class, with its measured lines and bytes against its class budget;
- owner answers taken and coordinator decisions made;
- which specialists and critics ran;
- Build hints, or `none`;
- unresolved Level 1 or 2 questions and material Level 3 decisions, or `none`;
- ledger notes written, removed, or taken on, each removal with the tree fact that proves it — they travel with the specification when it is committed;
- significant residual risks or coverage limits;
- a reminder that `Readiness` reflects audit completeness, never approval.

Draw it only from the specification's approved part (`references/spec-template.md`'s lead paragraph names it); never surface the research appendix's internals.

### Build hand-off (when Engineering-ready and Approved)

1. **Context Compaction Recommendation:** recommend running `/compact` or starting a fresh session before the next command, so the build starts on a small context.
2. **Copy-Pasteable Build Command:** give the exact command in a standalone code block:

```
/implement [REL_PATH_TO_SPEC]
```
*(substitute `[REL_PATH_TO_SPEC]` with the real relative path to the approved specification, e.g. `/implement docs/specs/<spec-filename>.md`)*.

Do not start a build, do not offer a task plan, and do not begin coding.
