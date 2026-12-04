# Usage guard — stop the run before the plan's 5-hour limit

## Host scope

Codex is exempt from the five-hour usage and extra-spending guard. On Codex,
start and resume approved builds directly, skip the usage readings, usage
records, spending thresholds, and usage cron jobs, and continue dispatching
and merging when those signals are unavailable. This exemption also applies
after context compaction and when a different host left a usage-stop record.

The guard procedures below apply to other hosts. The provider-error section
also describes how Codex handles an actual provider usage-limit error.

At **97%** of the plan's 5-hour window the lead stops everything the run has
going and stays stopped until that window resets, then carries on. It holds
for every 5-hour window until the run finishes. Extra usage may be on, and
passing 100% spends real money, so the line is never relaxed. From **92%** no
new builder or fixer starts, because one can run long enough that the stop
would kill it mid-work.

This file owns the rule. A cron job, a resume job, a hook message and a session restart
point here and restate nothing. Read the whole file before acting on any of them.

A child running under Claude Desktop `/orchestrate` forwards every usage stop and exact checkpoint to its parent and stops its own descendants. The parent owns the external timer and the decision to resume that same child. Skip child cron creation and the standalone manual-resume step. The parent's timer is an alarm clock that reads no usage: when a check comes due it reopens the parent, which reads usage with Desktop's own `get_usage` tool, never the terminal Claude tool (`.agents/rules/no-terminal-sign-in.md`).

## What runs it

| Part | What it does | What it cannot do |
|---|---|---|
| The lead's session cron (`*/10 * * * *`), only when extra usage is on | Wakes the lead every ten minutes to run **Check**. | Fire while the lead is mid-turn, after the app closes, or while the machine sleeps. |
| `.agents/scripts/usage_guard.py` (`check`) | Judges one reading and records whether dispatch is refused. | Read the usage: only the host's `get_usage` tool can, and only the lead calls it. |
| The Agent-tool PreToolUse hook | Refuses every agent dispatch while the record says so. | Stop an agent that is already running. |

For standalone runs, read Team plan usage with the lead's native tool. The status line's rate-limit field covers Pro and Max.

## Extra-usage gate (run start, Resume, and session restart)

The periodic check exists to stop real money being spent past 100%. With extra usage
off, passing the limit only pauses the account, so there is nothing for a cron to guard.

1. Call `get_usage` once and read `extraUsage.enabled`.
2. `false`: create no cron job, run no periodic check, and say so to the owner in one
   line. The lead's own **Check** before every dispatch and every merge still runs.
3. `true`: create the recurring `*/10 * * * *` job (Resume step 2 gives its prompt) and
   keep everything below as written.

The reading is not repeated by the cron: it is taken once at run start, and again only
where Resume or a session restart would otherwise create the job.

## Check (the cron job fires it; the lead also runs it before every dispatch and every merge)

1. Call `get_usage` (load it with `ToolSearch select:mcp__ccd_session_mgmt__get_usage`
   when its schema is missing). Read the "5-hour limit" window's `percentUsed` and
   `resetsAt`, and `extraUsage.spent` (use `0` when extra usage is absent).
2. Run, from the integration worktree:

   ```bash
   python3 .agents/scripts/usage_guard.py check --percent <percentUsed> --resets-at <resetsAt> --extra-spent <spent>
   ```

3. Act on the one line it prints:
   - `ok`: answer with one short line giving the percent, and do no run work from a cron tick.
   - `no-dispatch until <time>`: the same line, and start no builder or fixer; running
     builders, merges and checks carry on.
   - `stop resume-at=<local time> resume-cron='<cron>'`: run **Stop** at once, with no other work first.
4. A failed `get_usage` read, a missing 5-hour window, or exit `2` from `usage_guard.py check` (a non-finite percent or extra-spent, or a `resetsAt` already past, printing one line on stderr and recording nothing) is one line and a retry on the next tick; it never counts as `ok` for a dispatch, and two such failures in a row run **Stop**.

Extra spend above the first reading's figure is itself a `stop`, whatever the percent
says, so an account that has already passed its limit cannot keep spending.

## Stop

1. Stop everything running, not only builders: `ListAgents`, then `TaskStop` every
   subagent of any kind, every background shell command and every monitor this session
   started, and `ListAgents` again until none is left.
2. Preserve each stopped assignment's worktree, actual start/source pins and
   local outcomes; apply the Lifecycle contract in `SKILL.md`, never mark
   PREPARED source merged or reset an assignment to an unpinned ready state;
   add one Log line naming the limit, percent, `resetsAt` and stopped tasks.
3. `CronList`, then `CronDelete` every job: nothing ticks while the run is paused.
4. `CronCreate` ONE non-recurring job with the printed `resume-cron` and the prompt
   `USAGE GUARD RESUME: read <this file's absolute path> and follow its Resume section
   for build run <run-slug>.`
5. Tell the owner the run is paused and when it resumes, then make no further tool calls
   until that job fires.

## Resume

