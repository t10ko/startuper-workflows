# Finding Admission

Every finding a `/implement` run records ends exactly one way: **fixed**,
**refused**, or **carried**. This file alone decides which, for every
finding alike — a builder's, a merge's, the full check's, a reviewer's, or a
carried note the run picked up. The lead records every ending in the run's
task file (`references/run-state.md`). Endings are given once, at the end:
the build holds every finding for the review's one fix wave, which applies
this file to all of them together (`references/build-loop.md`, "Findings
wait for the end").

## 1. Is it a real defect today?

**Name the trigger first.** Every finding names the concrete event that
makes it go wrong; one that cannot name it is refused as a suggestion. Then
one question sorts the trigger: **could it happen tomorrow with nobody
changing the code, the settings, or the plan?**

| The trigger is | For example | Ending |
|---|---|---|
| **Waiting to happen** — something the product already does or meets in normal use, however rarely | any input its stated scope accepts (any valid payload, locale, or size); any state its code can reach (data an older run saved, an interrupted job, an empty list a caller can pass); any failure of what it calls (a provider error or odd reply, a timeout, a full disk); any overlap it allows (two jobs at once, a retry); anything time brings (a resumed run, a growing log) | admitted |
| **Not known to ever come** — it needs a decision nobody has made | a feature not yet asked for; a caller that does not exist; a setting value nothing sets and no doc offers; a provider or library changing its documented contract; someone first editing the code | refused as a suggestion |
| **No trigger** — a preference | a nicer shape, a rename, a refactor idea | refused as a suggestion |

- **Rare is not never.** How often the trigger comes sets the finding's
  severity, never whether it is admitted; that it has not happened yet is
  never a reason to refuse it.
- **A setting splits by who offers it.** A value the project's own
  settings, docs, or interface offer is waiting to happen; a value nothing
  offers is not.
- **A standing rule is its own trigger.** Anything that already breaks a
  project rule (`AGENTS.md`, `.agents/rules/`) is admitted whether or not it
  has misbehaved yet.

**The finder brings the proof; the fixer confirms it.** A finding is one
line: `file:line`, what is wrong, and its proof — an existing test or a
command that shows it, the quoted lines that show it, or for prose, a quote
beside the fact it contradicts. A finding with no proof is refused as **not
reproduced: no proof given**. A fix starts by re-running or re-reading that
proof. A new test is written only when the finding is a planned scenario
with no test, or no cheaper proof can show the defect
(`.agents/references/test-admission-gate.md`). A proof that does not
reproduce is refused as **not reproduced**, naming what was tried.

## 2. Does it belong to this run?

Fixed in this run:

- **In a file the run changed** — any defect in a file the run's own diff
  touches.
- **What the run broke** — a caller, test, comment, doc, or saved project
  data elsewhere that the run's change left stale or broken.
- **A serious problem anywhere** — a security hole, a safety check that can
  be bypassed, data loss, or wasted paid-provider spend.
- **A carried note this run picked up** that is still real (§5).

Every other real finding is **carried** — it lies outside this run's files,
so fixing it here would grow the run past its specs. The one exception is
§6's floor, which pulls carried notes from outside the run's folders into
the fix wave when the run would otherwise leave the pool bigger. With
`--allow-defer` only what the run broke and serious problems are fixed; the
run's own files' older defects and picked-up notes are carried too, and §6's
floor does not apply.

A fix needing a behavior choice nobody has made — a new behavior, a UX
choice, an asset, an architecture direction — is never guessed silently.
When a run spec's scope owns it, or it is a carried decision note this run
picked up (§5) and `--allow-defer` is off, the lead answers it under the
run's mode — by its own judgment, recorded in the Decisions table, or by
asking the owner under `--allow-ask`. Any other is carried as a
**decision**.

A fix that needs work not yet on main — the unbuilt part of a spec outside the run — is
never improvised here: it is carried, its `--why` naming what it waits for,
whatever `--allow-defer` says.

## 3. How each ending is recorded

Each ending is a row in the task file's Findings table:

| Ending | When | What the lead writes |
|---|---|---|
| Fixed | §1 admits it and §2 keeps it in this run | the fix-wave batch that closes it (`code-review-fix-loop` Step 4); the batch's merge marks it `fixed` |
| Fixed | a change already merged fixed it | `fixed`, naming that task or batch |
| Refused | §1 or §4 rejects it | `refused`, with `suggestion: <why>`, `not reproduced: <what was tried>`, `own spec or plan`, or `already resolved: <the tree fact>` |
| Carried | §2 leaves it, its fix batch never landed (a third BLOCKED ended it), or the fix wave itself turned it up | `carried`, with the note id its ledger note gets (`code-review-fix-loop` Step 7) |

A finding about the run itself rather than any file — a broken tool, a host
failure — is the lead's to resolve; under `--allow-stop` it stops the run.

A provider usage-limit error is never a finding: it pauses and resumes the run
(`references/usage-guard.md`). A review lens it cost is re-dispatched into the same
round, and only a lens that spent its 2 grants ends the round `review incomplete`,
which the owner decides at landing (`references/landing-and-pr.md`).

## 4. Duplicates and follow-ups

- **Duplicates are one problem.** One fix batch names every copy; a refusal
  or a carry is recorded on each copy.
- **Nothing found during the fix wave is fixed in this run.** A problem a
  fixer notices outside its batch is carried, never queued, so the wave
  always ends; only a red check its own fix caused goes back to that batch.
- **What the review loop's one round leaves open is carried**, and the pull
  request's Findings table shows it.
- **A finding about any of the run's own specs or its plan is refused** as
  `own spec or plan` — those documents described work the run has now delivered, and the
  code and its tests are what ships.

## 5. Carried notes

The shared pool of deferred findings is the folder
`docs/decision-notes/carried/`: one small file per finding, so the pool
never becomes one ever-growing file, and a note leaves the pool the moment
a run fixes or resolves it. A carried finding becomes one note there,
written by the review loop before the run's full verification
(`code-review-fix-loop` Step 7,
`.agents/rules/findings-go-in-decision-notes.md`). **One defect, one
note:** before `add`, the writer runs `carried_findings.py near` over the
finding's files, and when a note for the same problem already exists it
records the finding `carried` against that note's id and adds nothing —
never a second note for a defect an earlier run already carried. Every
ledger read and write goes through one command — `.agents/scripts/carried_findings.py`,
with its `near`, `closest`, `add`, and `remove` subcommands.

**Pickup is automatic, in `/implement` and in `/spec` alike.** At run start
the lead lists every note whose related files share a folder with a file
the task list owns (`carried_findings.py near`, `references/run-start.md`)
and records each as this run's own finding, held like any other for the fix
wave, which gives it an ending under §1 and §2:

- **already resolved** — fixed directly by an earlier change, or made moot
  by a change that removed or reshaped its code, or no longer reproducing:
  refused as `already resolved: <the tree fact>`, and the review loop
  deletes the note (`carried_findings.py remove --id <note-id>`); the
  Findings row carries the tree fact into the pull request, so a reviewer
  can check the removal;
- **still there and kept** — fixed by the fix-wave batch that owns its
  files, whose fixer deletes the note in the same commit;
- **still there and not kept** — carried on; the note stays as it is.

A **decision** note goes as §2 says; once its question is answered, it is
fixed like a defect. `/spec` picks up notes near the files its spec will
change and gives each one ending (`.agents/skills/spec/SKILL.md` §3): taken
on — the note stays until the build that delivers it deletes it — removed
as already resolved or not real, with the tree fact named in its completion
report, or left for a later run.

## 6. The floor: a run never leaves the pool bigger

A run closes at least as many carried notes as it opens. **Opened** is every
note the run's review loop adds; a finding recorded against an existing note
opens nothing. **Closed** is every note the run deletes: fixed in the fix
wave, or refused as already resolved or not reproduced with the tree fact
named. The floor is a lower bound, never a quota: §2 already fixes every
defect in the run's own files and every note it picked up, and the floor
adds notes only when that still leaves the pool bigger.

The lead applies it once, during the review loop's judgment
(`code-review-fix-loop` Step 3), after every finding has its place and
before the fix batches are cut:

1. Count the notes the round will open — the findings §2 carries that match
   no existing note — and the picked-up notes it will close.
2. When it opens more than it closes, the difference is the deficit. List
   that many notes:
   `python3 .agents/scripts/carried_findings.py --root <integration-worktree> closest --files <changed-file>... --count <deficit>`,
   with every file the run's diff changes as `<changed-file>`.
   `closest` lists defect notes whose related files lie outside the folders
   of the files it is given, nearest first: the note sharing the longest
   folder path with one of those files comes first, the older note on a tie.
   Decision notes wait for the owner and are never listed.
3. Add each listed note to the fix wave as a picked-up note, ended under §1,
   §2 and §5 like any other. A listed note whose fix needs a behavior choice
   nobody has made, or work not yet on main, stays as it is; rerun `closest`
   with a count one higher and take the first note not yet judged, until
   the deficit is covered or the list runs out.

Findings the fix wave itself adds — a batch a third BLOCKED ends, a problem
a fixer's notes record — are carried without a second wave. The pull request
states the result as `Carried notes: opened <n>, closed <m>`, followed by
the reason whenever `<n>` is larger than `<m>`.
