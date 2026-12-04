---
name: retro
description: End-of-session reflection that turns real session signals (corrections, recurring review findings, friction, surprises) into durable, repo-shared knowledge — proposed `.agents/rules/` updates, decision notes, or `MEMORIES.md` lines. Always asks before writing anything. Use when the user says "retro", "wrap up", "what did we learn", "capture learnings", or after a non-trivial session/PR lands.
disable-model-invocation: true
---

# retro

Turn what actually happened in this session into knowledge the *next* session (any developer, not just you) benefits from. Always propose each entry and wait for explicit confirmation before writing anything.

## When to use

- The user asks for a retro/wrap-up.
- A PR just landed and the session revealed something non-obvious.
- The user corrected you, or you had to work around ambiguous/missing guidance.

## When NOT to use

- Nothing notable happened. Say so; don't manufacture findings to fill a template (see anti-patterns).
- Mid-task, before anything has landed.

## Steps

### 1. Gather concrete signals

Read back over the session. Look for:
- **User corrections** — "no, do it this way" moments. Highest signal.
- **Recurring findings** — the same class of issue flagged more than once.
- **Friction** — a skill/rule/workflow's guidance was ambiguous, missing, or wrong.
- **Surprises** — something discovered that planning didn't anticipate.

Be concrete: "the `tdd-guide` workflow referenced `npm test` in a Python-only repo, costing a wrong command attempt" is usable. "Testing could be better documented" is not — drop it.

### 2. Sort into buckets — this decides where it lands

- **Repo-shared lesson** (a targeted rule update under `.agents/rules/`, a skill/workflow fix, or a decision note under `docs/decision-notes/`) — a defect/gap that would bite *any* developer or agent working in this repo, not specific to one person's taste. Litmus test: would a different developer hit the same problem? Yes → this bucket.
- **User preference** (project `MEMORIES.md`, per `.agents/rules/memory-consent.md`) — a preference about how *this specific user* likes to work, not a universal defect (e.g. communication style, review depth).
- **Not worth recording** — a one-off, already covered elsewhere, or too vague to act on. Say so and stop.

Don't conflate them: filing a personal preference as a repo-wide rule overfits shared knowledge to one person; filing a real defect as a memory-only note hides it from the rest of the team.

### 3. Check for duplication before proposing anything

```bash
rg -n "<keyword>" AGENTS.md .agents/rules/ docs/decision-notes/ MEMORIES.md 2>/dev/null
```

If root `AGENTS.md` or an existing rule under `.agents/rules/` already states the lesson, the fix is tightening the existing rule or pointing to it more clearly — never a duplicate file.

### 4. Propose — never write silently

Show the user the exact proposed content before writing anything:

- **Repo-shared edit / note** — the target path and exact diff or note text.
- **New `MEMORIES.md` line** — the exact bullet, following the existing one-bullet-per-entry format.

**Wait for explicit confirmation on each proposed item before writing it.** This is not optional — nothing is logged automatically. If the user doesn't respond or declines, don't write it (per `.agents/rules/consent-empty-answer.md`).

### 5. Write only what was confirmed

Write confirmed edits to the agreed repo files and confirmed lines to `MEMORIES.md`. These are working-tree edits only — this skill does not commit or push on its own. Say so in the report.

## Report

- What was logged (repo-shared rule/note / user memory), and where
- What was proposed but declined
- What was considered and dropped as not worth recording, with why
- Confirm nothing was committed — the human commits when ready

## Anti-patterns

- **Manufacturing feedback to fill a template.** If the session was clean, say so plainly.
- **Writing without confirmation.** Every persisted item must be explicitly approved first.
- **Duplicating `AGENTS.md`.** Check Step 3 before proposing — a new entry that restates an existing rule is noise, not knowledge.
- **Misrouting a personal preference as a repo-shared lesson**, or vice versa. Use the Step 2 litmus test.
