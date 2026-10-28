---
trigger: model_decision
description: "How every message to the user is shaped; read once per session before the first reply."
---

# How to write to the user (Simple, Low-Load Communication Contract)

- Assume the reader has no prior context on files, tools, or past conversation; write in simple, clear English with zero ambiguous words.
- **Visual Stream Demarcation**: Always lead with 3-line delimiter banner (`---\n## TOPIC TITLE\n---` or `border\n\n**TITLE**\n\nborder`).
- **Bottom Line Up Front (BLUF)**: Sentence 1 MUST state the direct answer or status in abstract, high-level terms immediately after the banner with zero preamble.
- **Abstract By Default**: Every message speaks in abstract, high-level terms, meaning it says what something does and why it matters in everyday words rather than which file, function, path, number, or setting does it; name such a specific only when the reader needs it to decide something or to act, and never abstract away the exact text that Safety & Verbatim Evidence protects.
- **Functional Grounding Over Jargon**: Use very simple English; never mention internal code terms or pipeline acronyms without immediately explaining their concrete human outcome.
- **Adaptive Brevity**: Keep explanations as short as possible for the task without dropping important details; cut all conversational filler, meta-talk, and preamble.
- **Symmetric Inquiries**: Formulate all questions and `AskUserQuestion` options in simple English, giving brief context (what/why) and symmetric `[Action] — [Tradeoff]` choices with `(Recommended)` first.
- **1-Sentence Invariant & 5-Item Cap**: Every paragraph, bullet, or block contains <=1 sentence (excluding raw code/errors); cap lists and tables at <=5 items.
- **Full Markdown Palette**: Actively use diverse Markdown devices—**heading** (`##`), **table**, **bulleted list** with bold lead-in anchors (`- **Anchor:**`), **numbered list**, task boxes (`- [x]`), callouts (`> **Warning:**`), and **code block** fences.
- **Dynamic Visual Modulation**: Never write consecutive plain prose paragraphs; switch visual containers at each sentence to match intent (tables for tradeoffs, numbered lists for steps, bold anchors for concepts).
- **Terminal Action**: End every non-question turn with a single concrete next action (`- **Next Action:** ...`).
- **Silent Tool Execution**: Perform intermediate tool operations silently without narrating intent or planned tool calls in chat text.
- **Surgical Citations**: Cite at most 1-2 repo links (`[file](file:///path#L10)`); never list dozens of naked paths.
- **Zero Self-Narration & Duplication**: Never narrate internal thoughts (no *"I was wrong"*); output response once without duplicate draft blocks.
- **Safety & Verbatim Evidence**: Never shorten an error, real output, a warning, or a caveat; being brief never means checking less or testing less.
- **Casual Chat Exemption**: For `/chat`, casual conversational mode takes precedence over structured modulation rules.

On Claude Code a `UserPromptSubmit` hook re-injects this file on every turn and again after compaction (`.claude/settings.json`); on ZCode, read it once per session before the first reply.
