"""Tests for MCP Server v32 tools (Sprint 140 Track 2, 188 -> 194 tools)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from kenforma.mcp.server import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v32 import TOOLS_V32_NAMES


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


def test_tools_list_includes_all_194_tools(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    resp = srv.handle_request({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
    tools = resp['result']['tools']
    assert len(tools) == 206
    assert len(TOOL_NAMES) == 206
    names = {t['name'] for t in tools}
    assert names == set(TOOL_NAMES)
    for n in TOOLS_V32_NAMES:
        assert n in names


def test_mcp_lofted_transition_dev(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(srv, 'kenforma_lofted_transition_dev', {'base_width_mm': 120.0, 'top_diameter_mm': 60.0})
    assert res['total_bend_count'] == 19
    assert res['area_conservation_err_pct'] < 1e-3


def test_mcp_hole_bend_table_svg(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_hole_bend_table_svg',
        {
            'holes': [{'x_mm': 20, 'y_mm': 15, 'diameter_mm': 6.5}],
            'bends': [{'direction': 'UP', 'angle_deg': 90.0, 'inner_radius_mm': 2.0, 'bend_length_mm': 80.0}],
        },
    )
    assert res['hole_tags'] == ['A1']
    assert res['bend_tags'] == ['B1']
    assert res['svg_bytes'] > 400


def test_mcp_dxf_cam_export(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_dxf_cam_export',
        {
            'outer_points_mm': [[0, 0], [100, 0], [100, 60], [0, 60]],
            'inner_circles': [{'x_mm': 50, 'y_mm': 30, 'diameter_mm': 10}],
            'bend_lines': [{'x1_mm': 0, 'y1_mm': 40, 'x2_mm': 100, 'y2_mm': 40, 'direction': 'UP'}],
            'etch_notes': [{'text': 'PN-140', 'x_mm': 10, 'y_mm': 10}],
        },
    )
    assert res['acad_version'] == 'AC1027'
    assert res['insunits'] == 4
    assert res['has_required_layers'] is True
    assert res['pierce_count'] == 2


def test_mcp_constraint_graph_decomp(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_constraint_graph_decomp',
        {
            'entities': [
                {'entity_id': 'P0', 'grounded': True},
                {'entity_id': 'P1'},
                {'entity_id': 'P2'},
            ],
            'constraints': [
                {'constraint_id': 'C1', 'entity_a': 'P0', 'entity_b': 'P1'},
                {'constraint_id': 'C2', 'entity_a': 'P1', 'entity_b': 'P2'},
                {'constraint_id': 'C3', 'entity_a': 'P2', 'entity_b': 'P0'},
            ],
        },
    )
    assert res['n_entities'] == 3
    assert res['n_constraints'] == 3


def test_mcp_delta_state_patch(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_delta_state_patch',
        {
            'old_state': {'part': 'Brk', 'depth': 10.0},
            'new_state': {'part': 'Brk', 'depth': 14.0, 'fillet': 2.0},
        },
    )
    assert res['n_ops'] == 2
    assert res['forward_match'] is True
    assert res['undo_exact'] is True


def test_mcp_req_to_cad_synthesize(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_req_to_cad_synthesize',
        {'part_name': 'MCPBracket140', 'load_n': 1500.0, 'span_mm': 90.0, 'min_safety_factor': 2.0},
    )
    assert res['runner_success'] is True
    assert res['all_gates_passed'] is True
    assert res['safety_factor'] >= 2.0


def test_mcp_v32_zero_occ_and_sketch_import_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.mcp.server import TOOL_NAMES\n'
        'from kenforma.mcp.tools_v32 import TOOLS_V32_NAMES\n'
        'assert len(TOOL_NAMES) == 206\n'
        'assert len(TOOLS_V32_NAMES) == 6\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
