"""Tests for Performance Regression Benchmark Suite v3 (Sprints 101-108 Track C)."""

from __future__ import annotations

import json
import pytest

from kenforma.analysis.perf_suite_v3 import format_perf_suite_v3_json, run_perf_suite_v3


def test_perf_suite_v3_ci_fast_runs_all_7_engines() -> None:
    report = run_perf_suite_v3(profile="ci_fast")
    assert report.profile == "ci_fast"
    assert report.all_passed is True
    assert len(report.entries) == 7
    names = [e.name for e in report.entries]
    assert names == [
        "lod_streaming",
        "gpu_pick_bvh",
        "persistent_disk_cache",
        "parallel_tess_weld",
        "block_preconditioner_pcg",
        "sdf_live_preview",
        "mesh_memory_arena",
    ]
    for e in report.entries:
        assert e.passed is True
        assert e.elapsed_ms >= 0.0

    md = report.to_markdown()
    assert "# Kenforma Performance Suite v3 (ci_fast)" in md
    assert "mesh_memory_arena" in md

    parsed = json.loads(format_perf_suite_v3_json(report))
    assert parsed["schema"] == "kenforma.perf_suite.v3"
    assert parsed["all_passed"] is True
    assert len(parsed["entries"]) == 7


def test_perf_suite_v3_invalid_profile_raises() -> None:
    with pytest.raises(ValueError, match="Unsupported profile"):
        run_perf_suite_v3(profile="invalid")
