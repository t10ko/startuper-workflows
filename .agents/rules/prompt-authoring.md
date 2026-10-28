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
prompts, runtime instructions, retry feedback, reviewer prompts, and
templates under any `prompts/` folder. Rules 8 and 9 also apply to the
instructions this repository gives its own agents: `AGENTS.md`, the rule
files under `.agents/rules/`, the skills under `.agents/skills/`, the
commands under `.agents/workflows/`, and the agent definitions under
`.agents/specialists/`.

## The rules

1. **Negative First:** Lead with highest-risk failure modes (`Do not...`, `Never...`).
2. **Exact Contract:** Define exact output schema. Forbid extra prose/keys.
3. **No Hidden Reasoning:** Do not use `<thinking>` tags or request scratchpads.
4. **Validation:** Instruct the model to silently self-validate against constraints before outputting.
5. **Temperature:** never set on a model call; steer determinism through the exact output contract and the caller's reasoning level.
6. **Prompt Files Only:** Never hardcode long-lived prompt prose, system instructions, runtime instructions, reviewer instructions, or retry-feedback templates in `.py` files. Put static prompt text in `.md` files under the relevant `prompts/` directory. Python may only load/render prompt templates and inject dynamic values.
7. **Runtime Loading:** Always load prompt files through the project's canonical prompt-loading utility, with template substitution for `{variable}` placeholders. Never construct `Path(__file__).parent / "prompts" / ...` by hand in production code. The utility is the one place that owns the path-escape guard and actionable missing-file errors.
   *Standalone degradation: upstream loads prompt files with its own `load_prompt`/`PromptTemplate` utility; this repo has no such utility yet — keep the prose in `.md` files and never inline it.*
8. **No Contradictions (owner decision, 2026-10-26):** No two instructions that reach the same model may disagree: within one file, across every fragment one request is built from (the step prompt, shared blocks, guides, briefs, retry feedback), or against the schema that validates the answer. Fix a contradiction by keeping one owner of the instruction and removing or rewording the other (`.agents/rules/single-source-of-truth.md`); never by adding a sentence that says which one wins, unless an order of precedence is itself the intended design.
9. **One Reading Only (owner decision, 2026-10-26):** Every instruction means exactly one thing to a reader who sees only that request: define or replace vague words ("appropriate", "as needed", "relevant", "etc.") with the criterion they stand for, use one term for one meaning throughout, state numbers and limits exactly, and give every "it" or "this" a referent the reader cannot mistake.

## Fixing what is found

- **A contradiction or unclear instruction is fixed in the change that finds it** when that change touches one of the instructions involved.
- **One found outside the change** is a finding (`.agents/rules/findings-go-in-decision-notes.md`), reported rather than left unsaid.
- **The code review loop checks rules 8 and 9** through the `prose-accuracy-reviewer` lens, which reads every fragment the changed instruction is delivered with, not only the changed lines (`.agents/skills/code-review-fix-loop/SKILL.md`).
