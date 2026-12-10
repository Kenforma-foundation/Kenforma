"""End-to-end stdio JSON-RPC 2.0 tests for Sprint 61 MCP v14 tools (80 -> 86 tools)."""

from __future__ import annotations

import io
import json
import subprocess
import sys

from kenforma.mcp import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v14 import TOOLS_V14_NAMES


def _rpc(tmp_path, requests: list[dict]) -> list[dict]:
    srv = KenformaMCPServer(tmp_path, allow_occ=False)
    stdin = io.StringIO('\n'.join(json.dumps(r) for r in requests) + '\n')
    stdout = io.StringIO()
    srv.serve_stdio(stdin=stdin, stdout=stdout)
    return [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]


def _payload(reply: dict) -> dict:
    return json.loads(reply['result']['content'][0]['text'])


def test_stdio_tools_list_includes_all_86_tools(tmp_path):
    replies = _rpc(tmp_path, [{'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}}])
    tools = replies[0]['result']['tools']
    names = {t['name'] for t in tools}
    assert len(tools) == 194
    assert set(TOOL_NAMES) == names
    for name in TOOLS_V14_NAMES:
        assert name in names


def test_mcp_airfoil_and_pneumatic(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_airfoil_wing_planform',
                'arguments': {
                    'semi_span_mm': 600.0,
                    'root_chord_mm': 220.0,
                    'tip_chord_mm': 120.0,
                    'naca_code': '2412',
                    'airspeed_m_s': 45.0,
                    'alpha_deg': 4.0,
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_pneumatic_cylinder_iso',
                'arguments': {
                    'mode': 'cylinder',
                    'spec': {
                        'bore_diameter_mm': 50.0,
                        'rod_diameter_mm': 20.0,
                        'stroke_mm': 200.0,
                        'supply_gauge_kpa': 600.0,
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_pneumatic_cylinder_iso',
                'arguments': {
                    'mode': 'valve',
                    'spec': {
                        'sonic_conductance_c_dm3_s_bar': 2.5,
                        'critical_pressure_ratio_b': 0.3,
                        'p1_abs_kpa': 700.0,
                        'p2_abs_kpa': 101.325,
                    },
                },
            },
        },
    ])
    p1 = _payload(replies[0])
    assert p1['lift_n'] > 0.0
    assert p1['l_over_d'] > 5.0

    p2 = _payload(replies[1])
    assert p2['extend_force_effective_n'] > p2['retract_force_effective_n'] > 0.0
    assert p2['air_consumption_scfm'] > 0.0

    p3 = _payload(replies[2])
    assert p3['is_choked'] is True
    assert p3['flow_nl_s'] > 0.0


def test_mcp_process_breakeven_and_carbon_lca(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_process_breakeven',
                'arguments': {
                    'part_volume_cm3': 45.0,
                    'bounding_box_max_dim_mm': 120.0,
                    'min_wall_thickness_mm': 2.5,
                    'target_qty': 250,
                    'material_family': 'polymer',
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_embodied_carbon_lca',
                'arguments': {
                    'assembly_name': 'ActuatorBracket',
                    'revision': 'B',
                    'parts': [
                        {
                            'part_number': 'BRK-01',
                            'name': 'Main Housing',
                            'material': 'al_6061_virgin',
                            'process': 'cnc_3axis',
                            'finished_mass_kg': 1.2,
                            'buy_to_fly_ratio': 3.0,
                        },
                        {
                            'part_number': 'CVR-02',
                            'name': 'Polymer Cover',
                            'material': 'pa12',
                            'process': 'injection_molding',
                            'finished_mass_kg': 0.25,
                        },
                    ],
                },
            },
        },
    ])
    p1 = _payload(replies[0])
    assert p1['recommended_process']
    assert len(p1['evaluations']) >= 2

    p2 = _payload(replies[1])
    assert p2['total_co2e_kg'] > 0.0
    assert p2['hotspot_part_number'] == 'BRK-01'
    assert 0.0 < p2['weighted_mci'] <= 1.0


def test_mcp_shock_srs_and_fixture_321(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_shock_response_srs',
                'arguments': {
                    'mode': 'classical_srs',
                    'spec': {'pulse_shape': 'half_sine', 'peak_accel_g': 40.0, 'duration_ms': 11.0},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_shock_response_srs',
                'arguments': {
                    'mode': 'isolator',
                    'spec': {
                        'payload_mass_kg': 12.0,
                        'n_isolators': 4,
                        'isolator_stiffness_n_mm': 25.0,
                        'damping_ratio': 0.15,
                        'shock_peak_g': 40.0,
                        'shock_duration_ms': 11.0,
                        'max_allowable_g': 25.0,
                        'available_sway_space_mm': 25.0,
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_fixture_321_locator',
                'arguments': {
                    'mode': 'round_diamond_pin',
                    'spec': {
                        'pad_xy_mm': [[0.0, 0.0], [200.0, 0.0], [100.0, 150.0]],
                        'pad_tolerance_mm': 0.02,
                        'round_pin_xy_mm': [20.0, 20.0],
                        'round_pin_diametral_clearance_mm': 0.03,
                        'diamond_pin_xy_mm': [180.0, 20.0],
                        'diamond_pin_diametral_clearance_mm': 0.03,
                        'targets': [{'name': 'BoreA', 'position_mm': [100.0, 80.0, 40.0]}],
                    },
                },
            },
        },
    ])
    p1 = _payload(replies[0])
    assert p1['peak_srs_g'] > 40.0

    p2 = _payload(replies[1])
    assert p2['natural_freq_hz'] > 0.0
    assert p2['transmitted_peak_g'] > 0.0

    p3 = _payload(replies[2])
    assert p3['condition_number'] > 0.0
    assert len(p3['feature_errors']) == 1
    assert p3['feature_errors'][0]['wc_3d_mm'] > 0.0


def test_mcp_v14_zero_occ_import_probe():
    code = (
        'import sys\n'
        'from kenforma.mcp import TOOL_NAMES\n'
        'from kenforma.mcp.tools_v14 import TOOLS_V14_NAMES\n'
        'assert len(TOOL_NAMES) == 194\n'
        'assert len(TOOLS_V14_NAMES) == 6\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
