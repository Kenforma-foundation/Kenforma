"""Tests for AI-Native Closed-Loop Autonomous Engineering Benchmark v3 (16 Tasks)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

from kenforma.mcp.bench_v3 import (
    BenchV3SuiteResult,
    BenchV3TaskResult,
    run_autonomous_bench_v3,
)


def test_import_hygiene_zero_occ_qt_opengl_llm() -> None:
    """Importing kenforma.mcp.bench_v3 pulls ZERO OCC/PyQt6/OpenGL/LLM packages."""
    code = (
        'import sys\n'
        'import kenforma.mcp.bench_v3 as m\n'
        'bad = [k for k in sys.modules if k.startswith(('
        '"OCC", "PyQt6", "OpenGL", "openai", "anthropic", "google.genai"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
        'assert hasattr(m, "run_autonomous_bench_v3")\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_autonomous_bench_v3_all_16_tasks_pass_and_json_roundtrip(tmp_path: Path) -> None:
    """All 16 multi-discipline closed-loop engineering tasks pass (100.0%)."""
    res = run_autonomous_bench_v3(tmp_path / 'bench_v3_ws')
    assert isinstance(res, BenchV3SuiteResult)
    assert res.total_count == 16
    failed = [t.task_id for t in res.tasks if not t.passed]
    assert res.passed_count == 16, f'Failed tasks: {failed}'
    assert res.all_passed is True
    assert res.pass_rate_pct == 100.0
    assert all(isinstance(t, BenchV3TaskResult) for t in res.tasks)

    # JSON roundtrip
    payload = json.dumps(res.to_dict())
    parsed = json.loads(payload)
    assert parsed['passed_count'] == 16
    assert parsed['total_count'] == 16
    assert parsed['all_passed'] is True
    assert len(parsed['tasks']) == 16
