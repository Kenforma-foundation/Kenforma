"""Tests for Autonomous Engineering Benchmark v13 (65/65 closed-loop tasks)."""

from __future__ import annotations

import json
import subprocess
import sys

from kenforma.ai.bench_v13 import run_autonomous_bench_v13


def test_autonomous_bench_v13_runs_65_of_65_and_serializes(tmp_path) -> None:
    res = run_autonomous_bench_v13(tmp_path)
    assert res.total_count == 65
    assert res.passed_count == 65, [t.task_id for t in res.tasks if not t.passed]
    assert res.pass_rate_pct == 100.0
    assert res.all_passed is True

    ids = [t.task_id for t in res.tasks]
    assert len(ids) == len(set(ids)) == 65
    assert ids[-5:] == [
        '61_mcp_v20_jsonrpc_suite',
        '62_flange_rotor_datum_hydraulics',
        '63_swarf_hydroform_hot_runner',
        '64_busbar_weld_fmea_muffler',
        '65_s81_s84_occ_specs_zero_occ_hygiene',
    ]

    payload = json.dumps(res.to_dict())
    decoded = json.loads(payload)
    assert decoded['passed_count'] == 65
    assert decoded['total_count'] == 65
    assert decoded['all_passed'] is True


def test_bench_v13_zero_occ_pyqt_opengl_import_hygiene() -> None:
    code = (
        "import sys; import kenforma.ai.bench_v13 as m; "
        "banned = ('OCC', 'PyQt6', 'OpenGL', 'anthropic', 'openai'); "
        "hits = [k for k in sys.modules if any(k == b or k.startswith(b + '.') for b in banned)]; "
        "assert not hits, hits; "
        "assert hasattr(m, 'run_autonomous_bench_v13')"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
