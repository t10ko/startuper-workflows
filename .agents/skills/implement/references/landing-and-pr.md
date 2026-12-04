Landing reference for the `/implement` skill: the run's one review, its one
closing verification, publication, landing and the final report. Lean builds also use **Finish the implementation PR** after their own publication steps.

## The review

Building ends only after every verification group has a verified publication
under the Lifecycle contract in `.agents/skills/implement/SKILL.md`; reconcile
any durable intent against the actual run reference before entering review.

Invoke the `code-review-fix-loop` skill once, from the integration worktree,
with:

- **BASE** — the main commit `references/main-sync.md` noted, so its diff is
  exactly this run's own change;
- **`--run plan/<run-slug>`** for every worktree its fixers lease, so they
  share this run's slots; with it the loop skips full verification, because
  the closing verification below runs on the same tree right after it;
- **`--profile <the task file's Profile: line>`**, so the fix batches are
  sized by the run's profile;
- **`--spec <spec path>`, repeated once per spec** — every spec path on the
  task file's `Specs:` line, so `pr-test-analyzer` audits each spec's planned
  scenarios and cites each untested one by spec path and id; without it that
  check does not run. `code-reviewer` takes no spec;
- **the held findings** — every `open` row of the task file's Findings
  table, each with its `file:line` and source, and the id of any
  picked-up carried note it stands for.

It runs one review round, never a second, and the round closes only when every
dispatched lens has reported: a lens lost to a provider usage limit is
re-dispatched into the same round through the grant command
(`.agents/skills/code-review-fix-loop/SKILL.md`), which the lead logs as
`review grant <lens>`. A lens that has spent 2 grants ends the round
`review incomplete`, naming the lens: landing then waits for the owner, who
either lands with the gap named in the pull request or does not land. The
round dedupes the held findings with its reviewers', judges them all by `references/finding-admission.md`
sections 1 and 2, and fixes the admitted ones in one wave of a few grouped,
file-disjoint batches; nothing found during that wave is fixed in this run. At its
end it writes a ledger note for every real finding left unfixed and
deletes every picked-up note it refused as already resolved, in the integration worktree:

```bash
python3 .agents/scripts/carried_findings.py --root <integration-worktree> add --id <run-slug>--<finding-id> --kind <defect|decision> --files <files> --where <file:line> --found-by "<run-slug> <finding-id>" --title <title> --what <what is wrong> --severity <what breaks, and when> --why-not-fixed <reason>
python3 .agents/scripts/carried_findings.py --root <integration-worktree> remove --id <note-id>
```

The lead copies every ending into the task file's Findings table. Closing
verification runs the project's verify command (`[project].verify_cmd` in
`.agents/config.toml` / `.agents.local.toml`), with output redirected to a
file under `logs/`; read every failure summary and bounded relevant
tracebacks, since a tail can omit earlier failures.
A red check blocks the pull request: diagnose it, choose direct lead repair
or a delegated fixer under `AGENTS.md`'s Agent Orchestration section and the
loop's Step 4, run the affected checks, then repeat closing verification.
Routine verification reruns are already authorized: never request permission
or stop merely because a fixed retry count was reached. Each rerun follows a
concrete repair or changed input; preserve attempt logs and never repeat an
unchanged failure without progress. Continue fixable work; ask only for a
genuinely missing owner decision or external permission, and never publish an
unverified commit.

## Closing evidence contract

Never infer closing approval from the existence of durable source or a
published group; the final-stage owners below remain unchanged.

| Gate | Required operation | Bound population |
|---|---|---|
| review | one code-review-fix-loop round | whole run diff |
| verification | `[project].verify_cmd` | exact final commit |
| secret scan | `agentic_workflows.secret_scan` | exact outgoing commit |
| push | existing push authorization | same verified and secret-scan-clean commit |

Source and group receipts cannot set or replace closing
verification, secret-scan evidence or push authorization.

## One slow-test attempt

Once the closing verification passes, the run makes exactly one attempt to
speed up one slow test, so the suite gets a little faster with every run
without the run spending open-ended time on it.
`.agents/rules/test-speed-and-warnings.md` states the speed obligation; this
section is how a run carries it out.

1. **Pick the test.** Inspect the slow-test timings in the passing verify log
   for the slowest test whose file appears in `git diff --name-only <run base>..HEAD`.
   No candidate matches: skip the rest of this section; nothing runs.
