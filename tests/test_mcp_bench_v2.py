"""Tests for AI-Native Closed-Loop Autonomous Engineering Benchmark v2 (10 tasks)."""

from __future__ import annotations

import json
import subprocess
import sys

from kenforma.mcp.bench_v2 import BenchSuiteResult, BenchTaskResult, run_autonomous_bench_v2


def test_autonomous_bench_v2_passes_all_10_tasks(tmp_path):
    res = run_autonomous_bench_v2(tmp_path)
    assert isinstance(res, BenchSuiteResult)
    assert res.total_count == 10
    assert res.passed_count == 10, [t.to_dict() for t in res.tasks if not t.passed]
    assert res.pass_rate_pct == 100.0
    assert res.all_passed is True
    assert all(isinstance(t, BenchTaskResult) for t in res.tasks)

    # Deterministic JSON roundtrip
    payload = res.to_dict()
    encoded = json.dumps(payload, sort_keys=True)
    decoded = json.loads(encoded)
    assert decoded['passed_count'] == 10
    assert decoded['total_count'] == 10
    assert len(decoded['tasks']) == 10


def test_zero_occ_qt_llm_import_probe():
    code = (
        'import sys\n'
        'from kenforma.mcp.bench_v2 import BenchTaskResult, BenchSuiteResult, run_autonomous_bench_v2\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL", "openai", "anthropic", "httpx"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout
