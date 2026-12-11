"""Tests for MCP Server v31 tools (Sprint 139 Track 1, 182 -> 188 tools)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from kenforma.mcp.server import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v31 import TOOLS_V31_NAMES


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


def test_tools_list_includes_all_188_tools(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    resp = srv.handle_request({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
    tools = resp['result']['tools']
    assert len(tools) == 206
    assert len(TOOL_NAMES) == 206
    names = {t['name'] for t in tools}
    assert names == set(TOOL_NAMES)
    for n in TOOLS_V31_NAMES:
        assert n in names


def test_mcp_nurbs_blend_fillet(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(srv, 'kenforma_nurbs_blend_fillet', {'continuity': 'G2', 'r_start_mm': 3.0, 'r_end_mm': 8.0})
    assert res['continuity'] == 'G2'
    assert res['surface_area_mm2'] > 200.0
    assert res['max_g2_curvature_ratio_err'] < 1e-5


def test_mcp_exploded_step_plan(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_exploded_step_plan',
        {
            'parts': [
                {'part_id': 'BASE', 'name': 'Body', 'aabb_min_mm': [0, 0, 0], 'aabb_max_mm': [60, 60, 20], 'is_base': True},
                {'part_id': 'CAP', 'name': 'Cover', 'aabb_min_mm': [0, 0, 20], 'aabb_max_mm': [60, 60, 30]},
                {'part_id': 'B1', 'name': 'Bolt', 'aabb_min_mm': [10, 10, 30], 'aabb_max_mm': [18, 18, 40], 'is_fastener': True},
            ],
        },
    )
    assert res['collision_free'] is True
    assert res['assembly_order'] == ['BASE', 'CAP', 'B1']


def test_mcp_flexible_hose_solve(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_flexible_hose_solve',
        {'start_mm': [0, 0, 100], 'end_mm': [300, 0, 100], 'hose_length_mm': 315.0, 'min_bend_radius_mm': 48.0},
    )
    assert res['bend_radius_ok'] is True
    assert res['length_error_pct'] < 0.05


def test_mcp_usd_scene_export(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_usd_scene_export',
        {
            'materials': [{'name': 'Ti64'}],
            'prototypes': [{'proto_id': 'P1', 'points_mm': [[0, 0, 0], [10, 0, 0], [0, 10, 0]], 'face_vertex_counts': [3], 'face_vertex_indices': [0, 1, 2], 'material_name': 'Ti64'}],
            'nodes': [{'name': 'Inst1', 'prototype_id': 'P1'}, {'name': 'Inst2', 'translation_mm': [20, 0, 0], 'prototype_id': 'P1'}],
        },
    )
    assert res['usd_version'] == '1.0'
    assert res['instance_count'] == 2


def test_mcp_supplier_rfq_package(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_supplier_rfq_package',
        {'part_number': 'KF-PUMP-139', 'volume_mm3': 45000.0, 'surface_area_mm2': 18000.0, 'bbox_dims_mm': [80, 60, 25]},
    )
    assert res['part_number'] == 'KF-PUMP-139'
    assert res['buy_to_fly_ratio'] >= 1.0
    assert res['unit_price_qty1_usd'] > 0.0


def test_mcp_sparse_octree_sdf(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(srv, 'kenforma_sparse_octree_sdf', {'primitive': 'sphere', 'radius_mm': 20.0, 'max_depth': 5})
    assert res['grid_res'] == 32
    assert res['memory_reduction_ratio'] > 2.0


def test_mcp_v31_zero_occ_and_sketch_import_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.mcp.server import TOOL_NAMES\n'
        'from kenforma.mcp.tools_v31 import TOOLS_V31_NAMES\n'
        'assert len(TOOL_NAMES) == 206\n'
        'assert len(TOOLS_V31_NAMES) == 6\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
