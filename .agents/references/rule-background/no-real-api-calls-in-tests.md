# No Real API Calls in Tests — background

The incident, rationale, and detail behind `.agents/rules/no-real-api-calls-in-tests.md`, moved here so the rule itself stays short. The rule is the owner of what to do; this file explains it.

## The incident that surfaced this

Enabling parallel test execution (2026-07-13) exposed a test that crashed
roughly 1 run in 4 with a real, unmocked provider API call deep
inside a third-party async networking library. Root cause: a background-job
runner (`start_isolated(job_id, coroutine)`-style) runs its coroutine on a
**separate OS thread with its own fresh event loop**
(`asyncio.to_thread(...)` → `asyncio.run(...)`), fire-and-forget. A test
patched the orchestrated component only for the duration of an HTTP call,
then let the `with patch(...)` block close and the test function return. The
background thread hadn't run yet; once the patch was undone, it read the real
class and made a real network call. Because it ran on an unrelated thread,
pytest's built-in unraisable/thread-exception capture attributed the crash to
whatever *other* test happened to be running at that instant — making the
failure look random and misattributed.

A raw exception from deep inside the networking library (instead of the
network guard's own clean assertion failure) shows that a connection attempt
reached the library; it does not show that the guard had already been
torn down. Read from the library source and one mutation trace (not
reproduced in isolation), a connection made while the guard is still active
ends in the library's own error and the guard's own message is lost, because
the library records only `OSError` and `RuntimeError` failures. Tell the two
cases apart by whether background work outlived its test, not by the error's
shape.

## Mechanical enforcement

An autouse conftest fixture can fail any test which leaves a background job
still running at its own teardown (an active-jobs registry still non-empty),
regardless of which production code path triggered the spawn. This is the
same kind of mechanical, non-optional enforcement this repo already uses for
other invariants (e.g. a check that enforces dependency injection over
monkeypatching) — a written rule alone is not sufficient, because the failure
mode here is silent and can hide for a long time before parallel execution
(or bad luck) surfaces it.

## Existing infrastructure to reuse, not duplicate

The rule's statement that no verify target passes `--allow-live-api` was
corrected 2026-09-08 with the creator's approval: this file used to say the
repo had no CI pipeline at all, which stopped being true when a CI pipeline
landed. That pipeline runs the project's verify command (configured at
`[project] verify_cmd` in `.agents/config.toml`), which does not pass
`--allow-live-api`, so the statement it supported still holds.
