"""Tests for Autonomous Engineering Benchmark v18 (90/90 closed-loop tasks)."""

from __future__ import annotations

import json
import subprocess
import sys

from kenforma.ai.bench_v18 import run_autonomous_bench_v18


def test_autonomous_bench_v18_runs_90_of_90_and_serializes(tmp_path) -> None:
    res = run_autonomous_bench_v18(tmp_path)
    assert res.total_count == 90
    assert res.passed_count == 90, [t.task_id for t in res.tasks if not t.passed]
    assert res.pass_rate_pct == 100.0
    assert res.all_passed is True

    ids = [t.task_id for t in res.tasks]
    assert len(ids) == len(set(ids)) == 90
    assert ids[-5:] == [
        '86_mcp_v25_jsonrpc_suite',
        '87_line3_coupled_helpers_and_hero_v8',
        '88_line4_perf_suite_v3_all_7_pillars',
        '89_line4_sdf_weld_arena_diskcache_lod_bvh_pcg',
        '90_live_cad_loop_4turn_agent_harness',
    ]

    payload = json.dumps(res.to_dict())
    decoded = json.loads(payload)
    assert decoded['passed_count'] == 90
    assert decoded['total_count'] == 90
    assert decoded['all_passed'] is True


def test_bench_v18_zero_occ_pyqt_opengl_import_hygiene() -> None:
    code = (
        "import sys; import kenforma.ai.bench_v18 as m; "
        "banned = ('OCC', 'PyQt6', 'OpenGL', 'anthropic', 'openai'); "
        "hits = [k for k in sys.modules if any(k == b or k.startswith(b + '.') for b in banned)]; "
        "assert not hits, hits; "
        "assert hasattr(m, 'run_autonomous_bench_v18')"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
