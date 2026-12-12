"""Tests for MCP Server v30 tools (Sprint 130 Track 2, 176 -> 182 tools)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from kenforma.mcp.server import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v30 import TOOLS_V30_NAMES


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


def test_tools_list_includes_all_182_tools(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    resp = srv.handle_request({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
    tools = resp['result']['tools']
    assert len(tools) == 209
    assert len(TOOL_NAMES) == 209
    names = {t['name'] for t in tools}
    assert names == set(TOOL_NAMES)
    for n in TOOLS_V30_NAMES:
        assert n in names


def test_mcp_forming_die_plan(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_forming_die_plan',
        {
            'thickness_mm': 1.5,
            'tools': [
                {'tool_id': 'L1', 'kind': 'louver', 'center_xy_mm': [50, 50], 'length_mm': 24, 'width_mm': 10, 'height_mm': 3.5},
            ],
        },
    )
    assert res['n_tools'] == 1
    assert res['dfm_passed'] is True
    assert res['total_tonnage_kn'] > 0.0


def test_mcp_harness_emc_audit(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_harness_emc_audit',
        {
            'routes': [
                {'wire_id': 'HV1', 'signal_class': 'power_hv', 'points_mm': [[0, 0, 0], [100, 0, 0]], 'shield_type': 'braid_95'},
                {'wire_id': 'AN1', 'signal_class': 'analog_sensitive', 'points_mm': [[0, 50, 0], [100, 50, 0]], 'shield_type': 'double_foil_braid', 'twist_turns_per_m': 25},
            ],
        },
    )
    assert res['wire_count'] == 2
    assert res['emc_passed'] is True


def test_mcp_gltf_pbr_export(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_gltf_pbr_export',
        {
            'materials': [{'name': 'Al6061'}],
            'meshes': [{'mesh_id': 'm1', 'vertices': [[0, 0, 0], [10, 0, 0], [0, 10, 0]], 'indices': [0, 1, 2], 'material_name': 'Al6061'}],
            'nodes': [{'node_id': 'n1', 'mesh_id': 'm1', 'explode_vector': [0, 0, 20]}],
        },
    )
    assert res['gltf_version'] == '2.0'
    assert res['animation_count'] == 1
    assert res['glb_byte_length'] > 100


def test_mcp_threemf_am_export(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_threemf_am_export',
        {
            'mesh_objects': [{'object_id': 1, 'name': 'Skin', 'vertices': [[0, 0, 0], [10, 0, 0], [0, 10, 0]], 'triangles': [[0, 1, 2]]}],
            'beam_lattices': [{'object_id': 2, 'name': 'Core', 'nodes': [[0, 0, 0], [5, 5, 5]], 'beams': [[0, 1, 0.5, 0.5]]}],
            'build_items': [{'object_id': 1}, {'object_id': 2}],
        },
    )
    assert res['object_count'] == 2
    assert res['has_beam_lattice'] is True
    assert res['total_beams'] == 1


def test_mcp_part_ir_roundtrip(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_part_ir_roundtrip',
        {
            'part_name': 'RotorHub',
            'features': [
                {'name': 'BasePad', 'kind': 'extrude', 'params': {'depth_mm': 12.0}},
                {'name': 'TopFillet', 'kind': 'fillet', 'params': {'radius_mm': 2.0}},
            ],
        },
    )
    assert res['n_features'] == 2
    assert res['roundtrip_identical'] is True
    assert len(res['sha256']) == 64


def test_mcp_design_optimize_loop(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_design_optimize_loop',
        {'part_id': 'KF-OPT-130', 'method': 'coordinate_search', 'max_iterations': 40},
    )
    assert res['feasible'] is True
    assert res['merkle_proof_verified'] is True
    assert res['optimal_mass_kg'] <= res['initial_mass_kg']


def test_mcp_v30_zero_occ_and_sketch_import_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.mcp.server import TOOL_NAMES\n'
        'from kenforma.mcp.tools_v30 import TOOLS_V30_NAMES\n'
        'assert len(TOOL_NAMES) == 209\n'
        'assert len(TOOLS_V30_NAMES) == 6\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
