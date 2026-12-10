"""Tests for Autonomous Engineering Benchmark v14 (70/70 closed-loop tasks)."""

from __future__ import annotations

import json
import subprocess
import sys

from kenforma.ai.bench_v14 import run_autonomous_bench_v14


def test_autonomous_bench_v14_runs_70_of_70_and_serializes(tmp_path) -> None:
    res = run_autonomous_bench_v14(tmp_path)
    assert res.total_count == 70
    assert res.passed_count == 70, [t.task_id for t in res.tasks if not t.passed]
    assert res.pass_rate_pct == 100.0
    assert res.all_passed is True

    ids = [t.task_id for t in res.tasks]
    assert len(ids) == len(set(ids)) == 70
    assert ids[-5:] == [
        '66_mcp_v21_jsonrpc_suite',
        '67_propulsion_ebm_edm_gdt_hero_v7',
        '68_composite_flutter_smc_hexapod_cam',
        '69_cleanroom_erp_bom_lca_fair',
        '70_export_v13_design_review_signoff_pack',
    ]

    payload = json.dumps(res.to_dict())
    decoded = json.loads(payload)
    assert decoded['passed_count'] == 70
    assert decoded['total_count'] == 70
    assert decoded['all_passed'] is True


def test_bench_v14_zero_occ_pyqt_opengl_import_hygiene() -> None:
    code = (
        "import sys; import kenforma.ai.bench_v14 as m; "
        "banned = ('OCC', 'PyQt6', 'OpenGL', 'anthropic', 'openai'); "
        "hits = [k for k in sys.modules if any(k == b or k.startswith(b + '.') for b in banned)]; "
        "assert not hits, hits; "
        "assert hasattr(m, 'run_autonomous_bench_v14')"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
