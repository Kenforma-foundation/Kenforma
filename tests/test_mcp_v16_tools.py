"""End-to-end stdio JSON-RPC 2.0 tests for Sprint 70 MCP v16 tools (92 -> 98 tools)."""

from __future__ import annotations

import io
import json
import subprocess
import sys

from kenforma.mcp import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v16 import TOOLS_V16_NAMES


def _rpc(tmp_path, requests: list[dict]) -> list[dict]:
    srv = KenformaMCPServer(tmp_path, allow_occ=False)
    stdin = io.StringIO('\n'.join(json.dumps(r) for r in requests) + '\n')
    stdout = io.StringIO()
    srv.serve_stdio(stdin=stdin, stdout=stdout)
    return [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]


def _payload(reply: dict) -> dict:
    return json.loads(reply['result']['content'][0]['text'])


def test_stdio_tools_list_includes_all_98_tools(tmp_path):
    replies = _rpc(tmp_path, [{'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}}])
    tools = replies[0]['result']['tools']
    names = {t['name'] for t in tools}
    assert len(tools) == 194
    assert set(TOOL_NAMES) == names
    for name in TOOLS_V16_NAMES:
        assert name in names


def test_mcp_gearbox_and_shrink_fit(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_gearbox_housing_sizing',
                'arguments': {'reaction_torque_nm': 450.0, 'input_power_kw': 6.0, 'gearbox_efficiency': 0.95},
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_shrink_fit_spin',
                'arguments': {
                    'interface_diameter_mm': 50.0,
                    'hub_outer_diameter_mm': 95.0,
                    'hub_length_mm': 60.0,
                    'diametral_interference_mm': 0.06,
                    'operating_rpm': 3000.0,
                    'applied_torque_nm': 400.0,
                },
            },
        },
    ])
    p1 = _payload(replies[0])
    assert p1['bolt_shear_sf'] > 2.0
    assert p1['oil_sump_volume_liters'] > 0.5

    p2 = _payload(replies[1])
    assert p2['static_interface_pressure_mpa'] > p2['operating_interface_pressure_mpa'] > 0.0
    assert p2['slip_torque_capacity_nm'] > 400.0


def test_mcp_parallel_gripper_and_wire_edm(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_parallel_gripper_sizing',
                'arguments': {'actuator_mode': 'pneumatic', 'payload_mass_kg': 2.0},
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_wire_edm_4axis',
                'arguments': {
                    'material': 'd2_tool_steel',
                    'workpiece_height_mm': 40.0,
                    'contour_length_mm': 180.0,
                    'n_skim_passes': 2,
                    'taper_angle_deg': 8.0,
                },
            },
        },
    ])
    p1 = _payload(replies[0])
    assert p1['passes_design'] is True
    assert p1['grasp_safety_factor'] >= 2.0

    p2 = _payload(replies[1])
    assert p2['taper']['within_uv_travel'] is True
    assert p2['achieved_ra_um'] < p2['passes'][0]['surface_finish_ra_um']


def test_mcp_dfa_and_evtol_pod(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_dfa_boothroyd_eval',
                'arguments': {
                    'assembly_name': 'PodActuator',
                    'parts': [
                        {'part_id': 'P1', 'name': 'Base', 'fastening_method': 'none', 'is_base_part': True},
                        {'part_id': 'P2', 'name': 'Screw', 'qty': 4, 'fastening_method': 'screw'},
                    ],
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_evtol_pod_sizing',
                'arguments': {'rotor_diameter_mm': 760.0, 'vehicle_mtow_kg': 16.0},
            },
        },
    ])
    p1 = _payload(replies[0])
    assert p1['theoretical_min_part_count'] == 1
    assert p1['eliminable_part_count'] == 4

    p2 = _payload(replies[1])
    assert p2['passes_design'] is True
    assert len(p2['bom']) == 7
    assert p2['battery_hover_endurance_min'] > 20.0


def test_mcp_v16_zero_occ_import_probe():
    code = (
        'import sys\n'
        'from kenforma.mcp import TOOL_NAMES\n'
        'from kenforma.mcp.tools_v16 import TOOLS_V16_NAMES\n'
        'assert len(TOOL_NAMES) == 194\n'
        'assert len(TOOLS_V16_NAMES) == 6\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
