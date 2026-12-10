"""Unit tests for Performance Engineering v7 regression suite."""

from __future__ import annotations

import pytest

from kenforma.analysis.perf_suite_v7 import run_perf_suite_v7


def test_perf_suite_v7_ci_fast_runs_all_7_entries() -> None:
    report = run_perf_suite_v7(profile="ci_fast")
    assert report.profile == "ci_fast"
    assert report.all_passed is True
    assert len(report.entries) == 7
    names = [e.name for e in report.entries]
    assert names == [
        "morton_radix_sorter",
        "simd_aabb_sweeper",
        "async_artifact_writer",
        "rle_voxel_codec",
        "warmstart_basis_cache",
        "parallel_sheet_renderer",
        "memory_budget_guard",
    ]
    for entry in report.entries:
        assert entry.passed is True
        assert entry.elapsed_ms >= 0.0


def test_perf_suite_v7_invalid_profile_raises() -> None:
    with pytest.raises(ValueError):
        run_perf_suite_v7(profile="bogus")
