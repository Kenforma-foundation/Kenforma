"""Tests for kenforma.mcp.bench_v12 (60-task autonomous engineering benchmark v12)."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

from kenforma.mcp.bench_v12 import (
    BenchV12SuiteResult,
    BenchV12TaskResult,
    run_autonomous_bench_v12,
)


def test_autonomous_bench_v12_passes_all_60_tasks(tmp_path: Path) -> None:
    suite = run_autonomous_bench_v12(tmp_path / 'bench_v12_ws')
    assert isinstance(suite, BenchV12SuiteResult)
    assert suite.total_count == 60
    failed = [t.task_id for t in suite.tasks if not t.passed]
    assert suite.passed_count == 60, f'Failed tasks: {failed}'
    assert suite.pass_rate_pct == 100.0
    assert suite.all_passed is True
    assert all(isinstance(t, BenchV12TaskResult) for t in suite.tasks)
    assert len({t.task_id for t in suite.tasks}) == 60

    payload = json.loads(json.dumps(suite.to_dict()))
    assert payload['passed_count'] == 60
    assert payload['total_count'] == 60
    assert payload['pass_rate_pct'] == 100.0
    assert payload['all_passed'] is True
    assert len(payload['tasks']) == 60


def test_bench_v12_zero_occ_qt_opengl_llm_import_hygiene() -> None:
    code = (
        'import sys; '
        'import kenforma.mcp.bench_v12 as m; '
        'bad = [k for k in sys.modules if k.startswith(('
        '"OCC", "PyQt", "OpenGL", "openai", "anthropic", "google.generativeai"'
        '))]; '
        'assert not bad, f"Unexpected heavy/LLM imports: {bad}"; '
        'assert hasattr(m, "run_autonomous_bench_v12")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
