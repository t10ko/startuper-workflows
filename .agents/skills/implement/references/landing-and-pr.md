Landing reference for the `/implement` skill: the run's one review, its one
full verification, the push, the pull request, and the final report.

## The review

Invoke the `code-review-fix-loop` skill once, from the integration worktree,
with:

- **BASE** — the main commit `references/main-sync.md` noted, so its diff is
  exactly this run's own change;
- **`--run plan/<run-slug>`** for every worktree its fixers lease, so they
  share this run's slots;
- **`--spec <spec path>`, repeated once per spec** — every spec path on the
  task file's `Specs:` line, so `pr-test-analyzer` audits each spec's planned
  scenarios and cites each untested one by spec path and id; without it that
  check does not run. `code-reviewer` takes no spec;
- **the held findings** — every `open` row of the task file's Findings
  table, each with its `file:line` and source, and the id of any
  picked-up carried note it stands for.

It runs one review round — never a second — dedupes the held findings with
its reviewers', judges them all by `references/finding-admission.md`
sections 1 and 2, and fixes the admitted ones in one wave of a few grouped,
file-disjoint batches; nothing found during that wave is fixed in this run. At its
end it writes a ledger note for every real finding left unfixed and deletes
every picked-up note it refused as already resolved, under
`docs/decision-notes/carried/` in the integration worktree — one small file
per note, named for its id, carrying what is wrong, where, its severity, and
why it was not fixed (`code-review-fix-loop`, and
`.agents/rules/findings-go-in-decision-notes.md`). *Standalone degradation:
upstream writes and removes these notes with `carried_findings.py`; here
the loop's lead writes and deletes the note files directly.*

The lead copies every ending into the task file's Findings table. The
closing verification is the project's verify command
(`[project] verify_cmd` in `.agents/config.toml`), run in the integration
worktree. Its output goes to a file under `logs/`, and only the failing
tail is read. A red blocks the pull request, so it is fixed in place: one
fresh fixer over the failing files under the loop's Step 4 rules, then the
command once more. Any check still red after
the one retry is carried, and no verified commit is recorded and nothing
is pushed for it — stop and tell the owner instead, because the push guard
refuses a push whose commit never passed verification, honestly.

## Record the verified commit

Confirm the integration worktree rests on the run branch and is clean —
`git -C <integration-worktree> symbolic-ref -q HEAD` prints
`refs/heads/plan/<run-slug>`, and `git -C <integration-worktree> status --porcelain`
prints nothing — then re-run every acceptance check once and record its
result in the task file. Record the commit by updating the run record's
`Verify-status SHA` field through `agentic_workflows.plan_run_state`
(`references/run-state.md`).

## Secret scan

Before pushing anything, scan two things with
`agentic_workflows.secret_scan`: `scan_diff_for_secrets` over
`git diff <run base>..HEAD` in the integration worktree, and
`scan_text_for_secrets` over the drafted pull-request body. On
any match, stop and name the file and line to the owner — never the
matched value. On a clean pass, record the commit in the run record's
`Secret-scan-clean SHA` field.

## Push and open the pull request

Push with exactly this form — the push guard allows no other:

```bash
git -C <integration-worktree> push -u origin HEAD:plan/<run-slug>
```

Open or update the pull request following `.agents/rules/github-pr-cli.md`.
On the first push, open it against `main` and record its URL in the run
record's `PR URL` field. On a later push, the existing pull request's state
must be exactly `OPEN`; anything else stops the push.

The body opens with the run's specs — every spec's path and alias, from the
task file's `Specs:` line — and no step writes a spec's `Status`: each stays
`Approved` after landing. It then carries three tables from the task file:
**Tasks** (every task with each criterion's latest result), **Findings**
(every finding and its ending — fixed with its task, refused with its reason,
carried with its note), and **Decisions** (every choice the lead made for the
owner). Write the specs list into a body file under `logs/`, append the three
sections from the task file with `sed -n`, and pass it with `--body-file`;
never retype the tables.

## Cleanup

Release the integration worktree —
`python3 .agents/scripts/worktree_acquire.py release --name <run-slug> --run plan/<run-slug>`
— then set the run record's `Run status: Finished` with terminal outcome
"pull request opened", and set the task file's `Phase: done`. The pull
request review is the run's human checkpoint.

## Consent

Consent gates (`.agents/rules/memory-consent.md`) are never overridden. The
one stated exception: the `/implement` invocation authorizes its own ledger
writes — one note per finding the run or its review loop carries, and the
deletion of every picked-up note it fixed or refused
(`.agents/rules/findings-go-in-decision-notes.md`).

## The final report

The skill's last turn renders two tables for the owner: the **Decisions
Table** — every choice the lead made, in plain language — and the
**Findings Table** — every finding with its ending. A refusal or a carried
finding that reaches nobody is indistinguishable from one nobody made.
