"""End-to-end stdio JSON-RPC 2.0 tests for Sprint 60 MCP v13 tools (74 -> 80 tools)."""

from __future__ import annotations

import io
import json
import subprocess
import sys

from kenforma.mcp import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v13 import TOOLS_V13_NAMES


def _rpc(tmp_path, requests: list[dict]) -> list[dict]:
    srv = KenformaMCPServer(tmp_path, allow_occ=False)
    stdin = io.StringIO('\n'.join(json.dumps(r) for r in requests) + '\n')
    stdout = io.StringIO()
    srv.serve_stdio(stdin=stdin, stdout=stdout)
    return [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]


def _payload(reply: dict) -> dict:
    return json.loads(reply['result']['content'][0]['text'])


def test_stdio_tools_list_includes_all_80_tools(tmp_path):
    replies = _rpc(tmp_path, [{'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}}])
    tools = replies[0]['result']['tools']
    names = {t['name'] for t in tools}
    assert len(tools) == 209
    assert set(TOOL_NAMES) == names
    for name in TOOLS_V13_NAMES:
        assert name in names


def test_mcp_heatsink_and_oring_seal(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_finned_heatsink_opt',
                'arguments': {
                    'base_length_mm': 80.0,
                    'base_width_mm': 60.0,
                    'base_thickness_mm': 6.0,
                    'fin_height_mm': 25.0,
                    'fin_thickness_mm': 2.0,
                    'heat_load_w': 35.0,
                    'optimize': True,
                    'mode': 'forced',
                    'air_velocity_m_s': 2.5,
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_hyperelastic_oring_seal',
                'arguments': {
                    'cord_diameter_mm': 3.53,
                    'gland_depth_mm': 2.80,
                    'gland_width_mm': 4.80,
                    'oring_mean_diameter_mm': 40.0,
                    'extrusion_gap_mm': 0.08,
                    'shore_a': 70.0,
                    'sealed_pressure_mpa': 10.0,
                },
            },
        },
    ])
    p1 = _payload(replies[0])
    assert p1['fin_count'] >= 2
    assert p1['r_th_total_c_w'] > 0.0
    assert p1['junction_temp_c'] > 25.0

    p2 = _payload(replies[1])
    assert p2['squeeze_ok'] is True
    assert p2['passes_design'] is True
    assert p2['operating_peak_contact_mpa'] > p2['sealed_pressure_mpa']


def test_mcp_planetary_cycloidal_and_pressure_vessel(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_planetary_cycloidal_gear',
                'arguments': {
                    'mode': 'planetary',
                    'spec': {
                        'module_mm': 2.0,
                        'z_sun': 18,
                        'z_planet': 18,
                        'num_planets': 3,
                        'input_torque_nm': 40.0,
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_planetary_cycloidal_gear',
                'arguments': {
                    'mode': 'cycloidal',
                    'spec': {
                        'num_ring_pins': 12,
                        'num_cycloid_lobes': 11,
                        'pin_circle_radius_mm': 45.0,
                        'pin_radius_mm': 3.5,
                        'eccentricity_mm': 1.8,
                        'disc_width_mm': 12.0,
                        'output_torque_nm': 120.0,
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_pressure_vessel_asme',
                'arguments': {
                    'shell_id_mm': 300.0,
                    'shell_thickness_mm': 12.0,
                    'head_thickness_mm': 10.0,
                    'nozzle_id_mm': 60.0,
                    'nozzle_thickness_mm': 10.0,
                    'nozzle_projection_mm': 90.0,
                    'design_pressure_mpa': 3.5,
                },
            },
        },
    ])
    p1 = _payload(replies[0])
    assert p1['assembly_feasible'] is True
    assert p1['gear_ratio'] == 4.0

    p2 = _payload(replies[1])
    assert p2['passes_geometry'] is True
    assert p2['hertz_contact_stress_mpa'] > 0.0

    p3 = _payload(replies[2])
    assert p3['passes_asme'] is True
    assert p3['mawp_vessel_mpa'] >= 3.5


def test_mcp_reliability_weibull_and_linear_stage(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_reliability_weibull_sys',
                'arguments': {
                    'mode': 'weibull',
                    'spec': {'beta': 2.0, 'eta_hours': 10000.0, 'mission_hours': 2000.0},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_reliability_weibull_sys',
                'arguments': {
                    'mode': 'arrhenius',
                    'spec': {
                        'activation_energy_ev': 0.7,
                        't_use_c': 40.0,
                        't_test_c': 125.0,
                        'test_hours': 500.0,
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_reliability_weibull_sys',
                'arguments': {
                    'mode': 'system',
                    'spec': {
                        'topology': 'k_of_n',
                        'k_required': 2,
                        'mission_hours': 8760.0,
                        'components': [{'name': 'PSU', 'qty': 3, 'failure_rate_fit': 2000.0}],
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 4,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_linear_stage_sizing',
                'arguments': {
                    'stroke_mm': 300.0,
                    'screw_diameter_mm': 16.0,
                    'screw_lead_mm': 5.0,
                    'carriage_length_mm': 90.0,
                    'base_width_mm': 120.0,
                    'base_thickness_mm': 18.0,
                    'payload_mass_kg': 25.0,
                    'external_thrust_n': 100.0,
                },
            },
        },
    ])
    p1 = _payload(replies[0])
    assert p1['failure_regime'] == 'wear_out'
    assert 0.0 < p1['reliability'] < 1.0

    p2 = _payload(replies[1])
    assert p2['acceleration_factor'] > 10.0

    p3 = _payload(replies[2])
    assert p3['k_required'] == 2
    assert p3['system_reliability'] > 0.99

    p4 = _payload(replies[3])
    assert len(p4['bom']) == 6
    assert p4['buckling_safety_factor'] > 2.0


def test_mcp_v13_zero_occ_import_probe():
    code = (
        'import sys\n'
        'from kenforma.mcp import TOOL_NAMES\n'
        'from kenforma.mcp.tools_v13 import TOOLS_V13_NAMES\n'
        'assert len(TOOL_NAMES) == 209\n'
        'assert len(TOOLS_V13_NAMES) == 6\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
