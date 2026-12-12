"""End-to-end stdio JSON-RPC 2.0 tests for Sprint 17 Track 3 MCP v3 manufacturing tools.

Covers:
- ``tools/list`` exposing all 19 MCP tools (including ``kenforma_mold_draft_audit``,
  ``kenforma_generate_cam_toolpath``, and ``kenforma_closed_loop_dfm_to_cam``)
- End-to-end stdio ``serve_stdio()`` execution of all 3 tools with ``allow_occ=False``
- ``WorkspaceJailError`` & ``ITARRefusedError`` refusals on ``kenforma_closed_loop_dfm_to_cam``
- Fresh-subprocess zero-OCC / zero-PyQt6 / zero-OpenGL import probe
"""

from __future__ import annotations

import io
import json
import math
import subprocess
import sys

import pytest

from kenforma.mcp import TOOL_NAMES, KenformaMCPServer


def _stdio_rpc(server: KenformaMCPServer, requests: list[dict]) -> list[dict]:
    stdin = io.StringIO('\n'.join(json.dumps(r) for r in requests) + '\n')
    stdout = io.StringIO()
    assert server.serve_stdio(stdin=stdin, stdout=stdout) == 0
    return [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]


def _payload(reply: dict) -> dict:
    return json.loads(reply['result']['content'][0]['text'])


def test_mcp_mfg_tools_zero_occ_subprocess_probe():
    code = (
        'import sys\n'
        'class _BlockHeavy:\n'
        '    def find_spec(self, name, path=None, target=None):\n'
        '        for p in ("OCC", "PyQt6", "OpenGL"):\n'
        '            if name == p or name.startswith(p + "."):\n'
        '                raise ImportError(f"{p} blocked")\n'
        'sys.meta_path.insert(0, _BlockHeavy())\n'
        'from kenforma.mcp import KenformaMCPServer, TOOL_NAMES\n'
        'from kenforma.mcp.mfg_tools import MFG_TOOL_NAMES\n'
        'assert len(TOOL_NAMES) == 209\n'
        'for name in MFG_TOOL_NAMES:\n'
        '    assert name in TOOL_NAMES\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_mcp_mold_draft_audit_over_stdio(tmp_path):
    server = KenformaMCPServer(workspace=tmp_path, allow_occ=False)
    a = math.radians(3.0)
    ca, sa = math.cos(a), math.sin(a)
    replies = _stdio_rpc(
        server,
        [
            {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}},
            {
                'jsonrpc': '2.0',
                'id': 2,
                'method': 'tools/call',
                'params': {
                    'name': 'kenforma_mold_draft_audit',
                    'arguments': {
                        'pull_direction': [0.0, 0.0, 1.0],
                        'min_draft_deg': 1.0,
                        'faces': [
                            {'face_id': 'top', 'normals': [0.0, 0.0, 1.0], 'area_mm2': 100.0},
                            {'face_id': 'wall_pos', 'normals': [ca, 0.0, sa], 'area_mm2': 50.0},
                            {'face_id': 'bottom', 'normals': [0.0, 0.0, -1.0], 'area_mm2': 100.0},
                        ],
                        'edges': [
                            {
                                'edge_id': 'e0',
                                'face_a': 'wall_pos',
                                'face_b': 'bottom',
                                'start_mm': [0.0, 0.0, 0.0],
                                'end_mm': [10.0, 0.0, 0.0],
                            },
                        ],
                        'split': {
                            'bounds_min_mm': [0.0, 0.0, 0.0],
                            'bounds_max_mm': [40.0, 30.0, 20.0],
                            'parting_z_mm': 0.0,
                            'core_margin_mm': 15.0,
                            'cavity_margin_mm': 15.0,
                        },
                    },
                },
            },
        ],
    )
    tool_names = {t['name'] for t in replies[0]['result']['tools']}
    assert len(tool_names) == 209
    assert set(TOOL_NAMES) == tool_names

    p = _payload(replies[1])
    assert p['ok'] is True
    assert p['has_undercuts'] is True
    assert 'wall_pos' in p['draft']['positive_face_ids']
    assert 'bottom' in p['draft']['negative_face_ids']
    assert 'parting_line' in p and len(p['parting_line']['parting_edge_ids']) == 1
    assert 'tooling_split' in p and p['tooling_split']['core_block']['volume_mm3'] > 0.0


