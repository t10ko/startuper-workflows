---
name: code-review-fix-loop
description: >-
  RUNS EXACTLY ONCE PER BODY OF WORK, AT THE VERY END, OVER THE WHOLE COMBINED
  DIFF — never per task, never per task group, never per worktree, or partway,
  never a second time. One review round: REVIEW→SYNTHESIZE→FIX→VERIFY, then
  code-simplifier once, then the project's verify command once; whatever the
  round leaves unfixed is carried as ledger notes, never re-reviewed.
  Dispatches code-reviewer, silent-failure-hunter, security-reviewer,
  pr-test-analyzer, typing-contract-reviewer, prose-accuracy-reviewer, and
  the area specialists its change touches, in parallel over the whole diff.
  Judges one list before any fixer, then fixes it in a few file-disjoint
  batches — never one fixer per finding, at most N fixers running at once —
  in parallel integration-tip worktrees, landed by rolling merge with quick
  checks. Never pushes. Use when the user says "review and fix this PR", "run
  the review loop", "autofix the review findings", "clean up this diff until
  review is happy", or invokes /code-review-fix-loop.
disable-model-invocation: false
argument-hint: "[--scope <path>]"
---

# code-review-fix-loop

One review round over the scoped diff: REVIEW → SYNTHESIZE → FIX → VERIFY, then `code-simplifier` once, then the project's verify command (`[project] verify_cmd` in `.agents/config.toml`) once, report, and stop. REVIEW and SYNTHESIZE read the diff in place; FIX dispatches `sdd-implementer` fixers into worktrees acquired from the cap-managed pool and lands each batch's branch by rolling merge. Nothing is reviewed a second time: what the round leaves unfixed is carried as a ledger note (Step 7). The loop's only git writes are the baseline commit it requires before FIX, the batch-branch merges it lands, and the ledger notes it commits; it never pushes.

Parse `--scope <path>` (default: whole repo) and every `--spec <path>` (an approved spec the diff delivers, repeated once per spec; `/implement` always passes one per run spec) out of `$ARGUMENTS` before Step 1.

## Run this once, at the very end, over everything combined — never in pieces

**This skill runs exactly once per body of work, after all of that work is
finished and combined into one diff.** Never once per task, never once per task
group, never once per worktree, never once per wave, and never as a "quick pass"
partway through. It is the last thing that happens before a human looks at the
change, and there is only ever one of it.

Running it in pieces is the expensive failure it exists to avoid: every extra
run re-reads the whole diff from scratch, multiplying the cost by the number of
pieces while finding the same cross-cutting problems over and over. A finding
that spans two pieces cannot be seen at all until they are combined, so the
split runs cost more and see less.

When this skill runs as part of a `/implement` run, that skill's Landing step is
the single place it is dispatched from, and `/implement` is the owner of when —
see `.agents/skills/implement/references/landing-and-pr.md`.

**One round, by the owner's decision of 2026-10-08.** The loop used to repeat
review rounds until a pass came back clean, under a narrowing funnel. Measured
runs paid for every extra round with a full set of reviewer prefixes while the
later rounds mostly re-found the earlier rounds' own fix fallout. A second
round is never dispatched: `.agents/hooks/limit_review_loop_iterations.py`
refuses a second `code-reviewer` dispatch inside one run. A run is one
invocation of this skill: elapsed time never ends it (a fix phase has been
measured at about 72 minutes), and only Step 1's clear starts the next.

## When to use

- All the work is done and combined, and the complete change needs one review-and-fix pass before a human sees it.
- The user invokes `/code-review-fix-loop` directly on a finished body of work.

## When NOT to use

- Any part of the work is still unfinished, still in another worktree, or still unlanded — wait until everything is combined, then run once.
- A single task, group, or file just finished and it is tempting to review "just that" — that is the split this skill forbids.
- The scoped diff is empty — say so and stop; there is nothing to review.
- The user wants a single one-shot review with no autofix — dispatch the `code-reviewer` agent directly instead.
- The user wants the change implemented, not just cleaned up — this skill only fixes findings against work already done; it does not design or implement new behavior.
- The user wants the eventual push to happen automatically — out of scope everywhere in this repo (`.agents/rules/block-git-mutations.md`). The loop lands fixes as merges on the integration branch; the human reviews the result and pushes.

