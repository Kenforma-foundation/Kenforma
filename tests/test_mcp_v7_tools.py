"""End-to-end stdio JSON-RPC 2.0 tests for Sprint 37 MCP v7 extended engineering tools."""

from __future__ import annotations

import io
import json
import subprocess
import sys

from kenforma.mcp import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.extended_eng_tools import EXTENDED_ENG_TOOL_NAMES


def _rpc(tmp_path, requests: list[dict]) -> list[dict]:
    srv = KenformaMCPServer(tmp_path, allow_occ=False)
    stdin = io.StringIO('\n'.join(json.dumps(r) for r in requests) + '\n')
    stdout = io.StringIO()
    srv.serve_stdio(stdin=stdin, stdout=stdout)
    return [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]


def _payload(reply: dict) -> dict:
    return json.loads(reply['result']['content'][0]['text'])


def test_stdio_tools_list_includes_all_44_tools(tmp_path):
    replies = _rpc(tmp_path, [{'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}}])
    tools = replies[0]['result']['tools']
    names = {t['name'] for t in tools}
    assert len(tools) == 194
    assert set(TOOL_NAMES) == names
    for name in EXTENDED_ENG_TOOL_NAMES:
        assert name in names


def test_mcp_hertz_contact_and_orifice_prv(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_hertz_contact',
                'arguments': {
                    'mode': 'sphere',
                    'spec': {'radius_1_mm': 10.0, 'radius_2_mm': None, 'load_n': 500.0, 'allowable_contact_mpa': 2000.0},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_hertz_contact',
                'arguments': {
                    'mode': 'cylinder',
                    'spec': {'radius_1_mm': 12.0, 'radius_2_mm': 20.0, 'contact_length_mm': 15.0, 'load_n': 2000.0},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_orifice_and_prv',
                'arguments': {
                    'mode': 'orifice',
                    'spec': {'pipe_diameter_mm': 100.0, 'orifice_diameter_mm': 50.0, 'pressure_drop_kpa': 25.0},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 4,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_orifice_and_prv',
                'arguments': {
                    'mode': 'prv',
                    'spec': {'set_pressure_kpa': 1000.0, 'back_pressure_kpa': 100.0, 'required_flow_lpm': 250.0},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 5,
            'method': 'tools/call',
            'params': {'name': 'kenforma_hertz_contact', 'arguments': {'mode': 'bogus', 'spec': {}}},
        },
    ])
    p1 = _payload(replies[0])
    assert p1['ok'] is True
    assert p1['result']['max_contact_pressure_mpa'] > 0.0
    assert p1['result']['safety_factor'] > 0.0

    p2 = _payload(replies[1])
    assert p2['ok'] is True
    assert p2['result']['contact_half_dimension_mm'] > 0.0

    p3 = _payload(replies[2])
    assert p3['ok'] is True
    assert p3['result']['volumetric_flow_lpm'] > 0.0

    p4 = _payload(replies[3])
    assert p4['ok'] is True
    assert p4['result']['selected_orifice_letter']
    assert p4['result']['actual_capacity_lpm'] >= 250.0

    assert _payload(replies[4])['ok'] is False
    assert replies[4]['result']['isError'] is True


def test_mcp_cam_2d_profile_cut_and_shaft_fatigue_sizing(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_cam_2d_profile_cut',
                'arguments': {
                    'polygon_xy_mm': [[0.0, 0.0], [80.0, 0.0], [80.0, 50.0], [0.0, 50.0]],
                    'params': {'process': 'wire_edm', 'kerf_width_mm': 0.3, 'feed_rate_mm_min': 250.0, 'lead_in_length_mm': 2.0},
                    'cut_side': 'outside',
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_shaft_fatigue_sizing',
                'arguments': {
                    'loads': {'bending_moment_amp_nm': 120.0, 'torque_mean_nm': 180.0, 'kf': 1.5, 'kfs': 1.3},
                    'material': 'steel_4140',
                    'design_safety_factor': 2.0,
                    'shaft_length_mm': 400.0,
                },
            },
        },
    ])
    p1 = _payload(replies[0])
    assert p1['ok'] is True
    assert p1['result']['cut_length_mm'] > 260.0
    assert 'M60' in p1['result']['gcode'] and 'M61' in p1['result']['gcode']

    p2 = _payload(replies[1])
    assert p2['ok'] is True
    assert p2['result']['min_diameter_mm'] > 0.0
    assert p2['result']['passes_design'] is True


def test_mcp_am_build_plate_and_plm_bom_diff(tmp_path):
    old_bom = {
        'part_number': 'ASM-100',
        'revision': 'A',
        'name': 'Actuator',
        'children': [
            {'part_number': 'HSG-01', 'revision': 'A', 'name': 'Housing', 'qty': 1, 'unit_cost_usd': 45.0, 'unit_mass_kg': 0.8},
            {'part_number': 'BOLT-M6', 'revision': 'A', 'name': 'M6 Bolt', 'qty': 4, 'unit_cost_usd': 0.5, 'unit_mass_kg': 0.01, 'make_or_buy': 'buy'},
        ],
    }
    new_bom = {
        'part_number': 'ASM-100',
        'revision': 'B',
        'name': 'Actuator',
        'children': [
            {'part_number': 'HSG-01', 'revision': 'B', 'name': 'Housing', 'qty': 1, 'unit_cost_usd': 42.0, 'unit_mass_kg': 0.75},
            {'part_number': 'BOLT-M6', 'revision': 'A', 'name': 'M6 Bolt', 'qty': 6, 'unit_cost_usd': 0.5, 'unit_mass_kg': 0.01, 'make_or_buy': 'buy'},
        ],
    }
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_am_build_plate',
                'arguments': {
                    'parts': [
                        {'part_id': 'bracket', 'bbox_x_mm': 50.0, 'bbox_y_mm': 40.0, 'bbox_z_mm': 25.0, 'volume_cm3': 18.0, 'quantity': 4},
                    ],
                    'printer': {'x_size_mm': 220.0, 'y_size_mm': 220.0, 'z_height_mm': 200.0, 'process': 'fdm_pla'},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_plm_bom_diff',
                'arguments': {
                    'flatten': old_bom,
                    'diff': {'old_root': old_bom, 'new_root': new_bom, 'eco_id': 'ECO-42', 'description': 'Lighten housing'},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {'name': 'kenforma_plm_bom_diff', 'arguments': {}},
        },
    ])
    p1 = _payload(replies[0])
    assert p1['ok'] is True
    assert p1['result']['total_parts_placed'] == 4
    assert p1['result']['total_plates'] == 1

    p2 = _payload(replies[1])
    assert p2['ok'] is True
    assert p2['flatten']['total_cost_usd'] > 0.0
    assert p2['diff']['eco_id'] == 'ECO-42'
    assert p2['diff']['delta_cost_usd'] < 0.0

    assert _payload(replies[2])['ok'] is False
    assert replies[2]['result']['isError'] is True


def test_zero_occ_qt_llm_import_probe():
    code = (
        'import sys\n'
        'from kenforma.mcp import KenformaMCPServer, TOOL_NAMES\n'
        'from kenforma.mcp.extended_eng_tools import EXTENDED_ENG_TOOL_NAMES\n'
        'assert len(TOOL_NAMES) == 194\n'
        'for n in EXTENDED_ENG_TOOL_NAMES:\n'
        '    assert n in TOOL_NAMES\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL", "openai", "anthropic", "httpx"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout
