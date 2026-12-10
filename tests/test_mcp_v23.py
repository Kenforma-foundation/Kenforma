"""Tests for MCP Server v23 tools (Sprint 99 Track 1, 134 -> 140 tools)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from kenforma.mcp.server import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v23 import TOOLS_V23_NAMES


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


def test_tools_list_includes_all_140_tools(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    resp = srv.handle_request({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
    tools = resp['result']['tools']
    assert len(tools) == 194
    assert len(TOOL_NAMES) == 194
    names = {t['name'] for t in tools}
    assert names == set(TOOL_NAMES)
    for n in TOOLS_V23_NAMES:
        assert n in names


def test_mcp_sm_unfold_fold_roundtrip(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_sm_unfold_fold_roundtrip',
        {
            'flat_cuts': [
                {'cut_id': 'C1', 'u_min_mm': 60.0, 'u_max_mm': 76.0, 'v_min_mm': 25.0, 'v_max_mm': 55.0},
            ],
        },
    )
    assert res['n_cuts_crossing_bend'] == 1
    assert res['area_conservation_error_mm2'] < 1e-9
    assert res['preserved_face_count'] >= 7


def test_mcp_sketch_shaded_contours(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    segs = [
        [[0.0, 0.0], [100.0, 0.0]],
        [[100.0, 0.0], [100.0, 60.0]],
        [[100.0, 60.0], [0.0, 60.0]],
        [[0.0, 60.0], [0.0, 0.0]],
    ]
    res = _call_tool(
        srv,
        'kenforma_sketch_shaded_contours',
        {'segments_mm': segs, 'pick_xy_mm': [50.0, 30.0]},
    )
    assert res['n_contours'] == 1
    assert abs(res['total_area_mm2'] - 6000.0) < 1e-6
    assert res['picked_contour_id'] is not None


def test_mcp_boolean_healing_plan(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(srv, 'kenforma_boolean_healing_plan', {'unify_same_domain': True})
    assert res['n_fuzzy_steps'] == 4
    assert res['unify_same_domain'] is True


def test_mcp_geom_engine_bridge(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_geom_engine_bridge',
        {'volume_mm3': 200_000.0, 'surface_area_mm2': 28_000.0, 'mass_kg': 0.54},
    )
    assert res['lca_cradle_to_gate_kgco2e'] > 0.0
    assert res['erp_bom_cost_usd'] > 0.0
    assert res['fair_total_chars'] >= 1


def test_mcp_sparse_lm_sketch_solve(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_sparse_lm_sketch_solve',
        {
            'initial_positions': [[0.1, -0.1], [9.5, 0.3]],
            'constraints': [
                {'kind': 'fix_x', 'p1': 0, 'value': 0.0},
                {'kind': 'fix_y', 'p1': 0, 'value': 0.0},
                {'kind': 'horizontal', 'p1': 0, 'p2': 1},
                {'kind': 'distance', 'p1': 0, 'p2': 1, 'value': 10.0},
            ],
        },
    )
    assert res['converged'] is True
    assert res['max_error'] < 1e-6


def test_mcp_parallel_hlr_schedule(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    verts = [
        [0.0, 0.0, 0.0],
        [10.0, 0.0, 0.0],
        [0.0, 10.0, 0.0],
        [0.0, 0.0, 10.0],
    ]
    tris = [[0, 2, 1], [0, 1, 3], [1, 2, 3], [2, 0, 3]]
    res = _call_tool(
        srv,
        'kenforma_parallel_hlr_schedule',
        {'vertices': verts, 'triangles': tris, 'max_workers': 2},
    )
    assert res['n_views'] == 3
    assert res['total_edges'] >= 6


def test_mcp_v23_zero_occ_and_sketch_import_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.mcp.server import TOOL_NAMES\n'
        'from kenforma.mcp.tools_v23 import TOOLS_V23_NAMES\n'
        'assert len(TOOL_NAMES) == 194\n'
        'assert len(TOOLS_V23_NAMES) == 6\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