2. **One attempt.** Note the integration worktree's HEAD sha and choose
   ownership under `AGENTS.md`'s Agent Orchestration section: the lead handles
   a bounded attempt directly; substantial independent work uses one fresh
   fixer under the loop's Step 4, working and committing in the integration
   worktree. The attempt names the test and its measured duration and makes it
   faster without weakening its proof — the same behavior, the same assertions,
   no deleted cases — using `.agents/rules/test-speed-and-warnings.md`'s means
   (a fake clock, a smaller proving input); if it sees no such change, it
   commits nothing and says why.
3. **Keep or drop.** The attempt committed nothing: stop here. Otherwise run
   closing verification once more. Keep the commit only when verification
   passes and the test's new measured duration is lower than before. Otherwise
   drop it with `git reset --hard <noted sha>` in the integration worktree; the
   tree is then the one that already passed, so nothing re-runs. There is never
   a second attempt, and a dropped attempt is not a finding.
4. **Report it.** The final report's Decisions Table names the test, its
   duration before and after, and whether the change was kept or dropped and
   why — or that no candidate matched.

## Final check (`Profile: flash` only)

Under `Profile: claude` this step does not exist; skip to the next section.
Under `Profile: flash`, once the closing verification passes and before
anything is recorded, pushed, or opened, dispatch exactly one `final-check`
agent (`.agents/specialists/final-check.md`, assigned by
`.agents/rules/model-assignment.md` rules 7 and 10; on Antigravity, dispatch it
via `swarm`, falling back to running `.agents/specialists/final-check.md`'s
check in the lead inside the integration worktree only when `swarm` is
unavailable). It reads every spec of the run and the
whole run diff (`git diff <run base>..HEAD`), checks that every requirement
and scenario is implemented and tested, and fixes every gap it finds in the
integration worktree, committing its fixes there.

- **It runs once and is never re-reviewed:** the run keeps the fixes it
  committed.
- **It changed no file and left no gap:** continue to the next section; no
  second verification runs.
- **It committed fixes:** run closing verification again, once, then
  continue; a red follows the failure handling above.
- **A gap it could not fix:** the pull request description names it, and the
  lead writes a carried finding for it (`references/finding-admission.md`).
  That note is a committed ledger file written after the closing
  verification, so it is covered the same way as a fix: commit it, then run
  closing verification again, once, so `--verify-sha` records the commit
  that contains the note.

## Mark specs and realized notes built

Once the closing verification passes and before recording the verified
commit, mark the run's landed specs `Built` and update every decision note
their `**Realizes:**` headers name, in one commit on the run branch:

```bash
python3 .agents/scripts/implement_run.py mark-built --run <run-slug>
```

If a carried finding leaves a requirement of a spec partly unbuilt, pass
`--unbuilt-spec <spec-path>` for that spec (`python3 .agents/scripts/implement_run.py mark-built --run <run-slug> --unbuilt-spec <spec-path>`):
it stays `Approved` with none of its realized decision ids written, and the
pull request body states why. `mark-built` re-validates every `**Realizes:**`
target before writing a single file (failing fast and writing nothing at all
on a missing note, unknown decision id, or invalid note status), rewrites
each landed spec's `**Status:**` to `Built (run <run-slug>); was: <old text>`
without touching `**Updated:**`, unions realized decision ids per note across
the run's specs, and sets each realized note's `status` to `built` (when all
of its decision ids are in `built_decisions` or `not_planned`) or `partly built`.
Re-running `mark-built` is a no-op. A pull request closed unmerged leaves
`main`'s status unchanged; when a merged pull request makes another open one
conflict on a note's status lines, resolve the conflict by the union of ids
and the status that union gives.

## Record the verified commit

From the integration worktree's root, confirm it rests on the run branch and
is clean — `git symbolic-ref -q HEAD` prints `refs/heads/plan/<run-slug>`, and
`git status --porcelain` prints nothing. If `mark-built` or another final edit changed HEAD since closing verification passed, run closing verification on that commit. Then re-run every acceptance check
once and retain exact final-check outcomes/logs without rewriting historical
group publication evidence; record the final verified commit:

```bash
python3 .agents/scripts/plan_run_record.py set --branch plan/<run-slug> --verify-sha <HEAD sha>
```

## Secret scan

Before pushing anything, scan two things with `agentic_workflows.secret_scan`:
`scan_diff_for_secrets` over `git diff <run base>..HEAD` in the integration
worktree, and `scan_text_for_secrets` over the drafted pull-request body. On
any match, stop and name the file and line to the owner — never the
matched value. On a clean pass:

```bash
python3 .agents/scripts/plan_run_record.py set --branch plan/<run-slug> --secret-scan-sha <HEAD sha>
```

## Push and open the pull request

Set `Phase: landing` in the task file. Push with exactly this form — the push guard allows no other:

```bash
git push -u origin HEAD:plan/<run-slug>
```

When the review ended `review incomplete`, push only after the owner has chosen to
land, and the body names the lens that did not report.

Open or update the pull request following `.agents/rules/github-pr-cli.md`.
On the first push, open it against `main` and record its URL
(`plan_run_record.py set --pr-url`). On a later push, the existing pull
request's state must be exactly `OPEN`; anything else stops the push.

The body opens with the run's specs — every spec's path and alias, from the
task file's `Specs:` line (noting any spec kept `Approved` via `--unbuilt-spec`
and why). It then carries three tables from the task file:
**Tasks** (every task with each criterion's latest result), **Findings**
(every finding and its ending — fixed with its task, refused with its reason,
carried with its note), and **Decisions** (every choice the lead made for the
owner). Under the Findings table comes the carried-notes count line
`references/finding-admission.md` §6 defines. Write the specs list into a body
file under `logs/`, append the three sections from the task file with
`sed -n`, and pass it with `--body-file`; never retype the tables.

## Finish the implementation PR

Confirm the implementation PR's repository, base `main`, branch and head match the outgoing verified, secret-scanned commit. Save the PR URL (including its number), full verified HEAD and report evidence outside the implementation checkout before release or landing. Recorded runs use the run record's `PR URL`, `Verify-status SHA` and `Secret-scan-clean SHA`, with the Decisions and Findings tables in the main checkout's task file. Lean runs use their checkpoint. Keep work-specific stash IDs and any needed evidence from checkout-local logs with that handoff. A mismatched head needs fresh verification, scanning and authorization for the replacement before it can land.

From actual main, follow the saved choice:

- **Default.** Invoke the full `.agents/skills/land-pr/SKILL.md` (`/land-pr`) for this publication, passing `--pr <implementation-pr> --expected-head <verified-head>` to its landing command. The build invocation authorizes this handoff. Let the landing workflow own checkout and branch cleanup and all post-merge steps, including any required migration consent. Keep its merge, main-sync, remote cleanup, migration, stash and record outcomes for the final report.
- **`--no-land`.** Confirm the verified PR is open. If this run still holds its managed implementation checkout, release it through `python3 .agents/scripts/worktree_acquire.py release --name <slug> --run <branch>`. Report the open PR URL and full verified SHA. A queued child also reports the handoff evidence path in actual main and its work-specific stash commit IDs (or `none`). For lean, keep those IDs and the evidence in `logs/lean-<slug>.md`. For a recorded run, put them in the Log of `docs/runs/build-runs/<run-slug>/tasks.md` and include that path alongside `docs/runs/plan-runs/plan-<run-slug>.md`, which holds the PR and verification record. The parent owns the queue's landing decision.

On interruption, reconcile the saved PR number and expected head before retrying. If merge is pending, report the open PR and outstanding condition. If it merged and main sync or closeout is incomplete, report the confirmed merge and the specific remaining step. Preserve evidence and continue the same `/land-pr` closeout as soon as its condition allows. A terminal remote cleanup disposition (such as a protected branch retained with its reason) is reported as returned by `/land-pr`.

Only after the selected endpoint is confirmed, set `Phase: done` for a recorded run and run `python3 .agents/scripts/plan_run_record.py set --branch plan/<run-slug> --status Finished --outcome "<observed outcome>"` from actual main. Name the landed PR and completed closeout, or the verified PR left open under `--no-land`. Reconcile both records on resume if interrupted between writes.

## Consent

Consent gates (`.agents/rules/memory-consent.md`) are never overridden. The
stated exception: the `/implement` invocation authorizes its own ledger writes
(`docs/decision-notes/carried/*.md` — one note per finding the run or its
review loop carries, and the deletion of every picked-up note it fixed or
refused, per `.agents/rules/findings-go-in-decision-notes.md`) and `mark-built`
status updates (`status` and `built_decisions`) on realized decision notes.

## The final report

The skill's last turn renders two tables for the owner: the **Decisions
Table** — every choice the lead made, in plain language — and the
**Findings Table** — every finding with its ending. A refusal or a carried
finding that reaches nobody is indistinguishable from one nobody made.
