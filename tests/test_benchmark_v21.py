"""Tests for kenforma.ai.bench_v21 (105-task Autonomous Engineering Benchmark v21)."""

from __future__ import annotations

from pathlib import Path

from kenforma.ai.bench_v21 import run_autonomous_bench_v21


def test_autonomous_bench_v21_all_105_tasks_pass(tmp_path: Path) -> None:
    suite = run_autonomous_bench_v21(tmp_path / "bench_v21_ws")
    assert suite.total_count == 105
    failed = [(t.task_id, t.summary) for t in suite.tasks if not t.passed]
    assert failed == [], f"Failed benchmark v21 tasks: {failed}"
    assert suite.passed_count == 105
    assert suite.all_passed is True
    assert suite.pass_rate_pct == 100.0

    payload = suite.to_dict()
    assert payload["total_count"] == 105
    assert payload["passed_count"] == 105
    assert payload["all_passed"] is True
    assert len(payload["tasks"]) == 105
    assert payload["tasks"][-5]["task_id"] == "101_mcp_v28_jsonrpc_suite"
    assert payload["tasks"][-1]["task_id"] == "105_kernel_mate_graph_solver_fillet_iges"
