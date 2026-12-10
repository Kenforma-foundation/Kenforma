"""Tests for MCP Server v24 tools (Sprint 100 Track 2, 140 -> 146 tools)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from kenforma.mcp.server import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v24 import TOOLS_V24_NAMES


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


def test_tools_list_includes_all_146_tools(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    resp = srv.handle_request({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
    tools = resp['result']['tools']
    assert len(tools) == 194
    assert len(TOOL_NAMES) == 194
    names = {t['name'] for t in tools}
    assert names == set(TOOL_NAMES)
    for n in TOOLS_V24_NAMES:
        assert n in names


def test_mcp_parasolid_xt_bridge(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_parasolid_xt_bridge',
        {
            'bodies': [
                {'name': 'Base', 'primitive': 'BOX', 'params_mm': [50.0, 40.0, 10.0]},
                {'name': 'Boss', 'primitive': 'CYLINDER', 'params_mm': [10.0, 20.0]},
            ],
        },
    )
    assert res['n_bodies'] == 2
    assert res['total_volume_mm3'] > 26_000.0
    assert res['xt_line_count'] >= 14


def test_mcp_route_assembly_bom(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_route_assembly_bom',
        {
            'assembly_name': 'CoolantLoop',
            'branches': [
                {
                    'branch_id': 'Main',
                    'waypoints_mm': [[0.0, 0.0, 0.0], [1000.0, 0.0, 0.0], [1000.0, 800.0, 0.0]],
                },
            ],
        },
    )
    assert res['branch_count'] == 1
    assert res['total_pipe_length_mm'] > 1700.0
    assert res['n_fittings'] >= 1
    assert res['clash_free'] is True


def test_mcp_intersect_cavity_spec(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_intersect_cavity_spec',
        {'enclosure_kind': 'box', 'outer_dims_mm': [100.0, 80.0, 60.0], 'wall_thickness_mm': 5.0},
    )
    assert res['cavity_volume_mm3'] == 90.0 * 70.0 * 50.0
    assert 0.5 < res['fill_fraction'] < 0.8


def test_mcp_gpu_hiz_mdi_cull(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_gpu_hiz_mdi_cull',
        {
            'centers': [[0.0, 0.0, 0.0], [0.2, 0.1, 0.0], [50.0, 50.0, 0.0]],
            'radii': [0.1, 0.1, 0.1],
            'mesh_ids': [0, 0, 1],
        },
    )
    assert res['total_instances'] == 3
    assert res['frustum_survivors'] == 2
    assert res['culled_frustum'] == 1
    assert res['n_mdi_commands'] == 1


def test_mcp_sparse_se3_mate_solve(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_sparse_se3_mate_solve',
        {
            'initial_translations': [[0.0, 0.0, 0.0], [9.4, 0.2, -0.1]],
            'mates': [
                {'kind': 'ground', 'body1': 0},
                {'kind': 'coincident_point', 'body1': 0, 'body2': 1, 'p1': [10.0, 0.0, 0.0], 'p2': [0.0, 0.0, 0.0]},
            ],
        },
    )
    assert res['converged'] is True
    assert res['max_error'] < 1e-5


def test_mcp_canonical_engine_registry(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    listed = _call_tool(srv, 'kenforma_canonical_engine_registry', {'action': 'list'})
    assert listed['count'] >= 10
    first_name = listed['canonical_names'][0]

    resolved = _call_tool(
        srv,
        'kenforma_canonical_engine_registry',
        {'action': 'resolve', 'name_or_alias': first_name},
    )
    assert resolved['canonical_name'] == first_name
    assert resolved['module_path'].startswith('kenforma.')


def test_mcp_v24_zero_occ_and_sketch_import_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.mcp.server import TOOL_NAMES\n'
        'from kenforma.mcp.tools_v24 import TOOLS_V24_NAMES\n'
        'assert len(TOOL_NAMES) == 194\n'
        'assert len(TOOLS_V24_NAMES) == 6\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
