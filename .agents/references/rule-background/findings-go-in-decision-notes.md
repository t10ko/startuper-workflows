# A Noticed-But-Unfixed Finding Goes In A Decision Note — background

The incident, rationale, and detail behind `.agents/rules/findings-go-in-decision-notes.md`, moved here so the rule itself stays short. The rule is the owner of what to do; this file explains it.

## Origin

Recorded 2026-08-21 at the user's direction, after a 115-task run scattered
findings across code comments and a run-state file with no single place to read
them.

## Why not a comment, a plan, or a run-state file

A comment reaches whoever opens that file for some other reason. It is
invisible to anyone asking "what is still open?", it carries no severity and no
owner, nothing marks it resolved when someone fixes it, and it dies silently
when the file is refactored away.

A plan and a run-state record are both scoped to one piece of work and stop
being read the moment it lands. A plan states what will be done; a finding
states what is wrong. Mixing them hands the plan's readers a backlog they did
not ask for, and loses it when the plan finishes.
