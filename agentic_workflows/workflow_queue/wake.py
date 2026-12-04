"""An alarm tick reopens the parent when its check time passes; it reads no usage.

The parent reads usage with Desktop's own usage tool after it reopens. Only the
bound parent hook can deliver a wake.
"""

from __future__ import annotations

import fcntl
import sys
import time
from pathlib import Path

from agentic_workflows.file_io import write_text_atomic
from agentic_workflows.usage_guard import LIMIT_RECHECK
from agentic_workflows.workflow_queue.state import Queue
from agentic_workflows.workflow_queue.timer import Driver
from agentic_workflows.worktree_capacity import capacity_lock


def movable(queue: Queue) -> bool:
    """Whether the parent has work it could move once a fresh reading allows it."""
    return any(
        job.holds_slot
        or job.phase == "launching"
        or (job.phase == "waiting" and not queue.reason(job))
        or (job.phase == "paused" and job.pause_reason == "usage")
        or job.landing_due
        for job in queue.jobs.values()
    )


def tick(file: Path, driver: Driver) -> dict[str, object]:
    now = driver.clock()
    with capacity_lock(file.parent / "queue.lock"):
        queue = Queue.from_json(file.read_bytes())
        watch = queue.watch
        if not watch.armed:
            return {"action": "finished"}
        due = watch.due is not None and watch.due <= now
        if due:
            watch.expire(now)
            write_text_atomic(file, queue.to_json())
        if queue.stop_jobs() or (due and movable(queue)):
            deliver(file, queue, driver)
        return {
            "action": watch.verdict.value,
            "reason": watch.reason,
            "due": watch.due.isoformat() if watch.due else None,
        }


def deliver(file: Path, queue: Queue, driver: Driver) -> None:
    now = driver.clock()
    if queue.watch.signal and now - queue.watch.signal < LIMIT_RECHECK:
        return
    queue.watch.signal = now
    write_text_atomic(file, queue.to_json())
    driver.open(queue.parent)


def listen(directory: Path, transcript: str) -> int:
    if not transcript or not directory.exists():
        return 0
    for file in directory.glob("*.json"):
        queue = Queue.from_json(file.read_bytes())
        if queue.transcript != transcript or not queue.watch.armed:
            continue
        with file.with_suffix(".listener").open("a") as listener:
            try:
                fcntl.flock(listener, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return 0
            while True:
                with capacity_lock(directory / "queue.lock"):
                    queue = Queue.from_json(file.read_bytes())
                    watch = queue.watch
                    if not watch.armed:
                        return 0
                    if watch.signal and watch.signal != watch.delivered:
                        watch.delivered = watch.signal
                        write_text_atomic(file, queue.to_json())
                        sys.stderr.write(
                            f"Resume /orchestrate in this original Desktop parent {queue.parent}. Read saved status, then Desktop's get_usage and native children before dispatch.\n"
                        )
                        return 2
                time.sleep(5)
    return 0