## Steps

### 1. Scope the diff

Start the run: clear this session's review-round count, once, before anything else in this step.

```bash
python3 -m agentic_workflows.review_loop_iterations clear
```

The dispatch hook counts `code-reviewer` dispatches per session and never expires the count with time, so this command is what makes this invocation's round the first. On a nonzero exit the count stands: name the command's stderr in the Report and carry on.

```bash
git rev-parse HEAD                  # run ONCE, before anything lands — this commit is BASE
git status --porcelain              # lists untracked (`??`) new files, which a diff never shows
```

- The scoped diff is `git diff BASE` (plus the `??` entries from `git status --porcelain`). BASE is the state this run's work began from: inside a `/implement` run that skill passes it — the main commit it last merged into the run branch (`.agents/skills/implement/references/main-sync.md`), so `git diff BASE` is exactly the run's own change; standalone it is HEAD as of this step.
- If the scoped diff is uncommitted working-tree state and fixes are wanted, commit that work to the run's branch before the first fix dispatch — one baseline commit; it is the material under review, not something the loop authored — and keep BASE at the commit before it. The fix phase's worktrees sync to the integration branch tip and cannot see uncommitted changes.
- If `--scope <path>` was given, scope the commands to that path (`git diff BASE -- <path>`, `git status --porcelain -- <path>`).
- `??` entries inside scope are new files — read them directly (treat the whole file as "added") rather than assuming the diff covers everything in scope.
- If both come back empty inside scope, stop and report that there is nothing to review. Do not manufacture findings.

Write this step's output to one snapshot file the reviewers read, instead of having each of them re-derive the same diff (drop every `-- <path>` below when unscoped):

```bash
mkdir -p verify/review_reports
SNAPSHOT=verify/review_reports/code-review-fix-loop-diff.md
# Track intent-to-add for untracked files so the diff naturally includes them as standard unified diffs
git add -N -- <path> 2>/dev/null || git add -N .
{
  echo '## git diff BASE'; git diff BASE -- <path>
  echo '## git status --porcelain'; git status --porcelain -- <path>
} > "$SNAPSHOT"
```

- Before dispatching anything in Step 2, confirm `$SNAPSHOT` exists and is non-empty. A missing or empty snapshot is not evidence of a clean diff — it means the write failed or this step ran out of order. Fix that and re-run this step; never dispatch reviewers against it. (`verify/` is gitignored, so the snapshot never leaks into the reviewed diff.)
- Write the review's **code packet** too — every function the diff changed, in full, with the signatures of what each relies on and its callers — at `verify/review_reports/code-review-fix-loop-code.md`, so no reviewer or fixer re-reads whole files to see them. *Standalone degradation: upstream assembles this packet with `code_packet.py`; here the loop's coordinator writes it directly from the diff.*
- Then write one **lens-scoped snapshot** per conditional lens you will dispatch — `verify/review_reports/code-review-fix-loop-diff-<lens>.md`, holding only the hunks whose files that lens's "Fires when" row names — and hand each lens its own path in Step 2. Only the always-on `code-reviewer` reads the full snapshot; every lens reading the whole diff pays for file types it cannot review. The full snapshot stays the fixers' and the report's reference.

### 2. REVIEW — dispatch every applicable lens once, in parallel, over the whole diff

Seven review lenses exist. Up to six are dispatched in the review round; the seventh (`code-simplifier`) runs once, after the fix phase (Step 6). Every lens whose condition holds against the scoped diff is dispatched exactly once, over the whole snapshot. Skip a lens outright when its condition does not hold — never dispatch it just to have it report "not applicable" — and record each skip with its reason for the Report.

**No separate duplication reviewer exists.** The deterministic duplication scan still runs (below); its Critical-row candidates — 3+ occurrences of one underlying block, or a block touching security/data-integrity logic — reach the fix phase as findings through lens 5's escalation gate, and everything else is ordinary duplication, which the Step 6 simplifier pass extracts. Never dispatch a duplication classifier, and never promote an ordinary duplicate into the fix phase because it "looks bad".

