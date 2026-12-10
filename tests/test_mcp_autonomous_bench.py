"""Tests for the 7-stage autonomous AI CAD closed-loop benchmark via kenforma mcp."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.ai import (
    DEFAULT_AUTONOMOUS_TASKS,
    AutonomousBenchReport,
    AutonomousTaskResult,
    run_autonomous_benchmark,
    run_autonomous_task,
)


def test_autonomous_benchmark_plain_tier_with_fault_injection_and_itar_gate():
    report = run_autonomous_benchmark(DEFAULT_AUTONOMOUS_TASKS[:2], allow_occ=False)
    assert isinstance(report, AutonomousBenchReport)
    assert report.allow_occ is False
    assert report.n_tasks == 2
    assert report.n_passed == 2
    assert report.pass_rate == pytest.approx(1.0)
    for res in report.results:
        assert isinstance(res, AutonomousTaskResult)
        assert res.passed is True
        assert len(res.stages) == 7
        by_stage = {s.stage: s for s in res.stages}
        assert by_stage['2_check_and_repair'].passed is True
        assert 'rollback=True' in by_stage['2_check_and_repair'].detail
        assert by_stage['7_pmi_and_itar_gate'].passed is True

    payload = json.loads(json.dumps(report.to_dict()))
    assert payload['n_passed'] == 2
    md = report.to_markdown()
    assert '| `filleted_bracket` | PASS |' in md


@pytest.mark.occ
def test_autonomous_benchmark_full_7_stage_occ_suite():
    report = run_autonomous_benchmark(DEFAULT_AUTONOMOUS_TASKS, allow_occ=True)
    assert report.allow_occ is True
    assert report.n_tasks == 5
    assert report.n_passed == 5, report.to_dict()
    assert report.pass_rate == pytest.approx(1.0)
    for res in report.results:
        assert res.passed is True
        assert all(not s.skipped for s in res.stages)
        assert res.volume_mm3 is not None and res.volume_mm3 > 0.0
        assert res.volume_rel_error is not None and res.volume_rel_error <= 0.02
    md = report.to_markdown()
    assert '5/5 (100.0%)' in md


def test_zero_occ_llm_http_qt_imports_in_fresh_subprocess():
    code = (
        'import sys\n'
        'from kenforma.ai import DEFAULT_AUTONOMOUS_TASKS, AutonomousBenchReport, '
        'run_autonomous_benchmark, run_autonomous_task\n'
        'forbidden = ("OCC", "PyQt6", "httpx", "requests", "openai", "anthropic", "google.genai")\n'
        'bad = [m for m in sys.modules if any(m == f or m.startswith(f + ".") for f in forbidden)]\n'
        'assert not bad, f"forbidden imports loaded: {bad}"\n'
        'assert len(DEFAULT_AUTONOMOUS_TASKS) == 5\n'
        'print("ZERO_OCC_LLM_HTTP_QT_OK")\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=True)
    assert 'ZERO_OCC_LLM_HTTP_QT_OK' in proc.stdout
