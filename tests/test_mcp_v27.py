"""Tests for MCP Server v27 tools (Sprint 119 Track 1, 158 -> 164 tools)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from kenforma.mcp.server import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v27 import TOOLS_V27_NAMES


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


def test_tools_list_includes_all_164_tools(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    resp = srv.handle_request({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
    tools = resp['result']['tools']
    assert len(tools) == 200
    assert len(TOOL_NAMES) == 200
    names = {t['name'] for t in tools}
    assert names == set(TOOL_NAMES)
    for n in TOOLS_V27_NAMES:
        assert n in names


def test_mcp_nurbs_class_a_eval(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(srv, 'kenforma_nurbs_class_a_eval', {'mode': 'surface', 'crown_mm': 12.0})
    assert res['surface_area_mm2'] > 2000.0
    assert res['zebra_continuity_score'] > 0.0


def test_mcp_pid_pipe_autoroute(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_pid_pipe_autoroute',
        {
            'runs': [{'line_id': 'L1', 'start_xyz_mm': [0, 0, 0], 'end_xyz_mm': [400, 0, 0]}],
            'obstacles': [{'obstacle_id': 'O1', 'min_xyz_mm': [150, -50, -50], 'max_xyz_mm': [250, 50, 50]}],
        },
    )
    assert res['all_clear'] is True
    assert res['total_elbows'] >= 2


def test_mcp_multibody_dynamics_sim(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_multibody_dynamics_sim',
        {
            'bodies': [{'body_id': 'Bob', 'mass_kg': 2.0, 'pos_xy_m': [0.5, 0.0]}],
            'joints': [{'joint_id': 'J1', 'body_a': 0, 'body_b': -1, 'length_m': 0.5}],
            'dt_s': 0.002,
            'n_steps': 50,
        },
    )
    assert res['n_steps'] == 50
    assert res['peak_joint_reaction_n'] > 5.0


def test_mcp_param_equations_eval(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_param_equations_eval',
        {
            'equations': [
                {'name': 'W', 'expression': '100'},
                {'name': 'H', 'expression': 'W * 0.5 + 10'},
            ],
            'overrides': {'W': 120.0},
        },
    )
    assert res['values']['W'] == 120.0
    assert res['values']['H'] == 70.0


def test_mcp_sketch_conflict_explain(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_sketch_conflict_explain',
        {
            'jacobian': [[1.0, 0.0], [1.0, 0.0]],
            'residuals': [0.0, 2.0],
            'constraint_ids': ['C_len_10', 'C_len_12'],
        },
    )
    assert res['n_conflicting_clusters'] == 1
    assert len(res['recommended_removals']) >= 1


def test_mcp_gpu_meshlet_cull(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_gpu_meshlet_cull',
        {
            'vertices': [[0, 0, 0], [10, 0, 0], [10, 10, 0], [0, 10, 0]],
            'indices': [[0, 1, 2], [0, 2, 3]],
            'camera_pos': [5.0, 5.0, 120.0],
        },
    )
    assert res['total_meshlets'] >= 1
    assert res['visible_triangles'] >= 1


def test_mcp_v27_zero_occ_and_sketch_import_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.mcp.server import TOOL_NAMES\n'
        'from kenforma.mcp.tools_v27 import TOOLS_V27_NAMES\n'
        'assert len(TOOL_NAMES) == 200\n'
        'assert len(TOOLS_V27_NAMES) == 6\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
