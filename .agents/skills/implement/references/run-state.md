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
Verify-status SHA: <the commit closing verification (`[project].verify_cmd`) passed on, else empty>
Secret-scan-clean SHA: <the commit the secret scan passed on, else empty>
PR URL: <the pull request's URL, else empty>
Terminal outcome: <empty, or how the run ended>
```

The file-edit tools refuse to write it; only the record command does:

```bash
python3 .agents/scripts/plan_run_record.py create --branch plan/<run-slug> --worktree .agents.worktrees/<run-slug>
python3 .agents/scripts/plan_run_record.py set --branch plan/<run-slug> --verify-sha <sha>
python3 .agents/scripts/plan_run_record.py set --branch plan/<run-slug> --secret-scan-sha <sha>
python3 .agents/scripts/plan_run_record.py set --branch plan/<run-slug> --pr-url <url>
python3 .agents/scripts/plan_run_record.py set --branch plan/<run-slug> --status Finished
```

## The task file

`docs/runs/build-runs/<run-slug>/tasks.md` is the run's only memory: a
session that resumes reads it and reconciles its immutable evidence against
Git; the lead alone changes canonical workflow state through the shared
commands, and metadata edits retain one owner per assignment/file/AC. Its
shape:

````markdown
Specs: a=docs/specs/<spec-file>.md, b=docs/specs/<other-spec-file>.md
Base: <sha from run start>
Mode: allow-stop=no allow-ask=no allow-defer=no no-land=no
Profile: claude | flash
Phase: tasks | build | main-sync | review | landing | done
Review: none | dispatched | fixes landed at <sha>
Workflow: groups-v1

## Tasks
| ID | Kind | Owns | Consumes | Lines | Acceptance |
|---|---|---|---|---|---|
| T-01 | contracts | pkg/a.py, tests/unit/test_a.py | — | 450 → 470 | a:AC-001 |
| T-02 | build | pkg/b.py, pkg/old.py (delete), pkg/user.py (repair 20), tests/unit/test_b.py | pkg/a.py::Thing.run | 2600 | a:AC-002, b:AC-001 |
| T-03 | build | pkg/c.py, tests/unit/test_c.py | pkg/a.py::make_thing | 2400 | b:AC-002 |
| T-04 | wiring | pkg/main.py, tests/unit/test_main.py | — | 200 | a:AC-003 |

## Workflow state
```json
{
  "version": 1,
  "run": "example-run",
  "plan_revision": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "run_base": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
  "main_base": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
  "assignments": [],
  "groups": []
}
```

## Findings
| ID | Source | Where | Ending | Batch or note |
|---|---|---|---|---|
| F-01 | T-01 builder | pkg/a.py:40 | fixed | fix batch 1 |
| F-02 | T-02 builder | pkg/c.py:12 | open | — |

## Decisions
| ID | Decision | Why |
|---|---|---|
| D-01 | <a choice the lead made for the owner> | <the rule or evidence that settled it> |

## Log
- <time> <one line per stop and its fix, and one line for each of: the `lead:` line
  (`references/run-start.md`), a plan-check breakage report, a
  file a merge transferred to a task's `Owns`, a retry `continued` or
  `restarted`, a lens grant, and each usage-limit pause and resume
  (`references/usage-guard.md`)>
````

- **Kind** is `contracts`, `build`, `wiring`, or `merge` (a main-sync
  conflict task, `references/main-sync.md`, which the check skips); what each may hold, need, and weigh is
  `.agents/rules/sizing-agent-work.md` §3, checked by
  `python3 .agents/scripts/implement_run.py plan-check --run <run-slug>`.
- **Canonical state** is the sole owner of assignment group membership,
  typed prerequisites, exact starts/source pins, local outcomes/logs, refusal
  state and group candidate/intent/receipt facts; `Workflow: groups-v1` and
  exactly one `## Workflow state` fenced JSON section are required, with no
  legacy reader or duplicate writable Needs/Status/acceptance-result columns.
  The JSON above illustrates root fields only: instantiate the shared
  `WorkflowState` DTO with every table assignment, exactly one owning group
  per assignment, typed prerequisites and concrete group reasons before the
  plan check; never dispatch an empty or incomplete template.
- **Projected status** follows `SKILL.md`'s Lifecycle contract: waiting, ready,
  building, source-prepared and blocked grant no completion credit; merged and
  acceptance results derive only from the group's verified publication,
  including faithfully preserved verified legacy provenance after migration.
