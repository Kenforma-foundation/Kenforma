"""Tests for MCP Server v34 tools (Sprint 150 Track 2, 200 -> 206 tools!)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from kenforma.mcp.server import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v34 import TOOLS_V34_NAMES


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


def test_tools_list_includes_all_206_tools(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    resp = srv.handle_request({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
    tools = resp['result']['tools']
    assert len(tools) == 209
    assert len(TOOL_NAMES) == 209
    names = {t['name'] for t in tools}
    assert names == set(TOOL_NAMES)
    for n in TOOLS_V34_NAMES:
        assert n in names


def test_mcp_progressive_strip_plan(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_progressive_strip_plan',
        {
            'ops': [
                {'op_id': 'P1', 'station_index': 1, 'kind': 'pilot', 'cut_perimeter_mm': 30.0},
                {'op_id': 'P2', 'station_index': 2, 'kind': 'pierce', 'cut_perimeter_mm': 60.0},
                {'op_id': 'P3', 'station_index': 3, 'kind': 'cutoff', 'cut_perimeter_mm': 60.0},
            ],
        },
    )
    assert res['n_stations'] == 3
    assert res['has_pilot_station'] is True
    assert res['total_tonnage_kn'] > 10.0


def test_mcp_bom_balloon_place(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_bom_balloon_place',
        {
            'mode': 'radial',
            'anchors': [
                {'item_no': 1, 'part_number': 'BODY', 'quantity': 1, 'anchor_xy_mm': [50, 50]},
                {'item_no': 2, 'part_number': 'BOLT', 'quantity': 4, 'anchor_xy_mm': [52, 51]},
            ],
        },
    )
    assert res['overlap_free'] is True
    assert res['total_part_qty'] == 5


def test_mcp_mesh_repair_pipeline(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_mesh_repair_pipeline',
        {
            'vertices': [[0, 0, 0], [10, 0, 0], [0, 10, 0], [0, 0, 10], [0, 0, 10.00001]],
            'triangles': [[0, 2, 1], [0, 1, 4], [2, 1, 3], [0, 0, 1]],
        },
    )
    assert res['welded_vertex_count'] == 1
    assert res['holes_filled'] == 1
    assert res['is_watertight'] is True


def test_mcp_family_table_generate(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_family_table_generate',
        {
            'base_part_number': 'KF-BLK',
            'geometry_kind': 'box',
            'rows': [
                {'code': 'S', 'length_mm': 20, 'width_mm': 20, 'height_mm': 10},
                {'code': 'L', 'length_mm': 40, 'width_mm': 20, 'height_mm': 10},
            ],
        },
    )
    assert res['n_members'] == 2
    assert res['max_mass_kg'] > res['min_mass_kg']


def test_mcp_rle_voxel_compress(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(srv, 'kenforma_rle_voxel_compress', {'grid_size': 20, 'quant_step': 0.05})
    assert res['compression_ratio'] > 2.0
    assert res['max_quant_error'] <= 0.06


def test_mcp_trade_study_run(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(srv, 'kenforma_trade_study_run', {'applied_load_n': 2000.0, 'span_mm': 100.0})
    assert res['n_options'] == 16
    assert res['n_pareto_front'] >= 1
    assert res['recommended_id'] is not None


def test_mcp_v34_zero_occ_and_sketch_import_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.mcp.server import TOOL_NAMES\n'
        'from kenforma.mcp.tools_v34 import TOOLS_V34_NAMES\n'
        'assert len(TOOL_NAMES) == 209\n'
        'assert len(TOOLS_V34_NAMES) == 6\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
