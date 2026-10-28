# Context gathering

How a dispatched builder or reviewer gathers the code it needs. Most of a
subagent's spend is re-sending what it has already read, so every file read
early is paid for again on every later step. Gather less, later, and in
fewer steps.

**This file is the single owner of that guidance.** Agent definitions and
dispatch briefs point here instead of restating it.

## The order

1. **Read the grounding your dispatch names, first.** Upstream it arrives as
   a code packet: the functions you work on or review, in full, and only the
   signatures of the code they rely on, their callers, and the tests that
   call them, with what those tests use; a builder's packet also quotes the
   spec requirements and decisions its acceptance lines cite.
   *Standalone degradation: upstream prepackages each dispatch's grounding
   as a code packet; here the brief names the grounding artifacts directly.*
   Read what the brief names before opening anything else. Do not re-open a
   file or the spec the grounding already covers; a builder opens source
   only for a name the grounding does not define, or a section it names as
   left out.
2. **Find before you read.** Locate the lines with `rg -n` first, then read
   only that range with an offset and a limit. When a function you need sits
   just outside the named grounding, read exactly that function's range the
   same way, and note the extension in your output so the next dispatch
   carries it.
3. **Ask independent questions in one step.** Searches and reads that do not
   depend on each other's answers go out together, not one per turn.
4. **Bound every output.** Cap a search (`rg -m`, `| head`), run tests quietly
   (`pytest -q`), and send long output to a file under `logs/` you then search.
5. **Never re-read what is already in your context.** After your own edit,
   trust the edit; read back only a range you need to check.

## Symbol tools

Serena's symbol tools read the checkout the top-level session started in,
not a worktree, so inside a worktree their answers describe other code. For
symbol lookups inside a worktree, search the worktree itself (`rg -n`, then
a ranged read).
