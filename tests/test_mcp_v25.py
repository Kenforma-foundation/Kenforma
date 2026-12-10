"""Tests for MCP Server v25 tools (Sprint 109 Track 1, 146 -> 152 tools)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from kenforma.mcp.server import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v25 import TOOLS_V25_NAMES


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


def test_tools_list_includes_all_152_tools(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    resp = srv.handle_request({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
    tools = resp['result']['tools']
    assert len(tools) == 200
    assert len(TOOL_NAMES) == 200
    names = {t['name'] for t in tools}
    assert names == set(TOOL_NAMES)
    for n in TOOLS_V25_NAMES:
        assert n in names


def test_mcp_display_state_material(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_display_state_material',
        {
            'state_name': 'XRay',
            'body_overrides': {'Housing': {'rgba': [0.2, 0.5, 0.9, 0.4], 'display_mode': 'shaded'}},
            'query_body': 'Housing',
        },
    )
    assert res['active_state'] == 'XRay'
    assert abs(res['resolved_transparency'] - 0.6) < 1e-6
    assert res['gltf_material_count'] == 2


def test_mcp_freeze_ghost_audit(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_freeze_ghost_audit',
        {
            'old_faces': [
                {'face_id': 'Boss.top', 'centroid_mm': [0.0, 0.0, 30.0], 'normal': [0.0, 0.0, 1.0], 'area_mm2': 400.0},
            ],
            'new_faces': [
                {'face_id': 'BossV2.top', 'centroid_mm': [0.0, 0.0, 31.0], 'normal': [0.0, 0.0, 1.0], 'area_mm2': 405.0},
            ],
            'downstream_refs': {'Hole1': ['Boss.top']},
        },
    )
    assert res['n_ghosts'] == 1
    assert res['suggestions'][0]['best_candidate'] == 'BossV2.top'
    assert res['suggestions'][0]['best_score'] > 0.9


def test_mcp_rapid_sketch_3d_path(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(srv, 'kenforma_rapid_sketch_3d_path', {'mode': 'rapid_path'})
    assert res['n_segments'] == 3
    assert res['is_g1_continuous'] is True

    rel = _call_tool(
        srv,
        'kenforma_rapid_sketch_3d_path',
        {'mode': 'relation_3d', 'relation_kind': 'on_plane', 'points': [[10.0, 5.0, 0.0]]},
    )
    assert rel['satisfied'] is True


def test_mcp_part_feature_dag(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_part_feature_dag',
        {
            'features': [
                {'name': 'Base', 'kind': 'extrude'},
                {'name': 'Boss', 'kind': 'extrude', 'parents': ['Base']},
                {'name': 'Fillet', 'kind': 'fillet', 'parents': ['Boss']},
            ],
            'invalidate': 'Boss',
        },
    )
    assert res['rebuild_plan'] == ['Boss', 'Fillet']


def test_mcp_aidl_ir_compile(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_aidl_ir_compile',
        {
            'graph_id': 'plate_ir',
            'parameters': [{'name': 'W', 'value': 80.0}],
            'entities': [
                {'entity_id': 'p0', 'kind': 'point', 'coords': [0.0, 0.0]},
                {'entity_id': 'p1', 'kind': 'point', 'coords': [80.0, 0.0]},
            ],
            'constraints': [
                {'constraint_id': 'c1', 'kind': 'distance', 'entities': ['p0', 'p1'], 'target_param': 'W'},
                {'constraint_id': 'c2', 'kind': 'distance', 'entities': ['p1', 'p0'], 'target_param': 'W'},
            ],
        },
    )
    assert res['n_entities'] == 2
    assert res['duplicates_removed'] == 1
    assert len(res['canonical_sha256']) == 64


def test_mcp_sdf_live_preview(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_sdf_live_preview',
        {'primitive': 'csg_subtract', 'half_extent': 10.0, 'resolution': 12},
    )
    assert res['n_vertices'] > 50
    assert res['n_triangles'] > 50


def test_mcp_v25_zero_occ_and_sketch_import_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.mcp.server import TOOL_NAMES\n'
        'from kenforma.mcp.tools_v25 import TOOLS_V25_NAMES\n'
        'assert len(TOOL_NAMES) == 200\n'
        'assert len(TOOLS_V25_NAMES) == 6\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
