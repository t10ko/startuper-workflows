---
trigger: glob
globs: "**/.agents/skills/implement/**,**/.agents/skills/spec/**,**/.agents/skills/code-review-fix-loop/**,**/.claude/agents/**"
paths:
  - "**/.agents/skills/implement/**"
  - "**/.agents/skills/spec/**"
  - "**/.agents/skills/code-review-fix-loop/**"
  - "**/.claude/agents/**"
---

# Sizing Agent Work

A turn is billed the full depth of its context, so context depth — not
dispatch count — is what work costs.

## 1. Route by the dominant work kind, per item — not per run

**A run states no single tier; each item's brief states its own work kind.**
A brief states its own `Work kind:`; prompt or documentation text gets brief
reasoning, executable behavior earns deep reasoning.

## 2. A file move is a shell command, never a model rewriting text

Relocating text verbatim — splitting a file, moving a section, renaming across a
tree — is `sed`/`git mv` work. A model doing it must emit every token at output
prices and then re-read the growing result on every later turn.

Extract, delete, then prove nothing was lost by byte count:

```bash
sed -n '<start>,<end>p' "$F" > references/<topic>.md
sed -i '' '<start>,<end>d' "$F"
git show HEAD:"$F" | wc -c            # must equal the parts, plus only new pointers
```

A task whose work is relocation states the commands in the plan. A plan that asks
an implementer to "move text verbatim" without them is authoring a retyping job.

## 3. Cut few, big items along file ownership — a script checks the cut

The cut is checked by a script, not by reading this file:
`python3 .agents/scripts/implement_run.py plan-check --run <run-slug>` reads the
task table and fails a plan that breaks any rule below, and a builder's code
packet is written only for a plan that passes (`implement_run.py packet`). The
start-up cost and forecast slot use are advisory measurements in
`agentic_workflows/implement_run/plan_check.py`; the check's report prints them. The
slot count is N, owned by `.agents/config.toml`.

Two sizing profiles set the size numbers, named by the task file's `Profile:`
header (`claude` or `flash`; a missing or unknown value fails the command).
`agentic_workflows/sizing_profile.py` owns every profile-dependent number; the
check's report prints the ones in force, and this file restates none of them.

### 3.1 One file, one owning item

**When several requirements all need the same file changed, that file's change
is one item, and every other item consumes its result rather than editing it
too.** The check fails two items whose `Owns` overlap, and the merge refuses a
branch that changed a file another item owns. An existing entry file no item
owns is allowed: it already reaches the new behavior, and the citing item's
end-to-end test proves it.

Agree shared contract/rename/move interfaces before dispatch; each file has one
owner. Items bound editing, not green landing: each has one minimal group with
a concrete breaking-contract/consumer/check reason. Entry/via/deletion owners
may differ within that group; AC/test owners are unique. Dependencies consume
exact UNVERIFIED same-group sources or verified cross-group publications, not
a mandatory contracts topology; declare source needs only when useful work
requires them.

One dispatched implementer executes exactly one item and then returns. It
never carries a second. (Background file, 3.1.)

### 3.2 Every build item is big

A bigger item pays once for start-up, shared reading, lead overhead, and quota
burn (background file, 3.2).

The item kinds, and what the check holds each to:

- **`build`** — the work. Every one forecasts at least the profile's build
  floor, and under `flash` also at most its build ceiling. A whole spec
  forecast under the floor is one build item.
- **`contracts`** — at most one, at most the side-item ceiling; its true
  prerequisites are declared under the shared Lifecycle contract in
  `.agents/skills/implement/SKILL.md`, just like every other assignment.
- **`wiring`** — at most one: the small last step that only connects the
  build items' results, at most the side-item ceiling. It waits on at least one
  `build` item through a declared prerequisite, cites at least one AC, owns only the entry files,
  `via` files, Appendix Part H reader files, and fail-first test files of the
  ACs it cites plus `(repair N)` seam files, and deletes nothing. Each AC is
  cited by exactly one task, and that task makes its connection, the wiring
  task included.
