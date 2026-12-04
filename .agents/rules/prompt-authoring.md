---
trigger: glob
globs: "**/.agents/skills/**,**/.agents/specialists/**,**/.agents/rules/**,**/.agents/workflows/**,**/AGENTS.md"
paths:
  - "**/.agents/skills/**"
  - "**/.agents/specialists/**"
  - "**/.agents/rules/**"
  - "**/.agents/workflows/**"
  - "**/AGENTS.md"
---

# Prompt Authoring Rules

Applies to every prompt or prompt fragment sent to an LLM, including system
prompts, runtime instructions, retry feedback, reviewer prompts, and templates
under any `prompts/` folder. Rules 8, 9 and 10 also apply to the instructions
this repository gives the coding assistants that work in it: `AGENTS.md`, the
rule files under `.agents/rules/`, the skills under `.agents/skills/`, the
workflows under `.agents/workflows/`, and the agent definitions under
`.agents/specialists/`.

## The rules

0. **No Spoon-Feeding (read this before every other rule):** Applies to every model call the application itself makes — its planners, writers, generators, checkers and judges — and to everything one request is built from: prompt files, briefs, guides, retry feedback, tool descriptions and schema field descriptions. It does not apply to the instructions for the coding assistants that build the project. Capable AI steps exist to apply judgment, not to replay prompt-shaped if/else branches.
   - **Give:** the goal and why it matters; the facts and material the step needs, including what was already tried and what happened; the hard limits (the output contract, the budget, safety, and the invariants code also enforces); the tools to act; and, for a step producing open-ended or creative work, a place in its answer for notes on any adaptation it chose.
   - **Never give:** "if X, do Y" recipes; lists of situations with prescribed answers; examples that stand in for judgment; step-by-step methods the step can choose for itself; or flags and fields whose rules encode one situation.
   - **A narrow instruction is allowed only with measured evidence:** a proven model bias, or a failure that repeated after general guidance. The decision note or spec that introduces it records that evidence, and the instruction is worded no narrower than the evidence. This is rare.
   - **Code enforces invariants** (consistency between stored results, budgets, caps, schemas); the AI steps make the judgment calls. Never turn a judgment into code branches or into branch-shaped prompt rules.
   - **When an AI step fails,** first find what it lacked (context, facts, tools, or a clear goal) and supply that; a case rule is the last resort and meets the evidence bar above.
1. **Hard Limits First:** State the few hard limits, what must never happen (`Never...`), before anything else. A hard limit bounds the step's freedom; it never lists situations with prescribed answers (rule 0).
2. **Exact Contract:** Define exact output schema. Forbid extra prose/keys.
3. **No Hidden Reasoning:** Do not use `<thinking>` tags or request scratchpads.
4. **Validation:** Instruct the model to silently self-validate against constraints before outputting.
5. **Temperature:** Never set a custom temperature on a structured lane call unless a benchmark proves it helps; steer determinism through the exact output contract and reasoning level.
6. **Prompt Files Only:** Never hardcode long-lived prompt prose, system instructions, runtime instructions, reviewer instructions, or retry-feedback templates in application source files. Put static prompt text in `.md` files under the relevant `prompts/` directory; application code only loads/renders prompt templates and injects dynamic values.
7. **Runtime Loading:** Always load prompt files through the project's shared prompt-loading helper (enforcing path-escape protection and actionable missing-file errors) rather than constructing ad-hoc relative paths by hand at each call site.
8. **No Contradictions:** No two instructions that reach the same model may disagree: within one file, across every fragment one request is built from (the step prompt, shared blocks, guides, briefs, style views, retry feedback), or against the schema that validates the answer. Fix a contradiction by keeping one owner of the instruction and removing or rewording the other (`.agents/rules/single-source-of-truth.md`); never by adding a sentence that says which one wins, unless an order of precedence is itself the intended design.
9. **One Reading Only:** Every instruction means exactly one thing to a reader who sees only that request: define or replace vague words ("appropriate", "as needed", "relevant", "etc.") with the exact meaning they stand for, use one term for one meaning throughout, state numbers and limits exactly, and give every "it" or "this" a referent the reader cannot mistake. In a product prompt, one reading makes the goal, the facts and the limits exact; it never prescribes how the step reaches its judgment (rule 0).
10. **No Sprawl:** Judge every prompt edit, whether it adds, rewords or moves text, by the whole request it lands in (every fragment delivered with it, rule 8), not by its changed lines. Each small addition looks reasonable alone; over time they pile up into requests too long and repetitive to follow.
    - **Growth needs a reason:** an edit that makes a request longer names the failure the new text fixes, and first makes room by merging or removing text that repeats another instruction or no longer earns its place. A narrow instruction still meets rule 0's evidence bar.
    - **Rewrite, don't patch:** an edit that qualifies, extends or overrides an earlier sentence rewrites that sentence instead of adding another.
    - **Report the size:** the review states each touched file's word count before and after the change. Growth that names no failure, a repeated instruction, or a patch on a patch is a blocking finding.

## Fixing what is found

- **A contradiction or unclear instruction is fixed in the change that finds it** when that change touches one of the instructions involved.
- **The code review loop checks rules 0, 8, 9 and 10** through the `prose-accuracy-reviewer` lens, which reads every fragment the changed instruction is delivered with, not only the changed lines (`.agents/skills/code-review-fix-loop/SKILL.md`). A narrow instruction in a product prompt whose evidence no decision note or spec records is a blocking finding.
