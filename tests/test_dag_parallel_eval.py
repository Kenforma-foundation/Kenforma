"""Tests for sub-DAG topological parallel evaluator with memoization & cancellation."""

from __future__ import annotations

from typing import List
import pytest

from kenforma.export._step.dag_parallel_eval import (
    CancellationToken,
    DagMemoCache,
    DagNode,
    RebuildCancelledError,
    evaluate_dag_parallel,
    topological_levels,
)


def _make_diamond_dag(calls: List[str], right_depth: float = 10.0):
    def _sketch(_d):
        calls.append("SketchBase")
        return 40.0

    def _left(d):
        calls.append("LeftBoss")
        return d["SketchBase"] * 8.0

    def _right(d):
        calls.append("RightBoss")
        return d["SketchBase"] * right_depth

    def _union(d):
        calls.append("Union")
        return d["LeftBoss"] + d["RightBoss"]

    return [
        DagNode("SketchBase", "sketch", (), {"w": 40.0}, _sketch),
        DagNode("LeftBoss", "extrude", ("SketchBase",), {"d": 8.0}, _left),
        DagNode("RightBoss", "extrude", ("SketchBase",), {"d": right_depth}, _right),
        DagNode("Union", "boolean", ("LeftBoss", "RightBoss"), {}, _union),
    ]


def test_parallel_dag_levels_and_incremental_memo_invalidation() -> None:
    cache = DagMemoCache()
    calls: List[str] = []
    dag1 = _make_diamond_dag(calls, right_depth=10.0)
    rep1 = evaluate_dag_parallel(dag1, cache=cache, max_workers=4)

    assert rep1.levels == (("SketchBase",), ("LeftBoss", "RightBoss"), ("Union",))
    assert rep1.max_parallel_width == 2
    assert rep1.cache_hits == 0
    assert rep1.cache_misses == 4
    assert rep1.results["Union"].value == pytest.approx(40.0 * 18.0)

    # Change only RightBoss parameter -> SketchBase and LeftBoss must be cache hits
    calls.clear()
    dag2 = _make_diamond_dag(calls, right_depth=15.0)
    rep2 = evaluate_dag_parallel(dag2, cache=cache, max_workers=4)
    assert rep2.cache_hits == 2
    assert rep2.cache_misses == 2
    assert rep2.hit_rate == pytest.approx(0.5)
    assert set(calls) == {"RightBoss", "Union"}
    assert rep2.results["Union"].value == pytest.approx(40.0 * 23.0)


def test_cycle_detection_and_cancellation() -> None:
    def _const_one(_d):
        return 1

    cyclic = [
        DagNode("A", "op", ("B",), {}, _const_one),
        DagNode("B", "op", ("A",), {}, _const_one),
    ]
    with pytest.raises(ValueError, match="Cycle"):
        topological_levels(cyclic)

    tok = CancellationToken()
    tok.cancel()
    calls: List[str] = []
    with pytest.raises(RebuildCancelledError):
        evaluate_dag_parallel(_make_diamond_dag(calls), cancel_token=tok)
    assert calls == []
