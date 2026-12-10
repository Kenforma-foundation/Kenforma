"""Tests for kenforma.ai.bench_v24 (120-task Autonomous Engineering Benchmark v24)."""

from __future__ import annotations

from pathlib import Path

from kenforma.ai.bench_v24 import run_autonomous_bench_v24


def test_autonomous_bench_v24_all_120_tasks_pass(tmp_path: Path) -> None:
    suite = run_autonomous_bench_v24(tmp_path / "bench_v24_ws")
    assert suite.total_count == 120
    failed = [(t.task_id, t.summary) for t in suite.tasks if not t.passed]
    assert failed == [], f"Failed benchmark v24 tasks: {failed}"
    assert suite.passed_count == 120
    assert suite.all_passed is True
    assert suite.pass_rate_pct == 100.0

    payload = suite.to_dict()
    assert payload["total_count"] == 120
    assert payload["passed_count"] == 120
    assert payload["all_passed"] is True
    assert len(payload["tasks"]) == 120
    assert payload["tasks"][-5]["task_id"] == "116_mcp_v31_jsonrpc_suite"
    assert payload["tasks"][-1]["task_id"] == "120_ai_req_to_cad_synthesizer_closed_loop"
