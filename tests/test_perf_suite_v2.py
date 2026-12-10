"""Tests for Performance Regression Benchmark Suite v2 (Sprints 91-98 Track C)."""

from __future__ import annotations

import json
import pytest

from kenforma.analysis.perf_suite_v2 import (
    format_perf_suite_json,
    run_perf_suite_v2,
)


def test_perf_suite_v2_ci_fast_runs_all_5_pillars() -> None:
    report = run_perf_suite_v2(profile="ci_fast")
    assert report.profile == "ci_fast"
    assert report.all_passed is True
    assert len(report.entries) == 5
    names = [e.name for e in report.entries]
    assert names == [
        "gpu_hiz_mdi_cull",
        "sparse_sketch_lm",
        "sparse_se3_mates",
        "incremental_tess_cache",
        "parallel_hlr_views",
    ]
    for entry in report.entries:
        assert entry.passed is True
        assert entry.elapsed_ms >= 0.0

    md = report.to_markdown()
    assert "# Kenforma Performance Suite v2 (ci_fast)" in md
    assert "incremental_tess_cache" in md

    parsed = json.loads(format_perf_suite_json(report))
    assert parsed["schema"] == "kenforma.perf_suite.v2"
    assert parsed["all_passed"] is True
    assert len(parsed["entries"]) == 5


def test_perf_suite_v2_invalid_profile_raises() -> None:
    with pytest.raises(ValueError, match="Unsupported profile"):
        run_perf_suite_v2(profile="bogus")