- **Lines** is `forecast → actual`: the forecast changed lines at the cut
  (`.agents/rules/sizing-agent-work.md` §3.2, deleted lines included), then,
  once the group publishes,
  the actual authored changed lines against the assignment's exact start,
  excluding inherited source ownership. The pair re-measures the size floor when enough runs
  exist; a forecast written but never answered cannot be. Under
  `Profile: flash` the cell also records the lead's builder dispatches for the
  task: `forecast → actual (attempts n)`.
- **Profile** (the header line) is `claude` or `flash`, written once by the
  lead at run start (`references/run-start.md`) and fixed for the run:
  plan-check, the review-fix partition, the packet command, and `wave-prep`
  read it here and nowhere else.
- **Owns** marks a deleted file `(delete)` and a file the task repairs
  because its change breaks that file's importer `path (repair N)`, with N the
  forecast changed lines of the repair (`references/build-loop.md`, "Cut the
  task list").
- **Consumes** is the one owner of the task's consumed symbols: comma-separated
  `<repo-relative path>::<dotted name>` entries, or `—` for none. The brief's
  `Consumes:` line is derived from it.
- **Specs** (the header line) maps each alias to its spec path, exactly as
  `implement_run.py admit` printed it. The task file's header holds the
  alias-to-path map and cells hold aliases only; each brief repeats the
  `alias=path` lines it needs, so path text appears nowhere else.
- **Acceptance** lists qualified criterion IDs (`a:AC-001`), never a mutable
  result suffix; a contracts task with no criterion writes `-`, and each AC
  and fail-first test has one owner. The spec owns each `Check:` command,
  which joins the complete candidate population and closing checks; the
  group publication owns its result, while manual checks remain distinct.
- **Write each fact once, where its one reader looks, and point to it
  everywhere else.** Nothing else is written for the run — no handoff file,
  no separate findings file, and no builder notes beyond a stuck builder's
  file of at most 20 lines: a run that stops leaves its state in these
  files and its durable Git/log evidence; evidence needed after parking stays
  outside disposable worktrees until publication/accounting and dependency
  reachability permit safe cleanup.
- **Lifecycle writes are command-owned.** `source-prepare`, `park`, `replan`,
  `publish` and `reconcile` bind exact source/start/base/check identity and
  derive readiness/progress; `merge --task` uses that same group engine.
  Never hand-write passing receipts, completion facts or closing evidence.
  `python3 .agents/scripts/implement_run.py finding add
  --run <run-slug> --source <who> --where <file:line> --note <text>`
  appends one Findings row with the next free ID and ending `open`, and
  prints that ID; the lead edits metadata, Decisions and Log directly.
- **Mode** records `no-land=yes` only for an explicit `--no-land`. The run record owns the published PR URL and verified SHA. Keep `Phase: landing` until the selected endpoint in `landing-and-pr.md` is confirmed.
- **Review** is rewritten when the one review round is dispatched and when
  its fixes land, so a resumed session never dispatches a second round.
- **Ending** is `open`, `fixed`, `refused`, or `carried`
  (`references/finding-admission.md`); a finding stays `open`, held, until
  the review's one fix wave gives it an ending. Nothing here is a finding's record
  of last resort: every finding still unfixed when the run ends gets its
  own ledger note.

## Worktree lifecycle

Worktrees are acquired and released only through
`.agents/scripts/worktree_acquire.py`, which enforces the per-run cap and leases
each worktree to exactly one run. Raw `git worktree add` and
`git worktree remove` are prohibited.

- **Bootstrap every newly acquired worktree before an agent works in it.**
  If the project uses per-worktree dependency environments (a virtualenv,
  `node_modules`, build cache, etc.), sync or install them inside the new
  worktree root before running checks. When a dependency manifest/lockfile
  changes inside a task, install locally inside the worktree rather than
  mutating the main checkout's shared dependency folder.
- **The integration worktree** is acquired at run start. Its release follows
  the selected endpoint in `landing-and-pr.md`. Only the lead writes it, and it rests on the
  run branch and clean between merges.
- **An assignment's worktree** is leased when its builder is dispatched, by
  `implement_run.py wave-prep` (`references/build-loop.md`, "Prepare a wave"),
  which calls `.agents/scripts/worktree_acquire.py acquire` after recording the actual
  start and materializing every exact prerequisite pin. Prepared members of a
  group larger than N may park through the existing durability gate while
  their refs/outcomes/logs remain reachable; reacquisition uses the exact pins.
  After verified publication/accounting and retained dependency safety:
  `python3 .agents/scripts/worktree_acquire.py release --name <run-slug>-t<nn> --run plan/<run-slug>`,
  then `git branch -d sdd/<run-slug>-t<nn>`.
- **Release is always durability-gated:** a worktree is removed or re-synced
  only once its work is committed to its own branch or the tree is clean.
  Nothing is ever discarded to free a slot.
