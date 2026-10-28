# Note mode

This reference is spec's note-mode entry point — read it when the task
source is an accepted decision note under `docs/decision-notes/` (folded in
from the deleted `implement-note` skill).

## Gate

Never enter note mode on a note whose status is not `accepted`, or on a
decision item missing its Decision, Owner, or Rules field. Stop and name
exactly what is missing rather than repairing the note here.

## Claim check

Before drafting anything, check every factual claim in the note against the
code, with file:line evidence — claims like "only X reads Y", "changes
nothing today", "the only consumer", or what an outside tool can do. Run it
on the note alone, before any specification draft exists: the coordinator
does it directly when the note has 2 or fewer decision items, otherwise
the research wave's `spec-discovery-scout` checks them as part of its brief.

When a claim does not hold, the decision it supports cannot be built as
written. This never routes the note away and never stops the workflow: draft
one proposed new decision item that repairs it — any new decision added to the
document that contradicts anything already written overrides all contradictions
(the deliberation workflow's append-only rule is obsolete; any new rule or
decision added overrides prior contradicting decisions) — and carry it forward
to "False claims surface at spec approval" below.

## Settled items are cited, never re-asked

Every accepted decision item in the note is settled input, not a question.
Cite each one by its id (for example "D2") from the specification's own
requirements and decision list (§4, §5) instead of restating its rule text in
full, and instead of asking the owner anything §3 and §5 of the main workflow
would otherwise ask about it. Ground the specification in the code exactly as
§2 of the main workflow already prescribes; note mode changes what counts as
already decided, never how the repository is read.

`/spec`'s own owner questions (§3 and §5 of the main workflow) then apply only
to what the note's decisions leave open — a gap the note does not cover, an
ambiguity inside one of its own Rules, or a consequence the note did not
consider. A note supplies decisions; it does not supply the specification's
required sections (§1-§7 and the appendix parts whose trigger fires) around them, so anything only formed by those
sections stays eligible to ask about.

## Given/when/then examples become AC lines

Carry every plain given/when/then example already written in the note
forward as a scenario line in §4 of the specification, in CT-2's
line form (`.agents/skills/spec/references/spec-template.md`), unchanged
in substance — do not invent a new scenario the note never stated, and do not
drop one the note did.

## False claims surface at spec approval

Every proposed decision item from the claim check above is shown at
the specification's own approval question (§7 of the main workflow),
alongside its file:line evidence, as a named, reviewable decision overriding
prior contradictions in the note — never silently folded into the
specification text, and never approved by anything but that same explicit yes.
