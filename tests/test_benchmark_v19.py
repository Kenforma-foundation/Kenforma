"""Tests for Autonomous Engineering Benchmark v19 (95/95 closed-loop tasks)."""

from __future__ import annotations

import json
import subprocess
import sys

from kenforma.ai.bench_v19 import run_autonomous_bench_v19


def test_autonomous_bench_v19_runs_95_of_95_and_serializes(tmp_path) -> None:
    res = run_autonomous_bench_v19(tmp_path)
    assert res.total_count == 95
    assert res.passed_count == 95, [t.task_id for t in res.tasks if not t.passed]
    assert res.pass_rate_pct == 100.0
    assert res.all_passed is True

    ids = [t.task_id for t in res.tasks]
    assert len(ids) == len(set(ids)) == 95
    assert ids[-5:] == [
        '91_mcp_v26_jsonrpc_suite',
        '92_line1_nurbs_mold_weldment_section',
        '93_line1_harness_pid_dynamics_ap242',
        '94_line2_eval_planners_and_tnp_binding_v2',
        '95_line2_param_equations_conflict_and_diff',
    ]

    payload = json.dumps(res.to_dict())
    decoded = json.loads(payload)
    assert decoded['passed_count'] == 95
    assert decoded['total_count'] == 95
    assert decoded['all_passed'] is True


def test_bench_v19_zero_occ_pyqt_opengl_import_hygiene() -> None:
    code = (
        "import sys; import kenforma.ai.bench_v19 as m; "
        "banned = ('OCC', 'PyQt6', 'OpenGL', 'anthropic', 'openai'); "
        "hits = [k for k in sys.modules if any(k == b or k.startswith(b + '.') for b in banned)]; "
        "assert not hits, hits; "
        "assert hasattr(m, 'run_autonomous_bench_v19')"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