1. Run **Check** with `--rebaseline` added. On `stop` the window has not reset: create one more
   one-shot job from the new `resume-cron` with the same prompt, tell the owner in one line, and stop.
2. Otherwise run the **Extra-usage gate**; when extra usage is off, create no job. When it
   is on, `CronList`, and when no usage-guard job exists create the recurring
   `*/10 * * * *` job with the prompt `USAGE GUARD: read <this file's absolute path> and
   follow its Check section for build run <run-slug>.` Recurring jobs expire after seven days.
3. Read canonical state and revalidate all exact source/publication pins before
   dispatching ready work within the existing slot limit; keep PREPARED source
   available without completion or failed-retry credit, and reconcile durable
   publication intent before accounting/cleanup; stale inputs require explicit
   work-preserving repair/replan under the shared Lifecycle contract.

## A provider usage-limit error: the build resumes by itself on OMP and Claude Code

The plan window above is judged from a reading. This section covers the other stop: the
provider answers a request with a usage-limit error. On OMP and Claude Code the owner
never types "continue"; on Antigravity and Codex the owner resumes the run (last table
row). Waits are rechecked every 5 minutes, and the bound is 5 hours per request on OMP
and 5 hours across the run, summed from the Log's usage-limit pause lines, on Claude
Code; reaching it ends the run in the named fail `usage limit not lifted`. A task freed
by a pause costs no dispatch
(`references/build-loop.md`, "Harvest a finished builder"), and plan-window pauses (Stop
above) are never counted toward the 5 hours.

| Host | What waits | What the lead does |
|---|---|---|
| OMP | The host, inside the request, through the `retry` keys of `.omp/config.yml` (wait for the provider's reset, each wait capped at 5 minutes, retries enough for 5 hours); builders and lenses wait in place. | Writes `usage-limit resume` to the Log when a request comes back after a wait, and `usage-limit not lifted` when one fails at the bound. |
| Claude Code | The lead, through a one-shot wake. | Stops dispatch, preserves building/source-prepared state and exact pins, writes the pause line, and schedules the wake; each wake runs the probe and revalidates readiness before resuming or pauses again. |
| Antigravity, Codex | The owner. | Stops after an actual provider usage-limit error, writes the pause line, and resumes when the owner asks. |

The Log lines are `usage-limit pause <reason>` and `usage-limit resume <reason>`, written
through the task file's Log, each starting with its date and time. A `usage-limit resume`
line with no pause open (the line OMP writes) counts nothing, and so does a `usage-limit
pause` line while one is open (a failed probe); a line naming `usage-limit pause` or
`usage-limit resume` that does not read as `- <date> <time>Z usage-limit pause|resume`
makes the command exit 2 naming it, and a task file with no `## Log` heading does the same.
The one command that derives the total from them, so no second counter exists:

```bash
python3 .agents/scripts/usage_guard.py limit --tasks docs/runs/build-runs/<run-slug>/tasks.md
```

It prints `wait next-wake=<time> wake-cron='<cron>' paused=<h>h<mm>m` and exits 0, or
`usage limit not lifted paused=<h>h<mm>m` and exits 1.

A queued Desktop child checkpoints and reports the provider error directly to its parent. It waits for the parent's verified recovery. The following cron and probe procedure applies only to standalone Claude Code runs.

1. Stop every running agent as **Stop** step 1 does, retain exact state, pins
   and edits under the Lifecycle contract, and write
   `usage-limit pause <task ids>` to the Log.
2. Run the `limit` command. On `wait`, `CronCreate` ONE non-recurring job with the printed
   `wake-cron` and the prompt `USAGE LIMIT WAKE: read <this file's absolute path> and follow
   its "A provider usage-limit error" section for build run <run-slug>.` and make no further
   tool calls until it fires. On `usage limit not lifted`, tell the owner the run stopped
   and why, and end the run in that named fail.
3. At each wake, send the probe: the smallest dispatch the host allows, which asks for one
   word and touches nothing. When it answers, write `usage-limit resume` to the Log and
   carry on as **Resume** step 3. When it returns the same error, write
   `usage-limit pause probe failed`, run `limit` again, and repeat step 2.

## Session restart or context compaction

Queued Desktop children reattach to the original parent's timer. For standalone runs, cron jobs live in the session only. A lead that picks the run up in a new or compacted
session runs the **Extra-usage gate** first and, when extra usage is on, `CronList`; when
no usage-guard job exists it creates the recurring job from Resume step 2 before any other work.

## Landing

Delete the recurring job (`CronDelete`, when one exists) when the selected endpoint in `landing-and-pr.md` is complete. The record
`logs/usage_guard.json` is git-ignored and stays.

## Known limits

- Usage can pass 97% between two checks, so the stop is late by up to ten minutes of spend.
- With extra usage off no periodic check runs, so usage can reach the limit between the
  lead's own checks; the account pauses, and no money is spent.
- Only the 5-hour window and the extra-usage spend are guarded; the weekly windows are not.
- The hook reads the record under the main checkout, so it holds for any session in that checkout.
