---
trigger: glob
globs: "**/*.py,**/*.ts,**/*.tsx,**/*.js,**/*.jsx,**/*.go,**/*.rs,**/*.java,**/*.kt,**/*.rb,**/*.swift,**/*.c,**/*.cpp,**/*.cs"
paths:
  - "**/*.py"
  - "**/*.ts"
  - "**/*.tsx"
  - "**/*.js"
  - "**/*.jsx"
  - "**/*.go"
  - "**/*.rs"
  - "**/*.java"
  - "**/*.kt"
  - "**/*.rb"
  - "**/*.swift"
  - "**/*.c"
  - "**/*.cpp"
  - "**/*.cs"
---

# LLM Tool Output Validation Pattern

How an LLM tool call's arguments become trusted data.

## The rules

- **DTO Requirement:** ALWAYS use a dedicated validation schema/DTO in the project's own idiom to validate LLM tool outputs (`response.tool_calls[0].arguments`).
- **Decoupling:** Decouple LLM data transfer models from the domain models they feed. Domain models often contain internal metadata (IDs, indices, timestamps) that the LLM does not return.
- **Atomic Validation:** Prohibit manual `dict.get()` or `isinstance(x, dict)` checks for LLM responses. Validate the whole arguments payload in one step with the DTO's own validator, so structure and type safety are enforced together.
- **Contract Sync:** Prefer generating the LLM tool schema from that same DTO via the project's schema-serialization boundary, so the prompt and the implementation stay in sync.
