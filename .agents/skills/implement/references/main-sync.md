# Catching Up With Main

Once every complete group has a verified publication and durable accounting,
the run branch takes in main's latest work before the
review, so the review and the run's one full verification both see the
change exactly as it will merge.

Unpublished candidate/source receipts bind their exact run/main bases under
`SKILL.md`'s Lifecycle contract; main or run advancement invalidates those
receipts and requires fresh candidate checks before any later publication,
without resetting published work or discarding retained sources.

## The step

Run Git from the integration worktree's root, never through `git -C`.

1. `git fetch origin main`, then
   `git merge --no-ff --no-edit origin/main`:
   - **already up to date** — continue to step 2;
   - **merged cleanly** — run the merge quick checks over the files the
     merge changed (`git diff --name-only ORIG_HEAD HEAD`): the
     conflict-marker check, then the project's configured quick check
     (`[project].quick_check_cmd`, or scoped pre-commit lint/type hooks)
     (`references/build-loop.md`, "Publish a complete group", step 3). A
     semantic conflict a clean text merge hid — a lint or type break in a file
     both sides touched — surfaces here, not at closing verification; red is
     handled like a conflict below. Then continue to step 2;
   - **conflict, or a red quick check** — `git merge --abort` (only on a
     conflict), then cut
     one merge task over the conflicting or failing files whose brief says: merge
     `origin/main` at `<sha>` into your branch, resolve every conflict
     keeping both sides' intent, run the quick checks, and commit. Merge it
     like any task (`references/build-loop.md`), then repeat this step,
     because main may have moved meanwhile — at most five times; when main
     is still moving after the fifth, the run goes on from its last clean
     merge and the final report says so.
2. Note the main commit now held:
   `git rev-parse origin/main`. It is the review's
   base, so the review sees exactly this run's own change
   (`references/landing-and-pr.md`).
3. Run the scoped commit-gate / quick checks once in the integration worktree
   over the files the run changes since its base — `git diff --name-only <base>..HEAD`
   — redirecting output to a file under `logs/` and reading only the failures;
   never `--all-files`, so main's own lint debt stays main's, not this run's
   findings. Each failure is a finding held for
   the review's one fix wave like every other (`references/build-loop.md`);
   the wave's quick checks and closing verification re-run lint over
   what it fixed.

Every merge's checks include the conflict-marker check
(`references/build-loop.md`), so a conflict a builder missed cannot land.

Then set `Phase: review`.
