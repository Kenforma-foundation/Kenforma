"""End-to-end stdio JSON-RPC 2.0 tests for Sprint 65 MCP v15 tools (86 -> 92 tools)."""

from __future__ import annotations

import io
import json
import subprocess
import sys

from kenforma.mcp import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v15 import TOOLS_V15_NAMES


def _rpc(tmp_path, requests: list[dict]) -> list[dict]:
    srv = KenformaMCPServer(tmp_path, allow_occ=False)
    stdin = io.StringIO('\n'.join(json.dumps(r) for r in requests) + '\n')
    stdout = io.StringIO()
    srv.serve_stdio(stdin=stdin, stdout=stdout)
    return [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]


def _payload(reply: dict) -> dict:
    return json.loads(reply['result']['content'][0]['text'])


def test_stdio_tools_list_includes_all_92_tools(tmp_path):
    replies = _rpc(tmp_path, [{'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}}])
    tools = replies[0]['result']['tools']
    names = {t['name'] for t in tools}
    assert len(tools) == 206
    assert set(TOOL_NAMES) == names
    for name in TOOLS_V15_NAMES:
        assert name in names


def test_mcp_worm_gear_and_ibeam_gusset(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_worm_gear_pair',
                'arguments': {
                    'axial_module_mm': 3.0,
                    'worm_starts': 2,
                    'gear_teeth': 40,
                    'worm_pitch_diameter_mm': 42.0,
                    'gear_face_width_mm': 24.0,
                    'worm_rpm': 1500.0,
                    'input_power_kw': 2.0,
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_ibeam_gusset_joint',
                'arguments': {
                    'beam': {
                        'depth_mm': 250.0,
                        'flange_width_mm': 146.0,
                        'flange_thickness_mm': 12.0,
                        'web_thickness_mm': 8.0,
                        'member_length_mm': 1200.0,
                    },
                    'gusset': {
                        'plate_length_mm': 260.0,
                        'plate_height_mm': 220.0,
                        'plate_thickness_mm': 14.0,
                        'bolt_diameter_mm': 20.0,
                        'bolt_rows': 2,
                        'bolt_cols': 3,
                    },
                    'axial_load_kn': 200.0,
                },
            },
        },
    ])
    p1 = _payload(replies[0])
    assert p1['velocity_ratio'] == 20.0
    assert 0.3 < p1['meshing_efficiency'] < 1.0

    p2 = _payload(replies[1])
    assert p2['n_bolts'] == 6
    assert p2['governing_safety_factor'] > 1.0
    assert p2['passes_aisc'] is True


def test_mcp_propeller_and_shell_buckling(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_propeller_blade_bem',
                'arguments': {'rpm': 4200.0, 'freestream_velocity_m_s': 18.0},
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_shell_buckling_sp8007',
                'arguments': {
                    'mode': 'cylinder',
                    'spec': {
                        'radius_mm': 500.0,
                        'thickness_mm': 2.5,
                        'length_mm': 1500.0,
                        'axial_load_n': 150000.0,
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_shell_buckling_sp8007',
                'arguments': {
                    'mode': 'stiffened_panel',
                    'spec': {
                        'panel_length_mm': 500.0,
                        'stringer_spacing_mm': 150.0,
                        'skin_thickness_mm': 2.0,
                        'stringer_flange_width_mm': 30.0,
                        'stringer_thickness_mm': 2.5,
                        'stringer_area_mm2': 200.0,
                        'stringer_radius_gyration_mm': 12.0,
                        'running_load_nx_n_per_mm': 120.0,
                    },
                },
            },
        },
    ])
    p1 = _payload(replies[0])
    assert p1['thrust_n'] > 0.0
    assert 0.0 < p1['propulsive_efficiency'] < 1.0

    p2 = _payload(replies[1])
    assert p2['gamma_axial'] < 1.0
    assert p2['critical_axial_stress_mpa'] > 0.0

    p3 = _payload(replies[2])
    assert p3['crippling_stress_fcc_mpa'] > 0.0
    assert p3['column_allowable_mpa'] > 0.0


def test_mcp_bearing_preload_and_thread_milling(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_bearing_preload_iso281',
                'arguments': {
                    'preset': 'spindle_7014_db_highspeed',
                    'speed_rpm': 6000.0,
                    'radial_load_kn': 2.0,
                    'axial_load_kn': 1.2,
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_thread_milling_tap',
                'arguments': {
                    'mode': 'thread_mill',
                    'spec': {
                        'major_diameter_mm': 16.0,
                        'pitch_mm': 2.0,
                        'thread_depth_mm': 20.0,
                        'cutter_diameter_mm': 10.0,
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_thread_milling_tap',
                'arguments': {
                    'mode': 'rigid_tap',
                    'spec': {
                        'nominal_diameter_mm': 10.0,
                        'pitch_mm': 1.5,
                        'thread_depth_mm': 18.0,
                    },
                },
            },
        },
    ])
    p1 = _payload(replies[0])
    assert p1['preload']['axial_stiffness_n_per_um'] > 0.0
    assert p1['life']['l10mh_hours'] > 0.0

    p2 = _payload(replies[1])
    assert p2['gcode_arc'] in ('G02', 'G03')
    assert len(p2['gcode_lines']) > 3

    p3 = _payload(replies[2])
    assert p3['gcode_cycle'] == 'G84'
    assert p3['torque_safety_factor'] > 1.0


def test_mcp_v15_zero_occ_import_probe():
    code = (
        'import sys\n'
        'from kenforma.mcp import TOOL_NAMES\n'
        'from kenforma.mcp.tools_v15 import TOOLS_V15_NAMES\n'
        'assert len(TOOL_NAMES) == 206\n'
        'assert len(TOOLS_V15_NAMES) == 6\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
