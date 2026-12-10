"""Tests for Performance Regression Benchmark Suite v4 (Sprints 111-118 Track C)."""

from __future__ import annotations

import json
import pytest

from kenforma.analysis.perf_suite_v4 import format_perf_suite_v4_json, run_perf_suite_v4


def test_perf_suite_v4_ci_fast_runs_all_7_engines() -> None:
    report = run_perf_suite_v4(profile="ci_fast")
    assert report.profile == "ci_fast"
    assert report.all_passed is True
    assert len(report.entries) == 7
    assert [e.name for e in report.entries] == [
        "meshlet_cluster_cull",
        "vectorized_sketch_batch",
        "async_rebuild_queue",
        "mesh_quantizer",
        "spatial_hash_broadphase",
        "hlr_visibility_cache",
        "step_stream_index",
    ]
    for e in report.entries:
        assert e.passed is True
        assert e.elapsed_ms >= 0.0

    md = report.to_markdown()
    assert "# Kenforma Performance Suite v4 (ci_fast)" in md
    parsed = json.loads(format_perf_suite_v4_json(report))
    assert parsed["schema"] == "kenforma.perf_suite.v4"
    assert parsed["all_passed"] is True


def test_perf_suite_v4_invalid_profile_raises() -> None:
    with pytest.raises(ValueError, match="Unsupported profile"):
        run_perf_suite_v4(profile="nope")
