"""Tests for MCP Server v33 tools (Sprint 149 Track 1, 194 -> 200 tools!)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from kenforma.mcp.server import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v33 import TOOLS_V33_NAMES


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


def test_tools_list_includes_all_200_tools(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    resp = srv.handle_request({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
    tools = resp['result']['tools']
    assert len(tools) == 209
    assert len(TOOL_NAMES) == 209
    names = {t['name'] for t in tools}
    assert names == set(TOOL_NAMES)
    for n in TOOLS_V33_NAMES:
        assert n in names


def test_mcp_nurbs_g2_patch_network(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(srv, 'kenforma_nurbs_g2_patch_network', {'n_patches_u': 2, 'n_patches_v': 2})
    assert res['patch_count'] == 4
    assert res['is_g2_compatible'] is True


def test_mcp_fourbar_linkage_synth(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(srv, 'kenforma_fourbar_linkage_synth', {'a_crank_mm': 25.0, 'b_coupler_mm': 85.0, 'c_rocker_mm': 65.0, 'd_ground_mm': 90.0})
    assert res['grashof_class'] == 'crank_rocker'
    assert res['transmission_angle_ok'] is True


def test_mcp_pipe_spool_isometric(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_pipe_spool_isometric',
        {
            'spool_id': 'SP-200',
            'design_pressure_bar': 30.0,
            'segments': [
                {'seg_id': 'P1', 'start_mm': [0, 0, 0], 'end_mm': [500, 0, 0]},
                {'seg_id': 'P2', 'start_mm': [500, 0, 0], 'end_mm': [500, 300, 0], 'is_field_weld': True},
            ],
        },
    )
    assert res['total_pipe_length_mm'] == 800.0
    assert res['hydrotest_pressure_bar'] == 45.0
    assert res['n_welds'] == 2


def test_mcp_unit_dimensional_audit(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res_clean = _call_tool(srv, 'kenforma_unit_dimensional_audit', {'source': 'part.extrude(sk, depth=10.0 * mm)\n'})
    assert res_clean['is_clean'] is True
    res_bad = _call_tool(srv, 'kenforma_unit_dimensional_audit', {'source': 'part.extrude(sk, depth=10.0)\n'})
    assert res_bad['is_clean'] is False
    assert res_bad['n_findings'] >= 1


def test_mcp_vdi2230_bolted_joint(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(srv, 'kenforma_vdi2230_bolted_joint', {'clamp_thickness_mm': 20.0, 'bolt_count': 6, 'external_axial_load_n': 10000.0})
    assert res['passed'] is True
    assert res['bolt_yield_sf'] > 1.0


def test_mcp_morton_radix_sort(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_morton_radix_sort',
        {'points': [[10, 10, 10], [0, 0, 0], [5, 2, 1], [1, 8, 9]]},
    )
    assert res['n_points'] == 4
    assert res['is_monotonic'] is True


def test_mcp_v33_zero_occ_and_sketch_import_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.mcp.server import TOOL_NAMES\n'
        'from kenforma.mcp.tools_v33 import TOOLS_V33_NAMES\n'
        'assert len(TOOL_NAMES) == 209\n'
        'assert len(TOOLS_V33_NAMES) == 6\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
