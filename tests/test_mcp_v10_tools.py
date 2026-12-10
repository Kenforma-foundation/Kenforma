"""End-to-end stdio JSON-RPC 2.0 tests for Sprint 50 MCP v10 tools (56 -> 62 tools)."""

from __future__ import annotations

import io
import json
import subprocess
import sys

from kenforma.mcp import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v10 import TOOLS_V10_NAMES


def _rpc(tmp_path, requests: list[dict]) -> list[dict]:
    srv = KenformaMCPServer(tmp_path, allow_occ=False)
    stdin = io.StringIO('\n'.join(json.dumps(r) for r in requests) + '\n')
    stdout = io.StringIO()
    srv.serve_stdio(stdin=stdin, stdout=stdout)
    return [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]


def _payload(reply: dict) -> dict:
    return json.loads(reply['result']['content'][0]['text'])


def test_stdio_tools_list_includes_all_62_tools(tmp_path):
    replies = _rpc(tmp_path, [{'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}}])
    tools = replies[0]['result']['tools']
    names = {t['name'] for t in tools}
    assert len(tools) == 194
    assert set(TOOL_NAMES) == names
    for name in TOOLS_V10_NAMES:
        assert name in names


def test_mcp_creep_and_brakes_clutches(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_creep_larson_miller',
                'arguments': {
                    'larson_miller': {'stress_mpa': 450.0, 'temp_c': 650.0, 'alloy': 'Inconel_718'},
                    'norton': {'stress_mpa': 450.0, 'temp_c': 650.0, 'alloy': 'Inconel_718', 'duration_hours': 100.0},
                    'relaxation': {'initial_stress_mpa': 450.0, 'temp_c': 650.0, 'duration_hours': 100.0},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_brakes_clutches_sizing',
                'arguments': {
                    'mode': 'disc_brake',
                    'spec': {
                        'outer_radius_mm': 150.0,
                        'inner_radius_mm': 95.0,
                        'pad_angle_deg': 60.0,
                        'friction_coeff': 0.35,
                        'max_pressure_mpa': 1.2,
                    },
                    'options': {'inertia_kg_m2': 2.5, 'initial_rpm': 1200.0},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_brakes_clutches_sizing',
                'arguments': {
                    'mode': 'plate_clutch',
                    'spec': {
                        'outer_radius_mm': 110.0,
                        'inner_radius_mm': 70.0,
                        'friction_coeff': 0.3,
                        'max_pressure_mpa': 0.4,
                        'num_friction_surfaces': 2,
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 4,
            'method': 'tools/call',
            'params': {'name': 'kenforma_creep_larson_miller', 'arguments': {}},
        },
    ])
    p1 = _payload(replies[0])
    assert p1['ok'] is True
    assert p1['larson_miller']['rupture_life_hours'] > 0.0
    assert p1['norton']['creep_strain_rate_per_hr'] > 0.0
    assert p1['relaxation']['final_stress_mpa'] <= 450.0

    p2 = _payload(replies[1])
    assert p2['ok'] is True
    assert p2['result']['total_braking_torque_nm'] > 0.0

    p3 = _payload(replies[2])
    assert p3['ok'] is True
    assert p3['result']['torque_capacity_nm'] > 0.0

    assert _payload(replies[3])['ok'] is False
    assert replies[3]['result']['isError'] is True


def test_mcp_acoustic_silencer_and_cam_probing(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_acoustic_silencer_tl',
                'arguments': {
                    'mode': 'expansion_chamber',
                    'spec': {'duct_diameter_mm': 50.0, 'chamber_diameter_mm': 150.0, 'chamber_length_mm': 400.0},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_acoustic_silencer_tl',
                'arguments': {
                    'mode': 'helmholtz',
                    'spec': {
                        'duct_diameter_mm': 50.0,
                        'neck_diameter_mm': 20.0,
                        'neck_length_mm': 40.0,
                        'cavity_volume_cm3': 500.0,
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_cam_probing_wcs',
                'arguments': {
                    'mode': 'bore_boss',
                    'spec': {'nominal_diameter_mm': 40.0, 'z_depth_mm': -10.0, 'is_boss': False},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 4,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_cam_probing_wcs',
                'arguments': {
                    'mode': 'wcs_align',
                    'spec': {
                        'nominal_points_mm': [[0.0, 0.0, 0.0], [100.0, 0.0, 0.0], [0.0, 80.0, 0.0]],
                        'measured_points_mm': [[1.0, 2.0, 0.0], [101.0, 2.0, 0.0], [1.0, 82.0, 0.0]],
                    },
                },
            },
        },
    ])
    p1 = _payload(replies[0])
    assert p1['ok'] is True
    assert p1['result']['peak_tl_db'] > 0.0

    p2 = _payload(replies[1])
    assert p2['ok'] is True
    assert p2['result']['tuning_freq_hz'] > 0.0

    p3 = _payload(replies[2])
    assert p3['ok'] is True
    assert len(p3['result']['gcode_lines']) > 0

    p4 = _payload(replies[3])
    assert p4['ok'] is True
    assert p4['result']['rms_residual_mm'] < 1e-6


def test_mcp_thermal_stackup_and_turbocharger(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_thermal_stackup',
                'arguments': {
                    'mode': 'chain',
                    'spec': {
                        'contributors': [
                            {'name': 'al_housing', 'nominal_mm': 100.0, 'half_tol_mm': 0.05, 'cte_ppm_per_k': 23.6, 'sensitivity': 1.0},
                            {'name': 'steel_shaft', 'nominal_mm': 99.5, 'half_tol_mm': 0.05, 'cte_ppm_per_k': 12.0, 'sensitivity': -1.0},
                        ],
                        't_min_c': -40.0,
                        't_ref_c': 20.0,
                        't_max_c': 120.0,
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_turbocharger_sizing',
                'arguments': {
                    'impeller_tip_diameter_mm': 64.0,
                    'rpm': 95000.0,
                    'mass_flow_kg_s': 0.22,
                    'include_markdown': True,
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {'name': 'kenforma_thermal_stackup', 'arguments': {'mode': 'bogus', 'spec': {}}},
        },
    ])
    p1 = _payload(replies[0])
    assert p1['ok'] is True
    assert p1['result']['hot_soak']['nominal_gap_mm'] > p1['result']['cold_soak']['nominal_gap_mm']

    p2 = _payload(replies[1])
    assert p2['ok'] is True
    assert p2['result']['pressure_ratio'] > 1.8
    assert 'Turbocharger Engineering Dossier' in p2['markdown']

    assert _payload(replies[2])['ok'] is False
    assert replies[2]['result']['isError'] is True


def test_zero_occ_qt_llm_import_probe():
    code = (
        'import sys\n'
        'from kenforma.mcp import KenformaMCPServer, TOOL_NAMES\n'
        'from kenforma.mcp.tools_v10 import TOOLS_V10_NAMES\n'
        'assert len(TOOL_NAMES) == 194\n'
        'for n in TOOLS_V10_NAMES:\n'
        '    assert n in TOOL_NAMES\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL", "openai", "anthropic", "httpx"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout
