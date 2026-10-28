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

Recorded 2026-09-11 at the user's direction, after measuring 53,622 real turns:
98.29% of every token billed was re-reading context the agent had already seen,
and the read-to-write ratio was 415:1. A turn is billed the full depth of its
context, so context depth — not dispatch count — is what work costs.

## 1. Route by the dominant work kind, per task — not per run

A profile check used to route an entire plan's thinking tier all-or-nothing:
any production `.py` file disqualified the light-weight route. That check
mis-routed a change that was 71% prompt and workflow text into the heaviest
tier, on the strength of two source files totalling 10,571 bytes.

**A run states no single tier; each task's brief states its own work kind.**
A brief whose `Files` are prompt, workflow, agent-definition, or
documentation text tells its builder to skip `ultrathink`. Only a brief for
executable-behavior work asks for it.

## 2. A file move is a shell command, never a model rewriting text

Relocating text verbatim — splitting a file, moving a section, renaming across a
tree — is `sed`/`git mv` work. A model doing it must emit every token at output
prices and then re-read the growing result on every later turn; one measured case
put 125,625 bytes (~31,400 tokens) of pure retyping into a plan.

Extract, delete, then prove nothing was lost by byte count:

```bash
sed -n '<start>,<end>p' "$F" > references/<topic>.md
sed -i '' '<start>,<end>d' "$F"
git show HEAD:"$F" | wc -c            # must equal the parts, plus only new pointers
```

A task whose work is relocation states the commands in the plan. A plan that asks
an implementer to "move text verbatim" without them is authoring a retyping job.

## 3. Cut few, big tasks along file ownership — a script checks the cut

Revised 2026-10-14 at the user's direction ("we need to make sure the tasks
are big"), replacing the 800–1,200-line band of 2026-10-08. That band priced
only a builder's start-up; a bigger task also pays once for everything every
task otherwise pays again (3.2). The band also failed as prose: runs were cut
into 9–15 tasks, most of them small.

So the cut is checked by a script, not by reading this file:
`implement_run.py plan-check` reads the
task table and fails a plan that breaks any rule below, and a builder's code
packet is written only for a plan that passes (`implement_run.py packet`). The
size floor, the side-task ceiling, the start-up cost, and the slot-use
threshold are constants in upstream's `src/utils/implement_run/plan_check.py`;
the check's report prints them, and this file restates none of them. The slot
count is N, owned by `.agents/config.toml`.
*Standalone degradation: upstream enforces this with `implement_run.py`
(`plan-check`, `packet`); this repo has no such script yet, so the run lead
performs the check directly against the rules below, and sizes from the
measured table in 3.2 until the repo's own runs re-measure it.*

### 3.1 One file, one owning task

**When several requirements all need the same file changed, that file's change
is one task, and every other task consumes its result rather than editing it
too.** The check fails two tasks whose `Owns` overlap.

A file many tasks would change — a shared contract, a renamed symbol, a moved
file — goes into the run's one `contracts` task: small, first, and depending on
nothing, so every build task can wait on it alone. Work that needs another
build task's result is not a second task: it joins that task. Waiting chains
between build tasks are what left 43% of the visual-repair run's slot time
idle with no task ready.

One dispatched implementer executes exactly one task and then returns. It
never carries a second. Restated here because the rule was already lost once
— silently dropped when its former home was rebuilt into reference modules
without carrying it forward, and the worst single implementer's turns
doubled, 545 to 1,077, before anything caught it.

### 3.2 Every build task is big

What a bigger task pays once, measured 2026-10-14 over the October runs:

| Paid once per task | Measured |
|---|---|
| Start-up before the first edit | $1.55 per builder, 23% of a builder's cost |
| Shared reading | 33–39% of builders' first-time reading was a file another builder of the same run had read; one file was read by 11 builders |
| Lead overhead | 14 briefs came to 160K characters of lead-written text in one run |
| Quota burn | runs of 42–54 builders peaked at $251–545 per usage window, runs of 12–24 at $90–136 (older model and larger window as well) |

The task kinds, and what the check holds each to:

- **`build`** — the work. Every one forecasts at least the size floor; a
  whole spec forecast under the floor is one build task.
- **`contracts`** — at most one: depends on nothing, at most the side-task
  ceiling. Build tasks may wait on it and on nothing else.
