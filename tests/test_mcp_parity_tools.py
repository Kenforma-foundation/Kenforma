"""End-to-end stdio JSON-RPC 2.0 tests for Sprint 16 Track 3 MCP parity tools.

Covers:
- ``tools/list`` exposing ``kenforma_solve_sketch3d``,
  ``kenforma_run_motion_study``, and ``kenforma_dfm_audit``
- End-to-end stdio ``serve_stdio()`` execution of all 3 tools with ``allow_occ=False``
- ``WorkspaceJail`` escape refusal & ``allow_itar=False`` refusal on ``kenforma_dfm_audit``
- Fresh-subprocess zero-OCC pure-Python import & execution probe
"""

from __future__ import annotations

import io
import json
import subprocess
import sys

import pytest

from kenforma.mcp import TOOL_NAMES, KenformaMCPServer


def _stdio_rpc(server: KenformaMCPServer, requests: list[dict]) -> list[dict]:
    stdin = io.StringIO('\n'.join(json.dumps(r) for r in requests) + '\n')
    stdout = io.StringIO()
    assert server.serve_stdio(stdin=stdin, stdout=stdout) == 0
    return [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]


def _tool_payload(reply: dict) -> dict:
    return json.loads(reply['result']['content'][0]['text'])


def test_mcp_parity_tools_zero_occ_subprocess_probe():
    code = (
        'import sys\n'
        'class _BlockOCC:\n'
        '    def find_spec(self, name, path=None, target=None):\n'
        '        if name == "OCC" or name.startswith("OCC."):\n'
        '            raise ImportError("OCC blocked")\n'
        'sys.meta_path.insert(0, _BlockOCC())\n'
        'from kenforma.mcp import KenformaMCPServer, TOOL_NAMES\n'
        'from kenforma.mcp.parity_tools import PARITY_TOOL_NAMES\n'
        'for name in PARITY_TOOL_NAMES:\n'
        '    assert name in TOOL_NAMES\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_mcp_tools_list_and_solve_sketch3d_over_stdio(tmp_path):
    server = KenformaMCPServer(workspace=tmp_path, allow_occ=False)
    replies = _stdio_rpc(
        server,
        [
            {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}},
            {
                'jsonrpc': '2.0',
                'id': 2,
                'method': 'tools/call',
                'params': {
                    'name': 'kenforma_solve_sketch3d',
                    'arguments': {
                        'points': [
                            {'name': 'p0', 'xyz_mm': [0.0, 0.0, 0.0]},
                            {'name': 'p1', 'xyz_mm': [42.0, 3.0, -2.0]},
                        ],
                        'constraints': [
                            {'kind': 'fixed_3d', 'point': 'p0'},
                            {'kind': 'along_x', 'p1': 'p0', 'p2': 'p1'},
                            {'kind': 'distance_3d', 'p1': 'p0', 'p2': 'p1', 'distance_mm': 50.0},
                        ],
                    },
                },
            },
        ],
    )
    tool_names = {t['name'] for t in replies[0]['result']['tools']}
    assert set(TOOL_NAMES) == tool_names
    assert {'kenforma_solve_sketch3d', 'kenforma_run_motion_study', 'kenforma_dfm_audit'} <= tool_names

    p = _tool_payload(replies[1])
    assert p['ok'] is True
    assert p['converged'] is True
    assert p['status'] == 'fully_constrained'
    assert p['dof'] == 0
    assert p['residual_norm'] < 1e-8
    assert p['points_mm']['p1'][0] == pytest.approx(50.0, abs=1e-4)
    assert p['points_mm']['p1'][1] == pytest.approx(0.0, abs=1e-4)
    assert p['points_mm']['p1'][2] == pytest.approx(0.0, abs=1e-4)


