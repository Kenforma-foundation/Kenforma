"""Unit tests for deterministic tracemalloc peak-memory budget monitor & leak detector."""

from __future__ import annotations

import pytest

from kenforma.analysis.memory_budget_guard import run_memory_budget_guard


def test_memory_budget_guard_passes_on_clean_rebuild_loop() -> None:
    def _clean_rebuild(i: int) -> int:
        data = [i + k for k in range(512)]
        return sum(data)

    report = run_memory_budget_guard(
        _clean_rebuild,
        iterations=10,
        warmup=3,
        budget_bytes=8 * 1024 * 1024,
        max_slope_bytes_per_iter=2048.0,
    )
    assert report.passed is True
    assert report.within_budget is True
    assert report.leak_detected is False
    assert len(report.samples) == 10


def test_memory_budget_guard_detects_monotonic_leak_and_budget_overrun() -> None:
    leaked_sink: list[bytearray] = []

    def _leaky_rebuild(_i: int) -> None:
        leaked_sink.append(bytearray(32 * 1024))

    report = run_memory_budget_guard(
        _leaky_rebuild,
        iterations=8,
        warmup=1,
        budget_bytes=64 * 1024,
        max_slope_bytes_per_iter=4096.0,
    )
    assert report.leak_detected is True
    assert report.within_budget is False
    assert report.passed is False
    assert report.slope_bytes_per_iter > 16_000.0
    leaked_sink.clear()


def test_memory_budget_guard_validation() -> None:
    with pytest.raises(ValueError):
        run_memory_budget_guard(lambda i: i, iterations=1)
    with pytest.raises(ValueError):
        run_memory_budget_guard(lambda i: i, budget_bytes=0)
