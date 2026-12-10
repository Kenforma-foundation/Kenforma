"""Tests for MCP Server v26 tools (Sprint 110 Track 2, 152 -> 158 tools)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from kenforma.mcp.server import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v26 import TOOLS_V26_NAMES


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


def test_tools_list_includes_all_158_tools(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    resp = srv.handle_request({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
    tools = resp['result']['tools']
    assert len(tools) == 194
    assert len(TOOL_NAMES) == 194
    names = {t['name'] for t in tools}
    assert names == set(TOOL_NAMES)
    for n in TOOLS_V26_NAMES:
        assert n in names


def test_mcp_boundary_surface_coons(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_boundary_surface_coons',
        {'span_u_mm': 100.0, 'span_v_mm': 80.0, 'crown_height_mm': 16.0, 'd2_continuity': 'G2'},
    )
    assert res['surface_area_mm2'] > 8000.0
    assert res['max_z_mm'] > 12.0


def test_mcp_heightmap_and_patch_fit(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    hm = _call_tool(srv, 'kenforma_heightmap_mesh_patch', {'mode': 'heightmap', 'pattern': 'knurl'})
    assert hm['peak_to_valley_mm'] > 0.3

    pts = [[float(x), float(y), 1.0 + 0.2 * x - 0.1 * y] for x in range(3) for y in range(3)]
    fit = _call_tool(srv, 'kenforma_heightmap_mesh_patch', {'mode': 'patch_fit', 'points_xyz': pts})
    assert fit['classified_surface'] == 'plane'
    assert fit['rms_error_mm'] < 1e-9


def test_mcp_gpu_lod_streaming(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_gpu_lod_streaming',
        {
            'centers': [[0.0, 0.0, 10.0], [0.0, 0.0, 500.0]],
            'radii': [5.0, 5.0],
            'camera_pos': [0.0, 0.0, 0.0],
        },
    )
    assert res['total_instances'] == 2
    assert res['lod_levels'][0] <= res['lod_levels'][1]


def test_mcp_gpu_bvh_ray_pick(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_gpu_bvh_ray_pick',
        {
            'aabb_min': [[-1.0, -1.0, 4.0], [-1.0, -1.0, 14.0]],
            'aabb_max': [[1.0, 1.0, 6.0], [1.0, 1.0, 16.0]],
            'ray_origin': [0.0, 0.0, 0.0],
            'ray_dir': [0.0, 0.0, 1.0],
        },
    )
    assert res['hit'] is True
    assert res['instance_id'] == 0
    assert abs(res['t_enter'] - 4.0) < 1e-6


def test_mcp_block_pcg_solve(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_block_pcg_solve',
        {
            'n': 3,
            'rows': [0, 1, 2, 0, 1],
            'cols': [0, 1, 2, 1, 0],
            'vals': [4.0, 4.0, 4.0, -1.0, -1.0],
            'rhs': [3.0, 3.0, 4.0],
            'preconditioner': 'block_jacobi',
            'block_size': 3,
        },
    )
    assert res['converged'] is True
    assert res['relative_residual'] < 1e-6


def test_mcp_live_cad_loop_eval(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(srv, 'kenforma_live_cad_loop_eval', {'part_name': 'GimbalBracket'})
    assert res['all_passed'] is True
    assert res['n_turns'] >= 3
    assert len(res['canonical_sha256']) == 64


def test_mcp_v26_zero_occ_and_sketch_import_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.mcp.server import TOOL_NAMES\n'
        'from kenforma.mcp.tools_v26 import TOOLS_V26_NAMES\n'
        'assert len(TOOL_NAMES) == 194\n'
        'assert len(TOOLS_V26_NAMES) == 6\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
