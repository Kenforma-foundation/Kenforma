"""Tests for Performance Regression Benchmark Suite v5 (Sprints 121-128 Track C)."""

from __future__ import annotations

import json
import pytest

from kenforma.analysis.perf_suite_v5 import format_perf_suite_v5_json, run_perf_suite_v5


def test_perf_suite_v5_ci_fast_runs_all_7_engines() -> None:
    report = run_perf_suite_v5(profile="ci_fast")
    assert report.profile == "ci_fast"
    assert report.all_passed is True
    assert len(report.entries) == 7
    assert [e.name for e in report.entries] == [
        "two_phase_occlusion",
        "parallel_csg_tree",
        "cluster_memo_cache",
        "ray_triangle_simd",
        "step_fast_tokenizer",
        "pipeline_profiler",
        "adaptive_tess_budget",
    ]
    for e in report.entries:
        assert e.passed is True
        assert e.elapsed_ms >= 0.0

    md = report.to_markdown()
    assert "# Kenforma Performance Suite v5 (ci_fast)" in md
    parsed = json.loads(format_perf_suite_v5_json(report))
    assert parsed["schema"] == "kenforma.perf_suite.v5"
    assert parsed["all_passed"] is True


def test_perf_suite_v5_invalid_profile_raises() -> None:
    with pytest.raises(ValueError, match="Unsupported profile"):
        run_perf_suite_v5(profile="bad")
