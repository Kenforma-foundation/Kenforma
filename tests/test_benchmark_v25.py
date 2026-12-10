"""Tests for kenforma.ai.bench_v25 (125-task Autonomous Engineering Benchmark v25)."""

from __future__ import annotations

from pathlib import Path

from kenforma.ai.bench_v25 import run_autonomous_bench_v25


def test_autonomous_bench_v25_all_125_tasks_pass(tmp_path: Path) -> None:
    suite = run_autonomous_bench_v25(tmp_path / "bench_v25_ws")
    assert suite.total_count == 125
    failed = [(t.task_id, t.summary) for t in suite.tasks if not t.passed]
    assert failed == [], f"Failed benchmark v25 tasks: {failed}"
    assert suite.passed_count == 125
    assert suite.all_passed is True
    assert suite.pass_rate_pct == 100.0

    payload = suite.to_dict()
    assert payload["total_count"] == 125
    assert payload["passed_count"] == 125
    assert payload["all_passed"] is True
    assert len(payload["tasks"]) == 125
    assert payload["tasks"][-5]["task_id"] == "121_mcp_v32_jsonrpc_suite"
    assert payload["tasks"][-1]["task_id"] == "125_kernel_tol_chain_view_clip_unit_audit_fuzzer"
