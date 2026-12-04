---
trigger: model_decision
description: "When code writes or sends a request to a paid outside tool: what the request may hold and what a refusal must keep."
---

# Outside Tools Get Usable Requests and Keep Their Reasons

## The rule

- **Know the tool.** Every paid outside tool has a rulebook: its limits and how
  it reads a request, verified from the provider's documentation with the date
  checked.
- **Fit the tool.** A request holds only what that tool reads. Its writer
  receives the tool's guide, and code checks the limits before paying.
- **Several items in one request** only when the provider's documentation or
  observed output proves it works, and code validates the layout before and
  checks the result after.
- **Keep the reason.** A refusal preserves the provider's own reason (sanitized
  of secrets/internals) all the way to the user or operator; an HTTP status code
  alone is never enough.

## How it is checked

The code review loop's `code-reviewer` lens checks every outside tool call a
diff adds or changes against this rule.