- **`wiring`** — at most one: the small last step that connects the build
  tasks' results, at most the side-task ceiling.
- **`merge`** — a main-sync conflict task, cut after the build; unchecked.

How to reach the floor:

- **Join by shared reading first** — a task joins the one whose files it
  reads (the longest shared folder path), so the reading is paid once.
- **Then join unrelated leaf work** — two small tasks with nothing in common
  still cost less together than apart: one start-up, one brief, one merge.
- **Group 1–3 specs into one cut** only after the implement skill's "Grouping checks" pass.
- **Deleted lines count.** `Owns` marks a removed file `(delete)`; the check
  counts its lines from disk and fails a forecast below them. Visual-repair's
  last two tasks were forecast at 1,700 and 1,000 lines, landed 7,584 and
  9,146, mostly deletions, and ran alone for 245 minutes.
- **Forecast from counts.** The check's report prints how many lines each
  task's owned files hold today; forecast from that, `wc -l`, and `rg -c`,
  never by reading whole files. File count still decides nothing: rank
  correlation with cost is 0.72 for forecast lines against 0.54 for file
  count.
- **A failing test and the change that turns it green are one task.**
- One edit repeated across many files is one task, its lines counted once.

When enough runs exist, re-measure the floor from the `Lines` column's
forecast → actual pairs rather than argue it.

### 3.3 Fill every slot with build tasks of even size

- **Enough tasks:** a plan has at least as many build tasks as the smaller of
  N and its total build forecast divided by the floor, so a run big enough to
  fill every slot does.
- **Even tasks:** the check simulates the build phase — each task's forecast
  plus the start-up cost, longest first onto the emptiest slot — and fails a
  plan whose slots would sit idle beyond the threshold, such as one long task
  beside two short ones.
- **Split the tail by file:** when the simulation fails, move whole files from
  the longest task to the shortest until it passes; when it cannot, cut fewer
  tasks.
- **The order follows:** `contracts` merges first, then every build task
  starts at once, then `wiring`. More build tasks than N are fine only when
  the simulation passes — even waves, never a short tail.

### 3.5 Review fix batches keep the 800–1,200 band

The review loop's fix batches are not build tasks and keep the band of
2026-10-08 until the review loop is revisited: `partition_findings`
(`agentic_workflows/review_fix_partition.py`) groups the findings into
file-disjoint batches, and upstream sizes each batch into the band by calling
it with `min_lines=800` and `max_lines=1200`; a batch under 800 joins its
nearest folder neighbour.
*Standalone degradation: this repo's `partition_findings` takes no line-band
arguments yet, so the lead applies the band when sequencing the fix batches.*
The band came from 300 builders measured against the lines their own commits
changed — a fixed start-up of about 1.6 units plus about 6 units per 1,000
changed lines, so the start-up alone equals about 265 lines of work:

| Changed lines | Builders | Cost per 100 lines |
|---|---|---|
| up to 150 | 148 | 2.0 – 6.1 |
| 151–500 | 100 | 0.95 – 1.43 |
| 501–800 | 20 | 0.83 |
| 801–1,200 | 14 | 0.68 |
| 1,201–2,000 | 11 | 0.89, the worst quarter twice the median |

### 3.4 Each task states how it is finished

A task is dispatchable only when it carries its own finish line, in one of
exactly two shapes: **a runnable check** written out as a command, failing now
and passing when the work is done; or **a closed list** drawn from the spec
that cannot grow once dispatched. Work that is neither is an investigation —
it reports findings and changes nothing.

This is a validity test on the cut 3.1 and 3.2 produce, not a second way to
make it. It exists because the three most expensive agents ever measured here —
1,893, 1,757 and 1,002 turns — were each handed work with no condition that
could tell them they were done, and two of them were handed lists that grew
while they worked.

## 4. A dispatch round trip is capped

Measured: each agent dispatch left 4,140 tokens permanently in the coordinator's
context — the brief sent out plus the report coming back — against Anthropic's
published guidance of 1,000–2,000 tokens for a returned summary, and against this
repo's own six-line card. Together those round trips were 31.5% of everything
filling a long session.

- **A brief goes out by path.** Write it to the task's brief file and send the path.
- **A report comes back as the six-line card and nothing else.** Detail goes to
  the notes file on disk.
- **Neither cap ever shrinks the reading.** They bound what re-enters the
  coordinator, never what the subagent inspects.
