"""Tests for kenforma.ai.bench_v23 (115-task Autonomous Engineering Benchmark v23)."""

from __future__ import annotations

from pathlib import Path

from kenforma.ai.bench_v23 import run_autonomous_bench_v23


def test_autonomous_bench_v23_all_115_tasks_pass(tmp_path: Path) -> None:
    suite = run_autonomous_bench_v23(tmp_path / "bench_v23_ws")
    assert suite.total_count == 115
    failed = [(t.task_id, t.summary) for t in suite.tasks if not t.passed]
    assert failed == [], f"Failed benchmark v23 tasks: {failed}"
    assert suite.passed_count == 115
    assert suite.all_passed is True
    assert suite.pass_rate_pct == 100.0

    payload = suite.to_dict()
    assert payload["total_count"] == 115
    assert payload["passed_count"] == 115
    assert payload["all_passed"] is True
    assert len(payload["tasks"]) == 115
    assert payload["tasks"][-5]["task_id"] == "111_mcp_v30_jsonrpc_suite"
    assert payload["tasks"][-1]["task_id"] == "115_kernel_config_watertight_dim_assoc_hash"