| # | Lens | Dispatch | Fires when |
|---|---|---|---|
| 1 | General code quality / rule conformance, plus comments and docstrings when scope adds or changes a comment or docstring | Registered subagent, dispatched by name: `code-reviewer` — the round marker the dispatch cap counts | Always |
| 2 | Silent failures / error handling | Registered subagent, dispatched by name: `silent-failure-hunter`. Report findings only — do not edit any file. | Scope touches executable source (`.py`, `.ts`, `.tsx`, `.sh`, `.sql`) |
| 3 | Security (OWASP Top 10, secrets, injection, `shell=True`) | Registered subagent, dispatched by name: `security-reviewer`. Report findings only — do not edit any file. | Scope touches boundary surfaces (routes, auth, SQL, subprocess, network/LLM clients, file I/O, dependencies) |
| 4 | Test plan coverage, acceptance criteria, and test cleanup | Registered subagent, dispatched by name: `pr-test-analyzer`. Report findings only — do not edit any file. | Scope touches a test file (`tests/**`, `test_*.py`, `*_test.py`, `*.test.ts`, `*.test.tsx`) or a spec is supplied |
| 5 | Typing contracts: antipattern classification + type-declaration audit + duplication Critical-row gate | Scanners run by the coordinator (below), plus one registered subagent, dispatched by name: `typing-contract-reviewer`, pointed at the scan outputs. Classify, audit, and gate only — do not edit any file. | Scope touches any `**/*.py` source file, and (the scanner finds ≥1 changed-line candidates OR the scope introduces/changes a type declaration) |
| 6 | Prompt authoring prose accuracy, contradictions and unclear instructions | Registered subagent, dispatched by name: `prose-accuracy-reviewer`. Report findings only — do not edit any file. | Scope touches the project's prompt/system-instruction sources, LLM prompt call sites, or agent instructions (`AGENTS.md`, `.agents/rules/**`, `.agents/skills/**`, `.agents/specialists/**`) |
| 7 | Code simplification + ordinary deduplication | Registered subagent, dispatched by name: `code-simplifier` — it edits files directly | Once, after the fix phase — never here, see Step 6 |

**Never dispatch a lens as a generic or `Explore` agent that loads a
specialist file.** Every lens above is its registered agent definition,
dispatched by that exact name, with no model argument: each definition pins
its own runtime configuration, and `.agents/rules/model-assignment.md` alone
decides which.

For lens 5's antipattern half, run the scanner yourself before dispatching the classifier — it's deterministic, don't delegate it:

```bash
python3 .agents/scripts/extract_python_antipatterns.py --paths <the touched .py paths from Step 1> --output verify/antipattern_reports/code-review-fix-loop-candidates.md
```

Scope the command to exactly the touched paths from Step 1 — a per-diff pass, not a repo-wide sweep. The scanner scans whole files, so filter its report to candidates whose cited line falls on a changed line of the scoped diff (write the filtered report beside the original) before deciding whether to dispatch. If the filtered output holds zero candidates, skip the classifier unless the scope introduces or changes a type declaration, which lens 5 audits even with an empty scanner report.

For lens 5's duplication half, run the scanner yourself — it's deterministic, don't delegate it:

```bash
python3 .agents/scripts/extract_duplication_candidates.py --paths <the same touched paths> --output verify/duplication_reports/code-review-fix-loop-candidates.md
```

If the scanner's output contains `## SKIPPED`, treat the duplication half as skipped: hand no report to lens 5. Otherwise the report has exactly two consumers: lens 5 receives it for the Critical-row escalation gate only, and the Step 6 simplifier receives it as its extraction candidate list.

**Parallel dispatch mechanism** — this is the load-bearing part:

> Issue all dispatches in the same response and they run in parallel. Multiple dispatch calls in one response = parallel execution. One per response = sequential.

