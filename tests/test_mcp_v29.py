"""Tests for MCP Server v29 tools (Sprint 129 Track 1, 170 -> 176 tools)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from kenforma.mcp.server import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v29 import TOOLS_V29_NAMES


def _call_tool(srv: KenformaMCPServer, name: str, arguments: dict) -> dict:
    resp = srv.handle_request({
        'jsonrpc': '2.0',
        'id': 1,
        'method': 'tools/call',
        'params': {'name': name, 'arguments': arguments},
    })
    assert 'result' in resp, resp
    assert not resp['result'].get('isError'), resp
    return json.loads(resp['result']['content'][0]['text'])


def test_tools_list_includes_all_176_tools(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    resp = srv.handle_request({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
    tools = resp['result']['tools']
    assert len(tools) == 194
    assert len(TOOL_NAMES) == 194
    names = {t['name'] for t in tools}
    assert names == set(TOOL_NAMES)
    for n in TOOLS_V29_NAMES:
        assert n in names


def test_mcp_subd_to_nurbs(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(srv, 'kenforma_subd_to_nurbs', {'shape': 'box', 'levels': 2, 'crease_sharpness': 2.0})
    assert res['quad_count'] == 96
    assert len(res['sha256']) == 64


def test_mcp_gear_train_synthesize(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_gear_train_synthesize',
        {'target_ratio': 12.0, 'input_torque_nm': 35.0, 'kind': 'spur'},
    )
    assert res['n_stages'] == 2
    assert res['ratio_error_pct'] < 2.5
    assert res['min_safety_bending'] >= 1.8


def test_mcp_datum_scheme_validate(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_datum_scheme_validate',
        {
            'primary': {'label': 'A', 'kind': 'plane', 'normal_or_axis': [0, 0, 1]},
            'secondary': {'label': 'B', 'kind': 'plane', 'normal_or_axis': [0, 1, 0]},
            'tertiary': {'label': 'C', 'kind': 'plane', 'normal_or_axis': [1, 0, 0]},
        },
    )
    assert res['drf_code'] == '|A|B|C|'
    assert res['total_dof_locked'] == 6
    assert res['is_fully_constrained'] is True
    assert res['is_overconstrained'] is False


def test_mcp_mate_graph_analyze(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_mate_graph_analyze',
        {
            'bodies': [
                {'body_id': 'base', 'grounded': True},
                {'body_id': 'crank', 'grounded': False},
            ],
            'mates': [
                {'mate_id': 'm1', 'body_a': 'base', 'body_b': 'crank', 'mate_type': 'revolute'},
            ],
        },
    )
    assert res['n_bodies'] == 2
    assert res['grubler_mobility'] == 1
    assert res['is_overconstrained'] is False


def test_mcp_digital_thread_ledger(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_digital_thread_ledger',
        {
            'part_id': 'KF-ROTOR-01',
            'revision': 'B',
            'artifacts': [
                {'stage': 'source_kenforma', 'artifact_id': 'src', 'payload': {'lines': 42}},
                {'stage': 'brep_solid', 'artifact_id': 'brep', 'payload': {'faces': 18}},
            ],
        },
    )
    assert res['artifact_count'] == 2
    assert len(res['merkle_root_hex']) == 64
    assert res['first_proof_verified'] is True


def test_mcp_pipeline_profile(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_pipeline_profile',
        {
            'stages': [
                {'name': 'sketch_solve', 'duration_us': 120.0},
                {'name': 'brep_boolean', 'duration_us': 450.0},
            ],
        },
    )
    assert res['n_stages'] == 2
    assert res['total_us'] == 570.0
    assert res['trace_event_count'] == 2


def test_mcp_v29_zero_occ_and_sketch_import_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.mcp.server import TOOL_NAMES\n'
        'from kenforma.mcp.tools_v29 import TOOLS_V29_NAMES\n'
        'assert len(TOOL_NAMES) == 194\n'
        'assert len(TOOLS_V29_NAMES) == 6\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
