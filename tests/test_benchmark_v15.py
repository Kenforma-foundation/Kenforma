"""Tests for Autonomous Engineering Benchmark v15 (75/75 closed-loop tasks)."""

from __future__ import annotations

import json
import subprocess
import sys

from kenforma.ai.bench_v15 import run_autonomous_bench_v15


def test_autonomous_bench_v15_runs_75_of_75_and_serializes(tmp_path) -> None:
    res = run_autonomous_bench_v15(tmp_path)
    assert res.total_count == 75
    assert res.passed_count == 75, [t.task_id for t in res.tasks if not t.passed]
    assert res.pass_rate_pct == 100.0
    assert res.all_passed is True

    ids = [t.task_id for t in res.tasks]
    assert len(ids) == len(set(ids)) == 75
    assert ids[-5:] == [
        '71_mcp_v22_jsonrpc_suite',
        '72_sm_swept_cross_rip_vents',
        '73_sm_multibody_band_unfold_parasolid',
        '74_routing_wizard_cpoints_assembly',
        '75_sketch_segments_dcel_nosolve_g3_conic',
    ]

    payload = json.dumps(res.to_dict())
    decoded = json.loads(payload)
    assert decoded['passed_count'] == 75
    assert decoded['total_count'] == 75
    assert decoded['all_passed'] is True


def test_bench_v15_zero_occ_pyqt_opengl_import_hygiene() -> None:
    code = (
        "import sys; import kenforma.ai.bench_v15 as m; "
        "banned = ('OCC', 'PyQt6', 'OpenGL', 'anthropic', 'openai'); "
        "hits = [k for k in sys.modules if any(k == b or k.startswith(b + '.') for b in banned)]; "
        "assert not hits, hits; "
        "assert hasattr(m, 'run_autonomous_bench_v15')"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