- **`merge`** — a main-sync conflict item, cut after the build; unchecked.

How to reach the floor:

- **Join by shared reading first** — an item joins the one whose files it
  reads (the longest shared folder path), so the reading is paid once.
- **Then join already required independent leaf work** when a bounded shared
  assignment meets its profile; never add unrelated scope or pad forecasts to
  reach a floor or fill slots.
- **Group 1–3 specs into one cut** only after the implement skill's "Grouping checks" pass.
- **Deleted lines count under `claude`.** `Owns` marks a removed file
  `(delete)`; the check counts its lines from disk and fails a forecast below
  them (background file, 3.2). Under `flash` a deleted file's lines count in no figure (floor,
  ceiling, recorded actual) and the deletion check does not apply, but the
  file itself counts in the file measurement.
- **File count under `flash`.** The report prints each build item's owned
  files (folders as their tracked files, created and deleted files included)
  against the profile's file target; an item above the target is marked over
  target, never failed.
- **Forecast from counts.** The check's report prints how many lines each
  item's owned files hold today; forecast from that, `wc -l`, and `rg -c`,
  never by reading whole files. Under `claude` file count decides nothing.
  Under `flash` it is a reported target and a fix-batch ceiling (3.5).
- **The forecast counts breakage.** An importer of an owned file that no item
  owns and the change will break is assigned to that item as `path (repair N)`,
  and the item's forecast is at least its repair sum.
- **A failing test and the changes that turn it green share one verification
  group**, with one owner for the test and every edited file.
- One edit repeated across many files is one item, its lines counted once.

When enough runs exist, re-measure the floor from the `Lines` column's
forecast → actual pairs rather than argue it.

### 3.3 Fill slots from actual readiness

Preserve assignment profiles/counting/N: no group-size exception or forecast
minimum workers. Fill slots only with source/publication-ready work and name
all unmet needs limiting parallelism. Balance/startup forecasts are advisory
after readiness/capacity; never add unrelated scope, pad forecasts, merge
distinct owners or infer serialization from imports. Groups may exceed N via
durable branch-held source, manager parking and exact-pin reacquisition,
without completion credit, extra capacity or discarding another run's work.

### 3.5 Review fix batches follow the sizing profile

The review loop's fix batches are not build items. `partition_findings`
(`agentic_workflows/review_fix_partition.py`) takes the run's profile from
`agentic_workflows/sizing_profile.py`. Under `claude` it keeps the classic line
band: a batch holds the profile's fix-line band, and a batch under the band's
floor joins its nearest folder neighbour. Under `flash` a batch also holds at
most the profile's fix-file ceiling; the file ceiling wins over the line floor,
a finding is never split, and a single finding above either ceiling is its own
batch, marked over target.
The measured evidence for the `claude` band, and the 3.1 and 3.2 cases cited
above as "background file":
`.agents/references/rule-background/sizing-agent-work.md`.

### 3.4 Each item states how it is finished

An item is dispatchable only when it carries its own bounded editing finish
line, in one of
exactly two shapes: **a runnable check** written out as a command, failing now
and passing when the work is done; or **a closed list** drawn from the spec
that cannot grow once dispatched. Work that is neither is an investigation —
it reports findings and changes nothing; PREPARED satisfies an editing finish
line with immutable owned source and exact local outcomes, while only complete
group publication satisfies its assigned acceptance checks.

This is a validity test on the cut 3.1 and 3.2 produce, not a second way to
make it.

## 4. A dispatch round trip is capped

- **A brief goes out by path.** Write it to the item's brief file and send the path.
- **A report comes back as the six-line card and nothing else.** Detail goes to
  the notes file on disk.
- **Neither cap ever shrinks the reading.** They bound what re-enters the
  coordinator, never what the subagent inspects.