Issue every lens in the table above whose "Fires when" condition holds — the always-on one plus whichever conditional ones apply — as separate dispatch calls **within the same response turn**. Never write a fixed list of lens numbers here: an enumeration silently freezes out every lens added to the table afterwards. Within a batch, do not spread the calls across multiple turns and do not wait for one to return before dispatching the next — see the concurrency cap below for how batches are bounded.

**Max N concurrent agents**, per `AGENTS.md`'s Agent Orchestration section — N from `.agents/config.toml` (`[worktrees] max_concurrent`, read via `agentic_workflows.worktree_capacity.load_max_concurrent_worktrees`; never hardcode it). Dispatch in batches no larger than N, every call in one batch issued in the same response, and a queued batch starts as soon as a slot frees (one completion or one merge), never only after the whole running batch drains. Dispatch every lens and fixer as a background dispatch (`run_in_background: true` on Claude Code; the host's background flag on ZCode) so a completion notification re-invokes you and the refill is evaluated on that wake, then close the turn — inside a `/implement` run its dispatch-mode invariant ("No dispatch blocks the lead's turn") governs this loop too. Same-turn blocking dispatch is only the fallback for a host with no background mode: no completion re-invokes you there, so reporting waits for batch boundaries. Read-only reviewers consume API quota exactly like writing agents, so the cap applies here too.

Every dispatch prompt includes: that lens's snapshot path — the lens-scoped `verify/review_reports/code-review-fix-loop-diff-<lens>.md` for a conditional lens, the full `code-review-fix-loop-diff.md` for `code-reviewer` (never the diff inline, and never an instruction to re-derive it) — the code packet's path when that lens's snapshot holds a source file, an instruction that an empty or unreadable snapshot is reported back as an explicit failure — never as "no findings" — an explicit read-only/no-edit instruction, the report path `verify/review_reports/<lens>.md` for a lens whose definition writes its report to a path its brief names, and, when `--spec` was given, every `--spec` path for `pr-test-analyzer`, which audits each spec's scenarios and cites each untested one by spec path and id.

### 3. SYNTHESIZE — normalize severities, judge every finding, partition into batches

Do this in the coordinator, after all dispatched reviewers return — always a full pass over every finding. Findings the caller hands in — `/implement` hands in every finding the build held: its builders' and merges' findings, its lint failures, and the carried notes it picked up — join the list, are deduped with the reviewers' (step c), and are judged like a reviewer's; a handed-in finding is also placed by that file's section 2, which may carry it instead of fixing it. This is the run's one fix wave for everything: one dedupe, one judgment, one set of batches.

**a. Normalize the vocabulary.** Map every finding to one of Critical / Important / Minor:

| Source lens | Native vocabulary | → Critical | → Important | → Minor | Not a finding |
|---|---|---|---|---|---|
| `code-reviewer` | 0–100 confidence (only ≥80 reported); a comment recording an unfixed problem | 90–100; a comment recording an unfixed problem | 80–89; a stale comment | — | <80 (already filtered by the agent) |
| `silent-failure-hunter` | CRITICAL/HIGH/MEDIUM | CRITICAL | HIGH | MEDIUM | — |
| `security-reviewer` | CRITICAL/HIGH/MEDIUM | CRITICAL | HIGH | MEDIUM | — |
| `pr-test-analyzer` | Untested scenarios / Undelivered acceptance criteria / Weak assertions / Cleanup candidates | an untested planned scenario or undelivered acceptance criterion | a weak assertion | a delete-or-merge candidate | a request for a test the plan never named (drop) |
| `typing-contract-reviewer` — classifier | `FIX_IN_BATCH`/`LEGIT_BOUNDARY`/`FALSE_POSITIVE`/`NEEDS_REVIEW` | `FIX_IN_BATCH` where the escape hides a real runtime risk | `FIX_IN_BATCH` otherwise | — | `LEGIT_BOUNDARY`/`FALSE_POSITIVE` (drop); `NEEDS_REVIEW` (hold — see below) |
| `typing-contract-reviewer` — declarations | CRITICAL/HIGH/MEDIUM/LOW | a type constructible into a domain-invalid state | an encapsulation gap past the declared interface | more surface exposed than the type needs | a design choice no rule forbids (dropped by the lens) |
| `typing-contract-reviewer` — duplication escalations | Critical row only | 3+ occurrences, or security/data-boundary logic | — | — | an ordinary duplicate — Step 6's material |
| `prose-accuracy-reviewer` | its pattern-table severities | CRITICAL | HIGH | MEDIUM | positive findings and the false positives its own table names |

