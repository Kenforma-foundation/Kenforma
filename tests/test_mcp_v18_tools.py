"""End-to-end stdio JSON-RPC 2.0 tests for Sprint 75 MCP v18 tools (104 -> 110 tools)."""

from __future__ import annotations

import io
import json
import subprocess
import sys

from kenforma.mcp import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v18 import TOOLS_V18_NAMES


def _rpc(tmp_path, requests: list[dict]) -> list[dict]:
    srv = KenformaMCPServer(tmp_path, allow_occ=False)
    stdin = io.StringIO('\n'.join(json.dumps(r) for r in requests) + '\n')
    stdout = io.StringIO()
    srv.serve_stdio(stdin=stdin, stdout=stdout)
    return [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]


def _payload(reply: dict) -> dict:
    return json.loads(reply['result']['content'][0]['text'])


def test_stdio_tools_list_includes_all_110_tools(tmp_path):
    replies = _rpc(tmp_path, [{'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}}])
    tools = replies[0]['result']['tools']
    names = {t['name'] for t in tools}
    assert len(tools) == 206
    assert set(TOOL_NAMES) == names
    for name in TOOLS_V18_NAMES:
        assert name in names


def test_mcp_impeller_belleville_and_turn_mill(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_pump_impeller_sizing',
                'arguments': {
                    'inlet_diameter_mm': 80.0,
                    'outlet_diameter_mm': 200.0,
                    'inlet_blade_width_mm': 24.0,
                    'outlet_blade_width_mm': 12.0,
                    'hub_diameter_mm': 42.0,
                    'bore_diameter_mm': 24.0,
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_belleville_stack_sizing',
                'arguments': {'preset': 'din2093_a50_series4'},
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_turn_mill_caxis',
                'arguments': {
                    'mode': 'polar',
                    'spec': {
                        'stock_diameter_mm': 50.0,
                        'across_flats_mm': 40.0,
                        'flat_length_mm': 20.0,
                        'cutter_diameter_mm': 12.0,
                        'n_sides': 6,
                    },
                },
            },
        },
    ])
    p1 = _payload(replies[0])
    assert p1['actual_head_m'] > 10.0
    assert p1['shaft_power_kw'] > 0.0

    p2 = _payload(replies[1])
    assert p2['n_total_discs'] == 4
    assert p2['stack_nominal_force_n'] > 0.0

    p3 = _payload(replies[2])
    assert p3['n_sides'] == 6
    assert any('G12.1' in line for line in p3['gcode_lines'])


def test_mcp_baffle_fad_and_belt_harmonic(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_optical_baffle_sizing',
                'arguments': {'aperture_diameter_mm': 40.0, 'baffle_length_mm': 140.0},
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_api579_fad_lbb',
                'arguments': {
                    'mode': 'fad',
                    'spec': {
                        'crack_type': 'through_wall',
                        'wall_thickness_mm': 12.0,
                        'crack_half_length_mm': 10.0,
                        'primary_membrane_mpa': 120.0,
                        'yield_strength_mpa': 350.0,
                        'uts_mpa': 520.0,
                        'fracture_toughness_mpa_sqrt_m': 80.0,
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_timing_belt_harmonic',
                'arguments': {
                    'mode': 'timing_belt',
                    'spec': {
                        'profile': 'HTD_5M',
                        'driver_teeth': 20,
                        'driven_teeth': 40,
                        'belt_width_mm': 15.0,
                        'driver_rpm': 1500.0,
                        'driver_torque_nm': 4.0,
                        'target_center_distance_mm': 150.0,
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 4,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_timing_belt_harmonic',
                'arguments': {
                    'mode': 'harmonic_drive',
                    'spec': {'flexspline_teeth': 200, 'circular_spline_teeth': 202, 'output_torque_nm': 25.0},
                },
            },
        },
    ])
    p1 = _payload(replies[0])
    assert p1['blocks_direct_sun'] is True
    assert p1['vane_count'] >= 4

    p2 = _payload(replies[1])
    assert p2['is_acceptable'] is True
    assert p2['reserve_factor'] > 1.0

    p3 = _payload(replies[2])
    assert p3['gear_ratio'] == 2.0
    assert p3['tim_adequate'] is True

    p4 = _payload(replies[3])
    assert p4['gear_ratio'] == 100.0
    assert p4['passes_design'] is True


def test_mcp_v18_zero_occ_import_probe():
    code = (
        'import sys\n'
        'from kenforma.mcp import TOOL_NAMES\n'
        'from kenforma.mcp.tools_v18 import TOOLS_V18_NAMES\n'
        'assert len(TOOL_NAMES) == 206\n'
        'assert len(TOOLS_V18_NAMES) == 6\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
