# Rules

## Structure

Rules live as top-level Markdown files:

```text
rules/
├── agent-worktrees.md
├── architectural-reliability.md
├── auto-skills.md
├── block-git-mutations.md
├── clean-typing.md
├── consent-empty-answer.md
├── deliver-closed-domains-to-producers.md
├── execution-continuity.md
├── findings-go-in-decision-notes.md
├── github-pr-cli.md
├── host-app-detection.md
├── llm-tool-output-validation.md
├── memory-consent.md
├── migrate-projects-never-shim.md
├── model-assignment.md
├── no-hardcoded-pattern-names-in-prompts.md
├── no-overfitted-fixes.md
├── no-real-api-calls-in-tests.md
├── no-unjustified-fallbacks.md
├── no-unjustified-killswitches.md
├── prompt-authoring.md
├── provider-schema-transport-fidelity.md
├── python-antipatterns.md
├── response-contract.md
├── review-loops-remember-and-end.md
├── root-cause-before-guardrails.md
├── single-source-of-truth.md
├── sizing-agent-work.md
├── test-speed-and-warnings.md
└── test-suite-hygiene.md
```

- `agent-worktrees.md` (path-scoped: loads when the worktree tooling, the build or review skills, or the git guard is read; `AGENTS.md`'s Git Workflow section carries the always-on summary) is the agent-facing statement of the agent-owned worktree rule: `.agents.worktrees/<name>` is the one root where `git worktree add` succeeds and where a working-tree-scoped deny-list drops away; force-removing a worktree and force-deleting an `sdd/`/`plan/` branch are separately gated by target, not by standing inside one; shared-repo-state commands (`config`, `remote`, `gc --prune`, `reflog expire`, and `send-pack`) stay blocked everywhere, while `push` keeps its own separate, unchanged canonical-form authorization; and path-based ownership is a guardrail, not a security boundary against arbitrary Bash.
- `architectural-reliability.md` enforces simplicity and design-time fault avoidance: prefer the simplest design, reuse established patterns, and don't abstract around hypothetical variation.
- `auto-skills.md` holds four checklists `AGENTS.md` cites by section name (pre-commit security review, verification cadence, critical-review posture, deliberation calibration), read when the line citing a section applies.
- `block-git-mutations.md` mirrors the git-mutation-blocking hook's deny-list (blocks a specific set of destructive patterns; most git commands are allowed) for passive rule systems.
- `clean-typing.md` enforces repo typing rigor from code review policy, plus the Python style and pytest conventions every `.py` edit follows.
- `consent-empty-answer.md` owns the rule every consent gate cites rather than restates: an unanswered question is never a decision, so no gated write happens without a real yes, and a second unanswered ask routes to the gate's no-approval path.
- `deliver-closed-domains-to-producers.md` requires a field whose legal values form a closed set to deliver that set to the model producing it, by the route matching the set's lifetime, and to fail loud rather than let a value be invented or a violation swallowed.
- `execution-continuity.md` states when an agent keeps going without checking in: once a plan is approved its pace is approved too, and only a real blocker, a decision the plan never settled, or completion justifies stopping mid-plan.
- `findings-go-in-decision-notes.md` puts every noticed-but-unfixed problem in a decision note under `docs/decision-notes/` and nowhere else -- never a code comment, a plan, a run-state file or a commit message; a comment reaching only whoever opens that file is invisible to anyone asking what is still open, and dies with the file.
- `github-pr-cli.md` centralizes how the automated branch/PR workflow talks to GitHub through the `gh` CLI via `agentic_workflows.github_client` — auth (`gh auth login`, no repo secret), the four allowed operations and the `gh` commands behind them, PR `state` semantics (`OPEN`/`MERGED`/`CLOSED`, fail-closed on anything else), the single canonical push form, and what the workflow must never do (merge/close/review a PR).
- `host-app-detection.md` owns the single check for which app is hosting a session (ZCode via `CreateWorkflow`, otherwise Claude Code) and its validity boundary: valid in the top-level session only, with child runtimes receiving app identity from their dispatch brief; every site that branches on the host app cites it by path.
- `llm-tool-output-validation.md` requires every LLM tool output to be validated through a dedicated validation schema/DTO in the project's own idiom, decoupled from the domain model it feeds, checked in one atomic step, with the tool schema derived from that same DTO.
- `memory-consent.md` is the canonical memory-consent protocol: no agent writes a memory record without explicit in-session user consent, reads are never gated, and untracked per-machine memory stores (`~/.claude/**/memory/`, `.remember/`) must never be written to.
- `migrate-projects-never-shim.md` keeps every stored record free of anything the current code would not write: a change that would leave old data behind ships, in the same diff, a tested migration for every existing record, which the agent runs itself after asking the user once at the end of the work and deletes once it has run everywhere; code reads only the current shape, a generic `schema_version` check is the one allowed detection, and "recreate the data" is never the plan.
- `model-assignment.md` is the only place that decides which model a dispatched subagent runs on: the cheapest tier never, a standard-capability model always for any role that changes project source, and a deeper model only for an investigation role whose dispatch states a reason; no plan, tier, or escalation may raise an implementer. Each harness maps tiers onto its own model lineup.
- `no-hardcoded-pattern-names-in-prompts.md` bans naming a specific structural pattern (e.g. "a heading", "a table") in prompt/instruction text as if the name were the fix; teach the general reusable-concept recognition instead.
- `no-overfitted-fixes.md` requires a fix for a confirmed, generally-scoped problem to be designed
  at that same general level (e.g., a judgment-based mechanism) rather than narrowed to match only
  the current test data's specific formatting or convention.
- `no-real-api-calls-in-tests.md` bans real network/provider calls in tests, including via un-awaited background threads/tasks that can escape mocks and the global network guard.
- `no-unjustified-fallbacks.md` bans a fallback, default, or backward-compatibility path without a concrete, stated reason: the condition that reaches it, why continuing beats failing, and confirmation the fallback path itself produces a correct (not merely non-crashing) result; a path accepting old stored data is never justified (see `migrate-projects-never-shim.md`).
- `no-unjustified-killswitches.md` forbids speculative feature flags, config killswitches, and dead fallback toggles without a concrete, stated operational deployment need.
- `prompt-authoring.md` holds the authoring rules for every prompt or prompt fragment sent to an LLM — and for this repository's own agent instructions: negative-first framing, an exact output contract, no hidden reasoning, silent self-validation, no temperature on a model call, prompt prose only in `.md` files loaded through the project's canonical prompt-loading utility, no two instructions disagreeing, and one meaning per instruction.
- `provider-schema-transport-fidelity.md` requires verifying a schema construct survives transport to the configured provider and model before relying on it to enforce a rule on model output.
- `python-antipatterns.md` catalogs Python typing/lint antipatterns (e.g. `Any`, `cast()`, loose `dict`) and the project-preferred fix for each.
- `response-contract.md` is the single source of truth for how every message to the user is formatted and shaped, combining behavioral constraints, visual delimiters, ADHD cognitive ergonomics, dynamic visual modulation, and the full Markdown device palette. It is not projected into `.claude/rules/` at all: on Claude Code a `UserPromptSubmit` hook in `.claude/settings.json` re-injects it on every turn and again after compaction, because only per-turn injection survives a long session without decaying. `tests/unit/test_response_contract.py` pins a 20-line ceiling and asserts the deleted companion files stay deleted.
- `review-loops-remember-and-end.md` (path-scoped to `.agents/skills/implement/` and `.agents/skills/code-review-fix-loop/`, where the build and review loops live; `AGENTS.md`'s Coding Style checklist carries the always-on summary) makes every automatic review or repair loop pass each round a one-line-per-finding ledger of at least the last three rounds, so a fix never brings back a problem an earlier round solved, and gives every such loop a cap that ends in a named fail or accept-last, skipping the review of an attempt it will accept anyway; owner review rounds have no cap.
- `root-cause-before-guardrails.md` requires finding and fixing the root behavioral cause of a bug before proposing a guardrail/validation check as "the fix"; a guardrail is only a safety net added afterward.
- `single-source-of-truth.md` gives a value with one meaning exactly one owner: two writable stores of it is a defect when written, not once they diverge; duplication is collapsed, not synchronized.
- `sizing-agent-work.md` (path-scoped to the build, spec and review skills and the projected agent definitions, where work is cut and dispatched) states the four rules that decide what agent work costs, all derived from 53,622 measured turns in which 98.29% of every billed token was re-read context: a group's thinking tier follows its own work kind rather than the plan's profile, verbatim file relocation is a shell command rather than a model retyping text, tasks are cut along file ownership — a file several requirements need gets one owning task the rest consume, and two pieces fuse only when neither can be shown to work without the other — and a dispatch round trip is capped to a brief sent by path plus a six-line report.
- `test-speed-and-warnings.md` requires a test to stay as fast as possible, never wait on real wall-clock time when a fake clock or equivalent stand-in proves the same behavior, use the smallest proving input, be judged for slowness by processor and waiting time rather than a busy machine's clock time, be made faster (or the reason stated to the owner) when a change adds or edits it and it is measurably slow, and treats a warning as a failing test, fixed at its source.
- `test-suite-hygiene.md` is the single owner of three obligations that keep the suite from re-bloating: a rewrite deletes or migrates the superseded behavior's tests in the same diff, every change states its net test-count and suite-runtime delta (paired retirements or an owner waiver beyond a stated threshold), and every new test states the behavior change it fails on and was observed failing for that reason before it lands.

## What loads, and when

No rule file loads unconditionally on any host. Root `AGENTS.md` is the
always-loaded core: one line per essential rule, each citing the file that
owns the detail, and an agent reads a cited file before doing what its line
governs. Every file here declares `trigger: glob`, with a `globs:` string
that lists exactly the patterns its Claude Code `paths:` key lists, or
`trigger: model_decision` with a `description:` for a file read only when a
line cites it; none declares an always-on mode. ZCode reads only
`AGENTS.md` and the projections under `.zcode/`, never this directory.

## Claude Code projection

Claude Code projects this directory into `.claude/rules/` as one relative
symlink per file (the same per-file symlink pattern `.claude/agents` already
uses) instead of a single directory symlink, so it can control what
auto-loads rather than taking everything here. Two independent mechanisms do
that.

**Exclusion — no symlink at all.** Which files are excluded is defined in
exactly one place, and it is not this file: the `CLAUDE_RULES_EXCLUDED`
constant in `tests/unit/test_claude_projection.py`. Read the set there.
This section deliberately does not restate it — a hand-typed second copy
of a value is a defect the moment it is written
(`single-source-of-truth.md`), and Markdown prose cannot be derived from
a Python constant, so a copy here could only ever be kept in step by
hand. What belongs here is why a file earns exclusion at all: a
prohibition that a live `PreToolUse` hook under `.agents/hooks/` enforces
whether or not any agent ever reads the rule is already in force without
an ambient copy; a rule whose essential line already lives in `AGENTS.md`
reaches every agent through that line, which cites the file to read when
it applies; a file a hook re-injects every turn would double-load from an
ambient copy; and a table of contents — which is what this file is — is
not a rule for an agent to follow.

**Deferral — projected, but carrying a `paths:` frontmatter key.** Claude
Code loads such a file only once it reads a file matching one of the globs,
instead of at session start. A glob ending in `/**` covers that directory
and everything under it; a `paths:` list that is empty, or entirely `**`,
disables deferral and the file loads unconditionally. Which rules are scoped
this way, and behind which globs, is defined in exactly one place, and it is
not this file: the `EXPECTED_DEFERRED_RULE_GLOBS` constant in
`tests/unit/test_claude_rules_payload_budget.py`. Read the set there — this
section restates neither the names nor the globs, for the same reason the
paragraph above restates no exclusion set, and a prose list that has drifted
from the constant is exactly how that goes wrong. What belongs here is
when deferral is safe at all: a rule that can only be broken by editing a
file its own globs already cover has been read by everyone in a position to
break it, while a rule about where to *put* something an agent noticed, or
about a permission it has to know it holds, reaches nobody if it waits for a
matching file to be opened — unless its essential line already lives in
`AGENTS.md`, so every agent holds the rule and the deferred file carries
only its detail.

Two costs of deferral, stated here rather than left to be rediscovered:

- A `paths:` glob must actually cover the code its rule governs. A glob
  matching nothing defers that rule **forever** — strictly worse than either
  excluding the file or leaving it always-on, and completely silent.
- Scoping something `**/*.py` barely defers it here. Every rule carrying
  that glob loads for essentially any agent that opens a Python file —
  deferred in the byte budget but not in practice for Python work. The
  saving is real only for agents that never touch a `.py` file.

Both mechanisms are pinned by tests, because both fail silently otherwise:
the exclusion owner named above, besides holding that set, asserts
`.claude/rules/` holds exactly one relative symlink per non-excluded rule
file, so a symlink cannot quietly appear or vanish; the deferral owner named
above asserts no projected rule loads unconditionally, caps the projected
byte total and `AGENTS.md`'s size, and asserts every declared `paths:`
pattern still reaches a real file.
`tests/unit/test_agents_rules_readme_inventory.py` checks only that those two
pointers still resolve — that each module exists, still defines the constant
named, is named here exactly once and in the same paragraph as that constant,
and that no member of the set being handed over is named in that paragraph.
So a mention in *another* paragraph cannot keep a repointed sentence green,
and a re-added enumeration beside a pointer fails. A decoy inside the same
paragraph still passes — a repointed sentence keeping the old path as a
parenthetical — and that limit is recorded in the test rather than closed,
because closing it means parsing sentences. No test reads a membership claim
out of this prose, because this prose no longer makes one.

## Rules vs Skills

- **Rules** define standards, conventions, and checklists that apply broadly (e.g., "80% test coverage", "no hardcoded secrets").
- **Skills** (`skills/` directory) provide deep, actionable reference material for specific tasks (e.g., `python-patterns`, `golang-testing`).

Rules tell agent _what_ to do; skills tell agent _how_ to do it.
