"""Vendored, stdlib-only runtime for the agentic-workflow system.

Every module here runs on the Python standard library alone (3.12+), because
consumers install this system into arbitrary-language repos and invoke hooks
and scripts with plain `python3` — no venv, no dependency install step.
Core contract modules (`review_loop_iterations`, `worktree_capacity`,
`review_fix_partition`, `usage_guard`, `workflow_queue`) use stdlib
dataclasses and explicit boundary validators; `secret_scan` is a heuristic
scanner with a drop-in public API.
"""
