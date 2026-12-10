"""Tests for Autonomous Engineering Benchmark v17 (85/85 closed-loop tasks)."""

from __future__ import annotations

import json
import subprocess
import sys

from kenforma.ai.bench_v17 import run_autonomous_bench_v17


def test_autonomous_bench_v17_runs_85_of_85_and_serializes(tmp_path) -> None:
    res = run_autonomous_bench_v17(tmp_path)
    assert res.total_count == 85
    assert res.passed_count == 85, [t.task_id for t in res.tasks if not t.passed]
    assert res.pass_rate_pct == 100.0
    assert res.all_passed is True

    ids = [t.task_id for t in res.tasks]
    assert len(ids) == len(set(ids)) == 85
    assert ids[-5:] == [
        '81_mcp_v24_jsonrpc_suite',
        '82_parity_boundary_wrap_pattern_surface',
        '83_parity_display_freeze_sketch3d',
        '84_kernel_eval_specs_tnp_invariants',
        '85_kernel_feature_dag_and_aidl_ir',
    ]

    payload = json.dumps(res.to_dict())
    decoded = json.loads(payload)
    assert decoded['passed_count'] == 85
    assert decoded['total_count'] == 85
    assert decoded['all_passed'] is True


def test_bench_v17_zero_occ_pyqt_opengl_import_hygiene() -> None:
    code = (
        "import sys; import kenforma.ai.bench_v17 as m; "
        "banned = ('OCC', 'PyQt6', 'OpenGL', 'anthropic', 'openai'); "
        "hits = [k for k in sys.modules if any(k == b or k.startswith(b + '.') for b in banned)]; "
        "assert not hits, hits; "
        "assert hasattr(m, 'run_autonomous_bench_v17')"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