Severity decides batch and merge order. It does **not** decide whether to fix at all — that is the judgment below.

**b. Judge every finding against the actual diff before acting.** Re-read the flagged `file:line` in the current diff and sort the finding into exactly one bucket, by section 1 of `.agents/skills/implement/references/finding-admission.md`:

- **Real defect** → the code as it stands goes wrong on an event that is only waiting to happen, or it already breaks a standing project rule, and the finding carries its proof — queue it, tagged with its severity. A reviewer's finding carries its proof as the quoted lines at its `file:line`.
- **Already handled** → the diff already addresses it — drop it, record why.
- **No proof** → the finding names no `file:line`, or nothing that shows the problem — refuse it as `not reproduced: no proof given`.
- **Own spec or plan** → the finding is about any of the run's own specs or its plan document — refuse it as `own spec or plan`.
- **Wrong / overfit / suggestion** → the reviewer misread the code, the suggestion doesn't fit this codebase's contracts, it needs an event nobody knows will ever come, or it goes wrong only after someone first changes the code — drop it, record why. `NEEDS_REVIEW` classifications default here unless your own re-read confirms a real defect.

A test-cleanup candidate from `pr-test-analyzer` is a real defect only when the candidate names the planned test that still covers the behavior and your re-read confirms it; its fix deletes or merges the test, never adds one.

**c. Dedupe across reviewers.** Two lenses flagging the same `file:line` for the same root cause merge into one finding at the higher severity; different root causes on one line stay distinct.

**d. `code-simplifier` is never processed here.** It has no findings list; see Step 6.

**e. Group the confirmed findings into a few fix batches.** A finding is never a task of its own: findings are grouped so each fixer gets a batch worth its start-up cost. Map every queued real defect onto `ReviewFinding` from `agentic_workflows.review_fix_partition` — finding id, severity, and the set of files it touches (a finding citing no file is rejected, so resolve every file set first). One decision applied across many files — a renamed term, one rule repeated in twenty definitions — is one finding citing all its files. Read N once from `.agents/config.toml` via `agentic_workflows.worktree_capacity.load_max_concurrent_worktrees` — never hardcode it, and never write the config. Call `partition_findings(findings, n, repo_root=<integration worktree root>)`. It returns file-disjoint batches in severity order — any two findings touching the same file land in the same batch, and more than N batches merges tail-first by severity until the count is at most N, so the most severe batch merges first. *Standalone degradation: upstream additionally sizes batches by its fix-batch line band (`sizing-agent-work.md` §3.5) inside the partitioner; the standalone partitioner bounds batches by file-disjointness and N only.*

### 4. FIX — dispatch batch fixers in parallel, land by rolling merge

Never fix a finding yourself, and never invent a fixer agent type: the fixer is `sdd-implementer`, dispatched by name with no model argument.

Dispatch one `sdd-implementer` per batch, all in the same response turn — at most N fixers concurrently; when the partition returned more than N batches, queue the rest and start each as a slot frees, exactly like a queued batch in Step 2. The wave's only cap is concurrency and the two-redispatch cap below — no finding is ever dropped for there being too many batches. **A fixer edits only its own batch's findings and only its own batch's files, ever** — two fixers sharing a file corrupt both landings.

