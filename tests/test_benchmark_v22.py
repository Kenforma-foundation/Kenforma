"""Tests for kenforma.ai.bench_v22 (110-task Autonomous Engineering Benchmark v22)."""

from __future__ import annotations

from pathlib import Path

from kenforma.ai.bench_v22 import run_autonomous_bench_v22


def test_autonomous_bench_v22_all_110_tasks_pass(tmp_path: Path) -> None:
    suite = run_autonomous_bench_v22(tmp_path / "bench_v22_ws")
    assert suite.total_count == 110
    failed = [(t.task_id, t.summary) for t in suite.tasks if not t.passed]
    assert failed == [], f"Failed benchmark v22 tasks: {failed}"
    assert suite.passed_count == 110
    assert suite.all_passed is True
    assert suite.pass_rate_pct == 100.0

    payload = suite.to_dict()
    assert payload["total_count"] == 110
    assert payload["passed_count"] == 110
    assert payload["all_passed"] is True
    assert len(payload["tasks"]) == 110
    assert payload["tasks"][-5]["task_id"] == "106_mcp_v29_jsonrpc_suite"
    assert payload["tasks"][-1]["task_id"] == "110_ai_design_optimizer_closed_loop"
