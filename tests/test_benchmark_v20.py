"""Tests for Autonomous Engineering Benchmark v20 (100/100 Milestone!)."""

from __future__ import annotations

import json
import subprocess
import sys

from kenforma.ai.bench_v20 import run_autonomous_bench_v20


def test_autonomous_bench_v20_runs_100_of_100_and_serializes(tmp_path) -> None:
    res = run_autonomous_bench_v20(tmp_path)
    assert res.total_count == 100
    assert res.passed_count == 100, [t.task_id for t in res.tasks if not t.passed]
    assert res.pass_rate_pct == 100.0
    assert res.all_passed is True

    ids = [t.task_id for t in res.tasks]
    assert len(ids) == len(set(ids)) == 100
    assert ids[-5:] == [
        '96_mcp_v27_jsonrpc_suite',
        '97_line3_coupled_helpers_and_hero_v9_turbofan',
        '98_line4_perf_suite_v4_all_7_pillars',
        '99_line4_async_simd_meshlet_quant_broadphase_hlr',
        '100_multi_agent_cad_session_replay_determinism',
    ]

    payload = json.dumps(res.to_dict())
    decoded = json.loads(payload)
    assert decoded['passed_count'] == 100
    assert decoded['total_count'] == 100
    assert decoded['all_passed'] is True


def test_bench_v20_zero_occ_pyqt_opengl_import_hygiene() -> None:
    code = (
        "import sys; import kenforma.ai.bench_v20 as m; "
        "banned = ('OCC', 'PyQt6', 'OpenGL', 'anthropic', 'openai'); "
        "hits = [k for k in sys.modules if any(k == b or k.startswith(b + '.') for b in banned)]; "
        "assert not hits, hits; "
        "assert hasattr(m, 'run_autonomous_bench_v20')"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