**Worktree per fixer.** Each fixer works in its own worktree at the integration branch tip, acquired through `python3 .agents/scripts/worktree_acquire.py acquire` — it prints exactly one worktree path; exit 0 acquired, 1 refused (cap full; wait for a slot or land a batch), 2 undecidable input (fail closed). Pass `--name`, `--branch` (the fixer's branch) and `--run` (the integration branch); `.agents/skills/implement/references/run-state.md`'s "Worktree lifecycle" section shows the call shape and the bootstrap every new worktree gets. Never create a worktree by hand and never edit `.agents/config.toml` to make room.

**Fixer brief.** Write each brief to `verify/review_reports/fix-batch-<batch_id>.md` and dispatch the fixer with that path and nothing else (`.agents/rules/sizing-agent-work.md` §4). **Every path the dispatch and the brief name is absolute** — the brief, the snapshot, the notes path — because the fixer works in its own worktree, where a path relative to the checkout that wrote the brief resolves to nothing. The brief holds: the batch's findings, each one line (`file:line`, severity, what is wrong, its proof, a fix sketch), the full snapshot's and the code packet's absolute paths, the worktree path, the branch to commit on (`review-fix-batch-<batch_id>`), the integration branch to sync to first, a `Work kind:` line (`.agents/rules/sizing-agent-work.md` §1), and an absolute notes path `verify/review_reports/fix-batch-<batch_id>-notes.md`. It states the two hard rules: fix only this batch's findings and files, and **commit the completed work to that branch before reporting**. Before it commits, the fixer runs the project's lint and type checks over exactly the files the batch touched — scoped, never a whole-tree run — plus the project's test command on the tests that reach them.

It also states the quick-fix rules, because a batch is a quick repair, never a planned task: start each finding by re-running or re-reading the proof it carries, and refuse it as not reproduced when that proof does not show the problem; add no new test when an existing check proves the problem, and none at all unless `.agents/skills/implement/references/finding-admission.md` section 1 admits one; delete in the same commit each picked-up carried note the batch fixes; and write the notes file only when it ends BLOCKED or FAILED or notices a problem outside its batch — at most 20 lines, one line per problem as `file:line — what is wrong — its proof`, a fresh fixer replacing the file, never appending; nothing found during the fix wave is fixed in this run, and Step 7 carries what the notes hold.

**Land as each batch completes — rolling merge.** On a `Status: SUCCESS` card, merge the batch's branch into the integration branch — the same one-at-a-time merge `/implement` uses (`.agents/skills/implement/references/build-loop.md`, "Merge a finished task"). Batches are file-disjoint, so when several are ready at once, merge in batch-id (severity) order. After each merge run Step 5's quick checks, then release the worktree with the acquire script's `release` subcommand.

**BLOCKED — fresh fixer, never a resume.** A `Status: BLOCKED` (or FAILED) card stops only that batch: resolve the blocker yourself when it is yours to resolve, then dispatch a **fresh** `sdd-implementer` on the same batch with the resolution in its brief. Before every fresh dispatch, consult `decide_fixer_redispatch` in `agentic_workflows.review_loop_iterations` with this session's ledger from `LEDGER_FILE` (`logs/review_loop_iterations.json` under the main checkout, never a worktree's own `logs/`): the file the hook counts in and Step 1 clears, so these counts end with the run. At most 2 fresh-fixer redispatches per batch per run; persist the returned ledger around the dispatch. A third BLOCKED is final — escalate to the human, or carry the batch's remaining findings (Step 7). A fourth fixer is never dispatched.

### 5. VERIFY — quick checks after every merge

The fixer already ran its batch's tests at its own commit (Step 4), so a merge does not re-run them. After each batch merge, run only the quick checks `/implement`'s merges run (`.agents/skills/implement/references/build-loop.md`, "Merge a finished task", step 3) over the files the merge changed: the conflict-marker check, then the project's commit-gate quick checks over the changed files (for a pre-commit project: `SKIP=pytest pre-commit run --files <changed files>`), each with its output under `logs/`.

A failed check is a real finding. The orchestrator never fixes it: dispatch one fresh `sdd-implementer` on it under Step 4's rules and redispatch cap, or carry it (Step 7). Never leave a known-red merge unreported. No second review round runs over the fixes — the fixers' own checks, these quick checks, and Step 7's one full verification are their verification.

### 6. SIMPLIFY — code-simplifier, once

After the fix phase lands, evaluate whether simplification is needed. **Gate:** If the final duplication scan reports zero duplication candidates (or `## SKIPPED`) and the final scoped diff has fewer than 150 changed source lines, skip `code-simplifier` entirely and record the skip in the Report.

