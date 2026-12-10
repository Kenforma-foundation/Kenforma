"""Tests for Autonomous Engineering Benchmark v16 (80/80 closed-loop tasks)."""

from __future__ import annotations

import json
import subprocess
import sys

from kenforma.ai.bench_v16 import run_autonomous_bench_v16


def test_autonomous_bench_v16_runs_80_of_80_and_serializes(tmp_path) -> None:
    res = run_autonomous_bench_v16(tmp_path)
    assert res.total_count == 80
    assert res.passed_count == 80, [t.task_id for t in res.tasks if not t.passed]
    assert res.pass_rate_pct == 100.0
    assert res.all_passed is True

    ids = [t.task_id for t in res.tasks]
    assert len(ids) == len(set(ids)) == 80
    assert ids[-5:] == [
        '76_mcp_v23_jsonrpc_suite',
        '77_track_b_kernel_tnp_multibody_pmi',
        '78_track_c_perf_suite_v2_all_pillars',
        '79_track_c_subdag_tess_hiz_hlr_chain',
        '80_canonical_engine_registry_audit',
    ]

    payload = json.dumps(res.to_dict())
    decoded = json.loads(payload)
    assert decoded['passed_count'] == 80
    assert decoded['total_count'] == 80
    assert decoded['all_passed'] is True


def test_bench_v16_zero_occ_pyqt_opengl_import_hygiene() -> None:
    code = (
        "import sys; import kenforma.ai.bench_v16 as m; "
        "banned = ('OCC', 'PyQt6', 'OpenGL', 'anthropic', 'openai'); "
        "hits = [k for k in sys.modules if any(k == b or k.startswith(b + '.') for b in banned)]; "
        "assert not hits, hits; "
        "assert hasattr(m, 'run_autonomous_bench_v16')"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
