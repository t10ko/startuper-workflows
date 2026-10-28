State reference for the `/implement` skill: the run record the push guard
reads, the task file that is the run's memory, and the worktree lifecycle.
Each has exactly one writer — the lead.

## The run record

The run record is the file the push guard reads to authorize the run's push,
at `docs/runs/plan-runs/plan-<run-slug>.md` in the main checkout. It has
seven fixed fields and nothing else this run relies on:

```text
Run status: <InProgress|Finished>
Branch: plan/<run-slug>
Integration worktree: .agents.worktrees/<run-slug>
Verify-status SHA: <the commit the closing verification — the project's verify command (`[project] verify_cmd` in `.agents/config.toml`) — passed on, else empty>
Secret-scan-clean SHA: <the commit the secret scan passed on, else empty>
PR URL: <the pull request's URL, else empty>
Terminal outcome: <empty, or how the run ended>
```

The file-edit tools refuse to write it (the protected-path guard); the lead
writes and updates it only through the runtime module
`agentic_workflows.plan_run_state`: create with `write_plan_run_state` at
`record_path_for_branch("plan/<run-slug>")`; update fields with
`update_plan_run_state` (verify-status SHA, secret-scan SHA, PR URL,
`Run status: Finished`, terminal outcome). *Standalone note: upstream wraps
this in `plan_run_record.py`; the module is this repository's equivalent
and its single writer surface.*

## The task file

`docs/runs/build-runs/<run-slug>/tasks.md` is the run's only memory: a
session that resumes reads it and nothing else. The lead updates it in the
same turn as every state change, editing only the lines that changed. Its
shape:

```markdown
Specs: a=docs/specs/<spec-file>.md, b=docs/specs/<other-spec-file>.md
Base: <sha from run start>
Mode: allow-stop=no allow-ask=no allow-defer=no
Phase: tasks | build | main-sync | review | landing | done
Review: none | dispatched | fixes landed at <sha>

## Tasks
| ID | Kind | Owns | Needs | Lines | Acceptance | Status |
|---|---|---|---|---|---|---|
| T-01 | contracts | src/a.py, tests/unit/test_a.py | — | 450 → 470 | a:AC-001 pass | merged |
| T-02 | build | src/b.py, src/old.py (delete), tests/unit/test_b.py | T-01 | 2600 | a:AC-002 not run, b:AC-001 manual | building |
| T-03 | build | src/c.py, tests/unit/test_c.py | T-01 | 2400 | b:AC-002 not run | building |
| T-04 | wiring | src/main.py | T-02, T-03 | 200 | - | waiting |

## Findings
| ID | Source | Where | Ending | Batch or note |
|---|---|---|---|---|
| F-01 | T-01 builder | src/a.py:40 | fixed | fix batch 1 |
| F-02 | T-02 builder | src/c.py:12 | open | — |

## Decisions
| ID | Decision | Why |
|---|---|---|
| D-01 | <a choice the lead made for the owner> | <the rule or evidence that settled it> |

## Log
- <time> <one line per stop and its fix>
```

- **Kind** is `contracts`, `build`, `wiring`, or `merge` (a main-sync
  conflict task, `references/main-sync.md`, which the check skips); what each may hold, need, and weigh is
  `.agents/rules/sizing-agent-work.md` §3, and the lead self-checks the cut
  against it before any builder starts. *Standalone degradation: upstream
  enforces this with `implement_run.py plan-check`; here the lead performs
  the check directly.*
- **Status** is one of `waiting` (a task it needs has not merged), `ready`,
  `building`, `merged`, or `blocked` (with its reason in the log).
- **Lines** is `forecast → actual`: the forecast changed lines at the cut
  (`.agents/rules/sizing-agent-work.md` §3.2, deleted lines included), then,
  once the task merges,
  the actual changed lines the merge landed (`git diff --shortstat
  ORIG_HEAD HEAD`). The pair is what re-measures the size floor when enough runs
  exist; a forecast written but never answered cannot be.
- **Specs** (the header line) maps each alias to its spec path. The task file's header holds the
  alias-to-path map and cells hold aliases only; each brief repeats the
  `alias=path` lines it needs, so path text appears nowhere else.
- **Acceptance** names each criterion the task delivers, qualified with its
  spec's alias (`a:AC-001`), with its result — `pass`, `fail`, `not run`, or
  `manual`; a contracts or wiring task with no criterion writes `-`. The lead
  runs a criterion's check when its task merges and again when landing. The
  check itself is the spec's `Check:` line, never copied here.
- **Write each fact once, where its one reader looks, and point to it
  everywhere else.** Nothing else is written for the run — no handoff file,
  no separate findings file, and no builder notes beyond a stuck builder's
  file of at most 20 lines: a run that stops leaves its state in these
  lines, and a resumed session reads only this file.
- **Every cell is written by the lead, in the same turn as the change that
  moves it** — a merged task's Lines, Acceptance, and Status cells, the
  `ready` marking of the tasks that waited on it, and each new Findings row
  with the next free ID and ending `open`. *Standalone degradation: upstream
  writes the merge's cells with `implement_run.py merge` and appends
  findings with `implement_run.py finding add`; here the lead makes both
  edits directly, never after the turn that produced them.*
- **Review** is rewritten when the one review round is dispatched and when
  its fixes land, so a resumed session never dispatches a second round.
- **Ending** is `open`, `fixed`, `refused`, or `carried`
  (`references/finding-admission.md`); a finding stays `open`, held, until
  the review's one fix wave gives it an ending. Nothing here is a finding's record
  of last resort: every finding still unfixed when the run ends gets its
  own ledger note.

## Worktree lifecycle

Worktrees are acquired and released only through
`.agents/scripts/worktree_acquire.py`, which enforces the per-run cap and
leases each worktree to exactly one run. Raw `git worktree add` and
`git worktree remove` are prohibited.

- **Bootstrap every newly acquired worktree before an agent works in it.**
  Bootstrap only the package kinds the project actually declares, with the
  tooling the project itself names — never an auto-detected package manager
  running against any manifest it finds. A stdlib-only Python project needs
  nothing here. A JavaScript/TypeScript package with a lockfile gets
  `npm ci` inside its directory — never `npm install`, which can mutate the
  lockfile. A lockfile-less subpackage whose tooling needs a real
  `node_modules` gets a link to the main checkout's installed tree
  (`ln -s <main-checkout>/<path>/node_modules <path>/node_modules`, run from
  the worktree); a `.gitignore` `node_modules` pattern without a trailing
  slash keeps the link out of every diff, and a task that changes that
  package's manifest first removes the link and runs `npm ci` there — an
  install through the link would write into the main checkout.
- **The integration worktree** is acquired at run start and released once
  the pull request is open. Only the lead writes it, and it rests on the
  run branch and clean between merges.
- **A task's worktree** is acquired when its builder is dispatched:
  `python3 .agents/scripts/worktree_acquire.py acquire --name <run-slug>-t<nn> --branch sdd/<run-slug>-t<nn> --run plan/<run-slug>`
  — a new branch starts at the run branch's tip. It is released after the
  task merges:
  `python3 .agents/scripts/worktree_acquire.py release --name <run-slug>-t<nn> --run plan/<run-slug>`,
  then `git branch -d sdd/<run-slug>-t<nn>`.
- **Release is always durability-gated:** a worktree is removed or re-synced
  only once its work is committed to its own branch or the tree is clean.
  Nothing is ever discarded to free a slot.