@pytest.mark.parametrize(
    ('op_kind', 'geom'),
    [
        ('facing', {'stock_x_mm': 50.0, 'stock_y_mm': 30.0, 'top_z_mm': 2.0, 'target_z_mm': 0.0}),
        (
            'contour',
            {
                'polygon_xy_mm': [[0.0, 0.0], [40.0, 0.0], [40.0, 30.0], [0.0, 30.0]],
                'top_z_mm': 0.0,
                'target_z_mm': -4.0,
                'side': 'outside',
            },
        ),
        (
            'pocket',
            {
                'rect_min_xy_mm': [5.0, 5.0],
                'rect_max_xy_mm': [35.0, 25.0],
                'top_z_mm': 0.0,
                'target_z_mm': -3.0,
            },
        ),
    ],
)
def test_mcp_generate_cam_toolpath_over_stdio(tmp_path, op_kind, geom):
    server = KenformaMCPServer(workspace=tmp_path, allow_occ=False)
    replies = _stdio_rpc(
        server,
        [
            {
                'jsonrpc': '2.0',
                'id': 1,
                'method': 'tools/call',
                'params': {
                    'name': 'kenforma_generate_cam_toolpath',
                    'arguments': {
                        'operation': op_kind,
                        'geometry': geom,
                        'tool': {'tool_type': 'flat', 'diameter_mm': 6.0, 'flute_length_mm': 20.0, 'flutes': 3},
                        'params': {
                            'spindle_rpm': 10000.0,
                            'feed_rate_mm_min': 800.0,
                            'plunge_rate_mm_min': 250.0,
                            'stepdown_mm': 2.0,
                            'stepover_ratio': 0.5,
                            'clearance_z_mm': 5.0,
                        },
                        'units': 'mm',
                    },
                },
            },
        ],
    )
    p = _payload(replies[0])
    assert p['ok'] is True
    assert p['operation'] == op_kind
    assert p['gouge_free'] is True
    assert p['cycle_time_s'] > 0.0
    assert p['n_moves'] > 0
    assert 'G21' in p['gcode'] and 'M30' in p['gcode']


def test_mcp_closed_loop_dfm_to_cam_jail_and_itar(tmp_path):
    part_file = tmp_path / 'bracket.kenforma'
    part_file.write_text(
        '# Classification: UNCONTROLLED\n'
        'from kenforma.color import ColorRegistry\n'
        'from kenforma.part import Material, Part\n'
        'from kenforma.units import UnitSystem, mm\n'
        'part = Part(name="bracket", units=UnitSystem("mm", "degree"), material=Material.aluminum(), registry=ColorRegistry())\n'
        '@part.sketch(part.XY_plane)\n'
        'def s(sk):\n'
        '    sk.polyline([(0*mm, 0*mm), (60*mm, 0*mm), (60*mm, 40*mm), (0*mm, 40*mm)], name="o")\n'
        '    return sk\n'
        'part.extrude(s, depth=12*mm, name="Pad")\n',
        encoding='utf-8',
    )
    itar_file = tmp_path / 'itar_part.kenforma'
    itar_file.write_text(
        '# Classification: ITAR\n'
        'from kenforma.color import ColorRegistry\n'
        'from kenforma.part import Material, Part\n'
        'from kenforma.units import UnitSystem, mm\n'
        'part = Part(name="itar_part", units=UnitSystem("mm", "degree"), material=Material.aluminum(), registry=ColorRegistry())\n'
        '@part.sketch(part.XY_plane)\n'
        'def s(sk):\n'
        '    sk.polyline([(0*mm, 0*mm), (20*mm, 0*mm), (20*mm, 20*mm), (0*mm, 20*mm)], name="o")\n'
        '    return sk\n'
        'part.extrude(s, depth=10*mm, name="Pad")\n',
        encoding='utf-8',
    )

    server = KenformaMCPServer(workspace=tmp_path, allow_occ=False)
    replies = _stdio_rpc(
        server,
        [
            {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': 'kenforma_closed_loop_dfm_to_cam', 'arguments': {'path': 'bracket.kenforma'}}},
            {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call', 'params': {'name': 'kenforma_closed_loop_dfm_to_cam', 'arguments': {'path': '../escape.kenforma'}}},
            {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'kenforma_closed_loop_dfm_to_cam', 'arguments': {'path': 'itar_part.kenforma'}}},
        ],
    )

    p_ok = _payload(replies[0])
    assert p_ok['ok'] is True
    assert p_ok['dfm_passed'] is True
    assert p_ok['cam_ready'] is True
    assert p_ok['gouge_free'] is True
    assert p_ok['total_cycle_time_s'] > 0.0
    assert 'G21' in p_ok['gcode_preview']

    p_jail = _payload(replies[1])
    assert p_jail['ok'] is False and p_jail['error_type'] == 'WorkspaceJailError'

    p_itar = _payload(replies[2])
    assert p_itar['ok'] is False and p_itar['error_type'] == 'ITARRefusedError'
