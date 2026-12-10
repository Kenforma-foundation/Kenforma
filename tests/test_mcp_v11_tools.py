"""End-to-end stdio JSON-RPC 2.0 tests for Sprint 51 MCP v11 tools (62 -> 68 tools)."""

from __future__ import annotations

import io
import json
import subprocess
import sys

from kenforma.mcp import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v11 import TOOLS_V11_NAMES


def _rpc(tmp_path, requests: list[dict]) -> list[dict]:
    srv = KenformaMCPServer(tmp_path, allow_occ=False)
    stdin = io.StringIO('\n'.join(json.dumps(r) for r in requests) + '\n')
    stdout = io.StringIO()
    srv.serve_stdio(stdin=stdin, stdout=stdout)
    return [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]


def _payload(reply: dict) -> dict:
    return json.loads(reply['result']['content'][0]['text'])


def test_stdio_tools_list_includes_all_68_tools(tmp_path):
    replies = _rpc(tmp_path, [{'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}}])
    tools = replies[0]['result']['tools']
    names = {t['name'] for t in tools}
    assert len(tools) == 200
    assert set(TOOL_NAMES) == names
    for name in TOOLS_V11_NAMES:
        assert name in names


def test_mcp_hx_and_roll_hydroforming(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_heat_exchanger_sizing',
                'arguments': {
                    'shell_id_mm': 200.0,
                    'tube_od_mm': 16.0,
                    'tube_wall_mm': 1.5,
                    'tube_pitch_mm': 22.0,
                    'tube_length_mm': 1500.0,
                    'baffle_spacing_mm': 120.0,
                    'hot_mass_flow_kg_s': 2.5,
                    'hot_t_in_c': 85.0,
                    'hot_t_out_c': 55.0,
                    'cold_mass_flow_kg_s': 3.0,
                    'cold_t_in_c': 20.0,
                    'cold_t_out_c': 45.0,
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_roll_hydroforming',
                'arguments': {
                    'mode': 'roll_forming',
                    'spec': {
                        'leg_height_mm': 40.0,
                        'thickness_mm': 1.5,
                        'bend_radius_mm': 3.0,
                        'final_angle_deg': 90.0,
                        'station_pitch_mm': 250.0,
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_roll_hydroforming',
                'arguments': {
                    'mode': 'hydroforming',
                    'spec': {
                        'outer_diameter_mm': 60.0,
                        'wall_thickness_mm': 2.0,
                        'tube_length_mm': 400.0,
                        'target_corner_radius_mm': 8.0,
                    },
                },
            },
        },
    ])
    p1 = _payload(replies[0])
    assert p1['ok'] is True
    assert p1['result']['overall_u_w_m2k'] > 0.0

    p2 = _payload(replies[1])
    assert p2['ok'] is True
    assert p2['result']['n_stations'] >= 2

    p3 = _payload(replies[2])
    assert p3['ok'] is True
    assert p3['result']['burst_pressure_mpa'] > p3['result']['yield_pressure_mpa']


def test_mcp_pillow_block_and_supplier_rfq(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_pillow_block_sizing',
                'arguments': {
                    'bearing_od_mm': 52.0,
                    'bearing_width_mm': 22.0,
                    'shaft_height_mm': 50.0,
                    'radial_load_n': 2500.0,
                    'shaft_rpm': 900.0,
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_supplier_rfq_eval',
                'arguments': {
                    'rfq': {
                        'order_qty': 500,
                        'should_cost_usd': 20.0,
                        'quotes': [
                            {
                                'vendor_id': 'V1',
                                'vendor_name': 'Alpha CNC',
                                'part_number': 'BRK-1',
                                'tiers': [{'min_qty': 1, 'unit_price_usd': 30.0}, {'min_qty': 100, 'unit_price_usd': 18.0}],
                                'nre_tooling_usd': 500.0,
                                'avl_status': 'preferred',
                            },
                            {
                                'vendor_id': 'V2',
                                'vendor_name': 'Beta Fab',
                                'part_number': 'BRK-1',
                                'tiers': [{'min_qty': 1, 'unit_price_usd': 28.0}, {'min_qty': 100, 'unit_price_usd': 22.0}],
                                'nre_tooling_usd': 200.0,
                                'avl_status': 'approved',
                            },
                        ],
                    },
                    'sensitivity': {'base_material_usd': 10.0, 'base_labor_usd': 8.0, 'base_overhead_usd': 2.0},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {'name': 'kenforma_supplier_rfq_eval', 'arguments': {}},
        },
    ])
    p1 = _payload(replies[0])
    assert p1['ok'] is True
    assert p1['result']['passes_design'] is True

    p2 = _payload(replies[1])
    assert p2['ok'] is True
    assert p2['rfq']['winner_vendor_id'] == 'V1'
    assert p2['sensitivity']['base_should_cost_usd'] == 20.0

    assert _payload(replies[2])['ok'] is False
    assert replies[2]['result']['isError'] is True


def test_mcp_acoustic_panel_and_graded_lattice(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_acoustic_panel_tl',
                'arguments': {'mode': 'single_panel', 'spec': {'thickness_mm': 3.0, 'material': 'aluminum_6061'}},
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_acoustic_panel_tl',
                'arguments': {
                    'mode': 'double_wall',
                    'spec': {'thickness_1_mm': 12.5, 'thickness_2_mm': 12.5, 'air_gap_mm': 50.0},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_graded_lattice_cost',
                'arguments': {
                    'lattice': {'zones': [[10.0, 0.25], [10.0, 0.45]], 'topology': 'gyroid'},
                    'powder_bed_cost': {'part_volume_cm3': 45.0, 'support_volume_cm3': 6.0, 'build_height_mm': 80.0, 'batch_size': 4},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 4,
            'method': 'tools/call',
            'params': {'name': 'kenforma_graded_lattice_cost', 'arguments': {}},
        },
    ])
    p1 = _payload(replies[0])
    assert p1['ok'] is True
    assert p1['result']['coincidence_freq_hz'] > 0.0

    p2 = _payload(replies[1])
    assert p2['ok'] is True
    assert p2['result']['stc_rating'] > 0

    p3 = _payload(replies[2])
    assert p3['ok'] is True
    assert p3['lattice']['mass_savings_pct'] > 0.0
    assert p3['powder_bed_cost']['unit_part_cost_usd'] > 0.0

    assert _payload(replies[3])['ok'] is False
    assert replies[3]['result']['isError'] is True


def test_zero_occ_qt_llm_import_probe():
    code = (
        'import sys\n'
        'from kenforma.mcp import KenformaMCPServer, TOOL_NAMES\n'
        'from kenforma.mcp.tools_v11 import TOOLS_V11_NAMES\n'
        'assert len(TOOL_NAMES) == 200\n'
        'for n in TOOLS_V11_NAMES:\n'
        '    assert n in TOOL_NAMES\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL", "openai", "anthropic", "httpx"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout
