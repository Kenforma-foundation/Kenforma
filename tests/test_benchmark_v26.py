"""Tests for kenforma.ai.bench_v26 (130-task Autonomous Engineering Benchmark v26)."""

from __future__ import annotations

from pathlib import Path

from kenforma.ai.bench_v26 import run_autonomous_bench_v26


def test_autonomous_bench_v26_all_130_tasks_pass(tmp_path: Path) -> None:
    suite = run_autonomous_bench_v26(tmp_path / "bench_v26_ws")
    assert suite.total_count == 130
    failed = [(t.task_id, t.summary) for t in suite.tasks if not t.passed]
    assert failed == [], f"Failed benchmark v26 tasks: {failed}"
    assert suite.passed_count == 130
    assert suite.all_passed is True
    assert suite.pass_rate_pct == 100.0

    payload = suite.to_dict()
    assert payload["total_count"] == 130
    assert payload["passed_count"] == 130
    assert payload["all_passed"] is True
    assert len(payload["tasks"]) == 130
    assert payload["tasks"][-5]["task_id"] == "126_mcp_v33_jsonrpc_200_tool_milestone"
    assert payload["tasks"][-1]["task_id"] == "130_ai_trade_study_matrix_runner"
