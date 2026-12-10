"""End-to-end stdio JSON-RPC 2.0 tests for Sprint 25 MCP v5 engineering & physics tools."""

from __future__ import annotations

import io
import json
import subprocess
import sys

import pytest

from kenforma.mcp import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.physics_and_mfg_tools import PHYSICS_MFG_TOOL_NAMES


def _rpc(tmp_path, requests: list[dict]) -> list[dict]:
    srv = KenformaMCPServer(tmp_path, allow_occ=False)
    stdin = io.StringIO('\n'.join(json.dumps(r) for r in requests) + '\n')
    stdout = io.StringIO()
    srv.serve_stdio(stdin=stdin, stdout=stdout)
    return [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]


def _payload(reply: dict) -> dict:
    return json.loads(reply['result']['content'][0]['text'])


def test_stdio_tools_list_includes_all_30_tools(tmp_path):
    replies = _rpc(tmp_path, [{'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}}])
    tools = replies[0]['result']['tools']
    names = {t['name'] for t in tools}
    assert len(tools) == 200
    assert set(TOOL_NAMES) == names
    for name in PHYSICS_MFG_TOOL_NAMES:
        assert name in names


def test_mcp_beam_buckling_and_iso286_pressfit(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_beam_and_buckling',
                'arguments': {
                    'section': {'kind': 'rect', 'width_mm': 25.0, 'height_mm': 50.0},
                    'beam': {'span_mm': 1000.0, 'elastic_modulus_gpa': 200.0, 'load_n': 1500.0},
                    'buckling': {
                        'length_mm': 1200.0,
                        'elastic_modulus_gpa': 200.0,
                        'yield_strength_mpa': 250.0,
                        'axial_load_n': 10000.0,
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_iso286_fit_and_pressfit',
                'arguments': {
                    'fit': {'nominal_diameter_mm': 25.0, 'hole_spec': 'H7', 'shaft_spec': 'g6'},
                    'press_fit': {
                        'nominal_diameter_mm': 25.0,
                        'hub_outer_diameter_mm': 50.0,
                        'engagement_length_mm': 30.0,
                        'radial_interference_mm': 0.015,
                    },
                },
            },
        },
    ])
    p1 = _payload(replies[0])
    assert p1['ok'] is True
    assert p1['beam']['max_deflection_mm'] > 0.0
    assert p1['buckling']['safety_factor'] > 1.0

    p2 = _payload(replies[1])
    assert p2['ok'] is True
    assert p2['fit']['fit_type'] == 'clearance'
    assert p2['press_fit']['max_torque_nm'] > 0.0


def test_mcp_pressure_vessel_and_composite_laminate(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_pressure_vessel',
                'arguments': {
                    'mode': 'thin_wall',
                    'spec': {'inner_radius_mm': 200.0, 'wall_thickness_mm': 10.0, 'internal_pressure_mpa': 2.5},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_pressure_vessel',
                'arguments': {
                    'mode': 'thick_wall',
                    'spec': {'inner_radius_mm': 50.0, 'outer_radius_mm': 80.0, 'internal_pressure_mpa': 40.0},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_composite_laminate',
                'arguments': {
                    'plies': [
                        {'angle_deg': 0.0, 'thickness_mm': 0.25},
                        {'angle_deg': 90.0, 'thickness_mm': 0.25},
                        {'angle_deg': 90.0, 'thickness_mm': 0.25},
                        {'angle_deg': 0.0, 'thickness_mm': 0.25},
                    ],
                    'force_n_per_mm': [100.0, 0.0, 0.0],
                },
            },
        },
    ])
    assert _payload(replies[0])['ok'] is True
    assert _payload(replies[0])['result']['hoop_stress_mpa'] == pytest.approx(50.0)
    assert _payload(replies[1])['ok'] is True
    assert _payload(replies[1])['result']['max_von_mises_mpa'] > 40.0
    p3 = _payload(replies[2])
    assert p3['ok'] is True
    assert p3['result']['is_symmetric'] is True


def test_mcp_thermal_vibration_and_should_cost(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_thermal_transfer',
                'arguments': {
                    'mode': 'radiation',
                    'spec': {'area_mm2': 100000.0, 'emissivity': 0.85, 't_surface_c': 100.0, 't_ambient_c': 25.0},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_vibration_and_critical_speed',
                'arguments': {
                    'sdof': {'mass_kg': 2.0, 'stiffness_n_m': 8000.0, 'damping_ratio': 0.05, 'excitation_freq_hz': 5.0},
                    'critical_speed': {
                        'span_mm': 500.0,
                        'shaft_diameter_mm': 25.0,
                        'elastic_modulus_gpa': 207.0,
                        'disk_masses_kg': [2.5],
                        'disk_positions_mm': [250.0],
                        'operating_rpm': 1800.0,
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_should_cost',
                'arguments': {
                    'estimate': {'process': 'cnc_3axis', 'part_volume_cm3': 40.0, 'bounding_volume_cm3': 100.0, 'quantity': 50},
                    'compare': {'part_volume_cm3': 40.0, 'bounding_volume_cm3': 100.0, 'material': 'aluminum_6061'},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 4,
            'method': 'tools/call',
            'params': {'name': 'kenforma_should_cost', 'arguments': {}},
        },
    ])
    assert _payload(replies[0])['ok'] is True
    assert _payload(replies[0])['result']['heat_transfer_w'] > 0.0

    p2 = _payload(replies[1])
    assert p2['ok'] is True
    assert p2['sdof']['fn_hz'] > 0.0
    assert p2['critical_speed']['critical_speed_rpm'] > 0.0

    p3 = _payload(replies[2])
    assert p3['ok'] is True
    assert p3['estimate']['unit_cost_usd'] > 0.0
    assert len(p3['compare']['winner_by_quantity']) == 5

    assert _payload(replies[3])['ok'] is False
    assert replies[3]['result']['isError'] is True


def test_zero_occ_qt_llm_import_probe():
    code = (
        'import sys\n'
        'from kenforma.mcp import KenformaMCPServer, TOOL_NAMES\n'
        'from kenforma.mcp.physics_and_mfg_tools import PHYSICS_MFG_TOOL_NAMES\n'
        'assert len(TOOL_NAMES) == 200\n'
        'for n in PHYSICS_MFG_TOOL_NAMES:\n'
        '    assert n in TOOL_NAMES\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL", "openai", "anthropic", "httpx"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout
