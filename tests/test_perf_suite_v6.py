"""Tests for Performance Regression Benchmark Suite v6 (Sprints 131-138 Track C)."""

from __future__ import annotations

import json
import pytest

from kenforma.analysis.perf_suite_v6 import format_perf_suite_v6_json, run_perf_suite_v6


def test_perf_suite_v6_ci_fast_runs_all_7_engines() -> None:
    report = run_perf_suite_v6(profile="ci_fast")
    assert report.profile == "ci_fast"
    assert report.all_passed is True
    assert len(report.entries) == 7
    assert [e.name for e in report.entries] == [
        "incremental_bvh_refit",
        "tiled_frustum_binner",
        "parallel_step_writer",
        "sparse_coo_assembler",
        "shape_object_pool",
        "sparse_octree_sdf",
        "delta_state_patcher",
    ]
    for e in report.entries:
        assert e.passed is True
        assert e.elapsed_ms >= 0.0

    md = report.to_markdown()
    assert "# Kenforma Performance Suite v6 (ci_fast)" in md
    parsed = json.loads(format_perf_suite_v6_json(report))
    assert parsed["schema"] == "kenforma.perf_suite.v6"
    assert parsed["all_passed"] is True


def test_perf_suite_v6_invalid_profile_raises() -> None:
    with pytest.raises(ValueError, match="Unsupported profile"):
        run_perf_suite_v6(profile="invalid")
