"""Tests for Priority-Queued Cancellable Background Rebuild Scheduler."""

from __future__ import annotations

from typing import List
import pytest

from kenforma.part.async_rebuild_scheduler import (
    AsyncRebuildScheduler,
    JobCancelToken,
    PRIORITY_BACKGROUND,
    PRIORITY_FEATURE_EDIT,
    PRIORITY_INTERACTIVE,
)


def test_edit_coalescing_and_deterministic_priority_ordering() -> None:
    sched = AsyncRebuildScheduler(max_workers=2)
    executed: List[str] = []

    def _make_job(label: str):
        def _run(tok: JobCancelToken) -> str:
            tok.check()
            executed.append(label)
            return label

        return _run

    # Submit 3 rapid edits for doc "bracket" -> first 2 must coalesce, only rev 3 runs
    sched.submit("bg_part", 1, _make_job("bg_1"), priority=PRIORITY_BACKGROUND)
    sched.submit("bracket", 1, _make_job("bracket_1"), priority=PRIORITY_FEATURE_EDIT)
    sched.submit("bracket", 2, _make_job("bracket_2"), priority=PRIORITY_FEATURE_EDIT)
    sched.submit("bracket", 3, _make_job("bracket_3"), priority=PRIORITY_FEATURE_EDIT)
    sched.submit("drag_part", 1, _make_job("drag_1"), priority=PRIORITY_INTERACTIVE)

    assert sched.coalesced_count == 2
    assert sched.pending_count == 3

    results = sched.drain_all(parallel=False)
    assert [r.value for r in results] == ["drag_1", "bracket_3", "bg_1"]
    assert executed == ["drag_1", "bracket_3", "bg_1"]
    assert sched.completed_count == 3


def test_cancellation_and_parallel_drain() -> None:
    sched = AsyncRebuildScheduler(max_workers=2)

    def _ok(tok: JobCancelToken) -> int:
        tok.check()
        return 42

    sched.submit("doc_a", 1, _ok)
    sched.submit("doc_b", 1, _ok)
    assert sched.cancel_document("doc_a") is True
    assert sched.cancel_document("missing") is False

    res = sched.drain_all(parallel=True)
    assert len(res) == 1
    assert res[0].doc_id == "doc_b"
    assert res[0].status == "COMPLETED"
    assert res[0].value == 42

    with pytest.raises(ValueError, match="max_workers"):
        AsyncRebuildScheduler(max_workers=0)
