# Note mode

This reference is spec's note-mode entry point — read it when the task
source is an accepted decision note under `docs/decision-notes/`.

## Gate

Enter note mode on a top-level decision note whose `status` is `accepted` or `partly built`. **Refuse** any note whose `status` is `built` (naming `status: built` as the reason) or any other status, or on an unbuilt decision item missing its Decision, Owner, or Rules field. Stop and name
exactly what is missing rather than repairing the note here.

Note mode runs the same history packet (`python3 .agents/scripts/area_history.py <area files> --out tmp/spec-packets/<spec-slug>-history.md`), foundation trigger evaluation, and pre-draft foundation question as every other `/spec` mode (`SKILL.md` §1 and §3).

## Claim check

Before drafting anything, check every factual claim in the note's **unbuilt decisions** (skipping decision IDs listed in the note's `built_decisions` or `not_planned` front-matter lists; `unbuilt_decisions` only) against the
code, with file:line evidence — claims like "only X reads Y", "changes
nothing today", "the only consumer", or what an outside tool can do. Run it
on the note alone, before any specification draft exists: the coordinator
does it directly when the note has 2 or fewer unbuilt decision items, otherwise
the research wave's `spec-discovery-scout` checks them as part of its brief.

When a claim does not hold, the decision it supports cannot be built as
written. This never routes the note away and never stops the workflow: draft
one proposed new decision item that repairs it — any new decision added to the
document that contradicts anything already written overrides all contradictions
(the deliberation workflow's append-only rule is obsolete; any new rule or
decision added overrides prior contradicting decisions) — and carry it forward
to "False claims surface at spec approval" below.

## Settled items are cited, never re-asked

Every unbuilt accepted decision item in the note is settled input, not a question.
The drafted specification sets `**Realizes:** <note path> D<n>, ...` in its header for the decision IDs of the note that this specification **fully** implements (never list a partially implemented decision ID in `**Realizes:**`). Because `**Realizes:**` in the header already records the relationship with the source note, the **source note itself is excluded** from the `Related design <path>` decision requirement in `## 5. Decisions`.
Cite each settled item by its id (for example "D2") from the specification's own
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
forward as a scenario line in §4 of the specification, in the template's
line form (`.agents/skills/spec/references/spec-template.md`), unchanged
in substance — do not invent a new scenario the note never stated, and do not
drop one the note did.

## False claims surface at spec approval

Every proposed decision item from the claim check above is shown at
the specification's own approval question (§7 of the main workflow),
alongside its file:line evidence, as a named, reviewable decision overriding
prior contradictions in the note — never silently folded into the
specification text, and never approved by anything but that same explicit yes.
