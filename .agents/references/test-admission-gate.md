# Test Admission Gate

## 5. Test Admission Gate

**The spec's scenarios are the test plan, and tests are cut by flow.** Plan one test for each flow's main path and one for each distinct failure case the flow must handle (`.agents/skills/spec/references/spec-template.md`, "Scenarios are the test plan"), and no other new test. One test may prove several scenarios of one flow, so several criteria share one test.

- **A distinct scenario** differs from every other in its starting state, its actor or action, a dependency's behavior, or the order of events, and leads to a different outcome or path — each is its own criterion, so different real situations are always covered.
- **A flow's main path and its alternate valid paths share one test** — the same entry point and setup, each scenario a parameter row or an assertion of it.
- **A distinct failure case is its own test** — a different error the flow must handle, or a dependency failure it must survive, needs its own starting state to fail for its own reason.
- **A value variant** of one scenario — another malformed input, the other side of the same boundary — is a parameter row of that scenario's test, never a test of its own.
- **A fix adds no test when an existing test or command already shows the problem** — it re-runs that proof, red before and green after; a new test is written only for a planned scenario with no test, or when no cheaper proof can show the defect.
- **Never derive a test from a file or a function**: no test per module touched, no mirror of the source tree, no test for an edge case no scenario names.
- **Test through the AC's own `Entry:`** — the command, route, job, node, hook, or loaded file a user or the running program reaches — at the lowest level that still keeps the real boundaries the scenario crosses. A function only tests call is never an entry point, and an AC with a `via` is proven by a test that enters at the entry and reaches the new code through the connection. An AC with a missing or malformed `Entry:` is refused, listing every such AC, and an AC with `Entry: none` is tested through its `Check:` command.

A planned test still ships only when it passes all four checks:
1. **Observable assertion:** checks returned behavior, state, or an emitted contract — never mock calls.
2. **Meaningful red:** fails for the scenario's stated reason before the fix.
3. **Realism:** composes the production contract the way production does: an end-to-end test enters through the AC's `Entry:` and uses no stand-in for in-repo code, only for what lies outside the repository (the network, a provider, the clock).
4. **Non-duplication:** no existing test already proves the same scenario; extend or reuse that test instead.

An unplanned test a builder finds necessary needs a one-line reason in its notes naming the real situation no planned scenario covers, and goes inside a test file the task's `Owns` lists, never a new unowned file; a reviewer may then ask for it to become a scenario or be deleted.

---

## 6. Mandatory Integration-Test Decision

Every brief must state: `Integration test decision: REQUIRED | NOT REQUIRED`.
- `REQUIRED` if persistence, transactions, API boundaries, async events, process boundaries, or permissions cross components.
- `NOT REQUIRED` valid ONLY if no boundary changes and an existing integration test proves the exact changed contract.