def test_mcp_run_motion_study_over_stdio(tmp_path):
    server = KenformaMCPServer(workspace=tmp_path, allow_occ=False)
    replies = _stdio_rpc(
        server,
        [
            {
                'jsonrpc': '2.0',
                'id': 10,
                'method': 'tools/call',
                'params': {
                    'name': 'kenforma_run_motion_study',
                    'arguments': {
                        'components': [
                            {'name': 'piston', 'bbox_min_mm': [0, 0, 0], 'bbox_max_mm': [10, 10, 10]},
                            {'name': 'wall', 'bbox_min_mm': [30, 0, 0], 'bbox_max_mm': [40, 10, 10]},
                        ],
                        'drivers': [
                            {'instance': 'piston', 'kind': 'linear_velocity', 'velocity_mm_s': 20.0, 'axis': [1, 0, 0]},
                        ],
                        'duration_s': 2.0,
                        'dt_s': 0.05,
                    },
                },
            },
        ],
    )
    p = _tool_payload(replies[0])
    assert p['ok'] is True
    assert p['has_collision'] is True
    assert p['first_collision_time_s'] == pytest.approx(1.0, abs=0.06)
    assert p['min_clearance_mm'] < 0.0
    assert 'piston' in p['swept_envelopes_mm']
    assert len(p['sample_frames']) == 3


def test_mcp_dfm_audit_pass_issues_jail_and_itar_refusal(tmp_path):
    clean_part = tmp_path / 'clean_block.kenforma'
    clean_part.write_text(
        '# Classification: UNCONTROLLED\n'
        'from kenforma.color import ColorRegistry\n'
        'from kenforma.part import Material, Part\n'
        'from kenforma.units import UnitSystem, mm\n'
        'part = Part(name="clean", units=UnitSystem("mm", "degree"), material=Material.aluminum(), registry=ColorRegistry())\n'
        '@part.sketch(part.XY_plane)\n'
        'def s(sk):\n'
        '    sk.polyline([(0*mm, 0*mm), (40*mm, 0*mm), (40*mm, 40*mm), (0*mm, 40*mm)], name="o")\n'
        '    return sk\n'
        'part.extrude(s, depth=20*mm, name="Pad")\n',
        encoding='utf-8',
    )

    thin_part = tmp_path / 'thin_fillet.kenforma'
    thin_part.write_text(
        '# Classification: UNCONTROLLED\n'
        'from kenforma.color import ColorRegistry\n'
        'from kenforma.part import Material, Part\n'
        'from kenforma.units import UnitSystem, mm\n'
        'part = Part(name="thin", units=UnitSystem("mm", "degree"), material=Material.aluminum(), registry=ColorRegistry())\n'
        '@part.sketch(part.XY_plane)\n'
        'def s(sk):\n'
        '    sk.polyline([(0*mm, 0*mm), (40*mm, 0*mm), (40*mm, 40*mm), (0*mm, 40*mm)], name="o")\n'
        '    return sk\n'
        'part.extrude(s, depth=20*mm, name="Pad")\n'
        'part.fillet(part.named_face("Pad.top"), radius=0.2*mm, name="TinyFillet")\n',
        encoding='utf-8',
    )

    itar_part = tmp_path / 'secret.kenforma'
    itar_part.write_text(
        '# Classification: ITAR\n'
        'from kenforma.color import ColorRegistry\n'
        'from kenforma.part import Material, Part\n'
        'from kenforma.units import UnitSystem, mm\n'
        'part = Part(name="secret", units=UnitSystem("mm", "degree"), material=Material.aluminum(), registry=ColorRegistry())\n'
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
            {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': 'kenforma_dfm_audit', 'arguments': {'path': 'clean_block.kenforma'}}},
            {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call', 'params': {'name': 'kenforma_dfm_audit', 'arguments': {'path': 'thin_fillet.kenforma', 'min_fillet_mm': 0.5}}},
            {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'kenforma_dfm_audit', 'arguments': {'path': '../escape.kenforma'}}},
            {'jsonrpc': '2.0', 'id': 4, 'method': 'tools/call', 'params': {'name': 'kenforma_dfm_audit', 'arguments': {'path': 'secret.kenforma'}}},
        ],
    )

    p_clean = _tool_payload(replies[0])
    assert p_clean['ok'] is True and p_clean['passed'] is True and p_clean['n_issues'] == 0

    p_thin = _tool_payload(replies[1])
    assert p_thin['ok'] is True and p_thin['passed'] is False
    assert any(i['code'] == 'small_fillet' for i in p_thin['issues'])

    p_jail = _tool_payload(replies[2])
    assert p_jail['ok'] is False and p_jail['error_type'] == 'WorkspaceJailError'

    p_itar = _tool_payload(replies[3])
    assert p_itar['ok'] is False and p_itar['error_type'] == 'ITARRefusedError'