Otherwise, dispatch the registered `code-simplifier` subagent by name, once, against the final scoped diff. Run it like a one-batch fix phase: acquire a worktree, sync to the integration branch tip, have it commit to its own branch, and land by the same rolling merge + quick checks + release as Step 4. It edits directly and narrates only significant changes.

**Its brief includes the final duplication scan report** — re-run `.agents/scripts/extract_duplication_candidates.py` once on the final state and hand it the report path. It extracts a block only when every cited occurrence sits inside its named scope and behavior is preserved exactly, creates at most one shared module per extraction, and names every declined candidate in its card's `Not covered` with a one-clause why.

Include this calibration in the dispatch prompt: earn the suggestion — default to silence; if you're hedging, drop it; the replacement must already exist in this repo or its current dependencies; treat every reuse finding as advisory.

If a quick check fails after its merge, dispatch one fresh `sdd-implementer` fixer on it under Step 4's rules — never re-review and never fix it yourself.

### 7. CARRY AND FINISH — carry what is left, verify once, report, stop

**First, carry what is left.** Every real finding still open — one Step 3 placed out of this run by section 2, a batch a third BLOCKED ended, a red check no fixer resolved, a problem a fixer's notes recorded that section 1 admits — gets an ending under `.agents/skills/implement/references/finding-admission.md`. Inside a `/implement` run, write one ledger note per open finding under `docs/decision-notes/carried/` — after first searching the pool over the finding's files and reusing an existing note for the same problem instead of adding a duplicate (finding-admission §5). Delete each picked-up carried note Step 3 refused as already resolved or not reproduced, its Findings row naming the tree fact that proves it, and commit both on the integration branch before verifying; that run's invocation authorizes these writes (`.agents/rules/findings-go-in-decision-notes.md`). *Standalone degradation: upstream reads and writes this pool with `carried_findings.py`; here the notes are written and deleted directly.* Standalone, name them in the Report and ask the owner once whether to write them as notes.

Run the project's verify command (`[project] verify_cmd` in `.agents/config.toml`) once (per `.agents/rules/auto-skills.md`'s verification-loop) — exactly one full verification per run; the fixers' own checks and the per-merge quick checks of Step 5 are the only verification that runs earlier. Report and STOP. The loop never pushes and never rewrites history — the human reviews the integration branch and pushes when ready.

## Report

On stop, report:

- which of the 6 review-round lenses were dispatched and which were skipped, each skip with its reason
- findings by lens and severity: fixed (by batch), dropped and why (already-handled / overfit / `NEEDS_REVIEW` held), and carried as ledger notes
- fixer redispatches per batch, and any third-BLOCKED escalation
- any nonzero exit of Step 1's clear, with its stderr
- whether `code-simplifier` changed anything (or was skipped by the gate), plus the duplication candidates it extracted and declined
- the final verification result, the batch merges the integration branch now carries, and that nothing was pushed

Never call the change "clean" beyond what the one round and the final checks showed: a carried finding is open, and the Report says so.

## Anti-patterns

- **Dispatching a second review round.** The fixes are verified by the fixers' own checks and Step 5's quick checks; what they leave open is carried, never re-reviewed — the dispatch hook refuses a second `code-reviewer` dispatch.
- **Clearing the round count to get past a refusal.** Step 1's clear marks a new invocation; run again after the hook refused a round, or from any other step, it only hides that the one round was spent.
- **Skipping Step 1's untracked-file check, or treating a missing snapshot as a clean pass.** New files appear only in `git status --porcelain`, and an unreadable snapshot is a coordinator failure, not zero findings.
- **Dispatching reviewers across multiple response turns.** One dispatch per response is sequential, not parallel.
- **Queueing a finding without the Step 3 re-read, or fixing one yourself.** Confirm every finding against the live diff; the fixer is always `sdd-implementer`.
- **Letting two batches share a file, landing an uncommitted batch, or dispatching a fourth fixer.** The file partition, the commit-before-merge rule, and the two-redispatch cap are each load-bearing.
