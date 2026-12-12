"""End-to-end stdio JSON-RPC 2.0 tests for Sprint 41 MCP v8 tools (44 -> 50 tools)."""

from __future__ import annotations

import io
import json
import subprocess
import sys

from kenforma.mcp import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v8 import TOOLS_V8_NAMES


def _rpc(tmp_path, requests: list[dict]) -> list[dict]:
    srv = KenformaMCPServer(tmp_path, allow_occ=False)
    stdin = io.StringIO('\n'.join(json.dumps(r) for r in requests) + '\n')
    stdout = io.StringIO()
    srv.serve_stdio(stdin=stdin, stdout=stdout)
    return [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]


def _payload(reply: dict) -> dict:
    return json.loads(reply['result']['content'][0]['text'])


def test_stdio_tools_list_includes_all_50_tools(tmp_path):
    replies = _rpc(tmp_path, [{'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}}])
    tools = replies[0]['result']['tools']
    names = {t['name'] for t in tools}
    assert len(tools) == 209
    assert set(TOOL_NAMES) == names
    for name in TOOLS_V8_NAMES:
        assert name in names


def test_mcp_neuber_notch_and_torsion_leaf_spring(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_neuber_notch_strain',
                'arguments': {
                    'ramberg_osgood': {'stress_mpa': 500.0, 'material': 'steel_4140'},
                    'neuber': {'nominal_stress_mpa': 350.0, 'kt': 2.5, 'material': 'steel_4140', 'method': 'neuber'},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_torsion_leaf_spring',
                'arguments': {
                    'mode': 'torsion',
                    'spec': {'wire_diameter_mm': 2.5, 'mean_diameter_mm': 20.0, 'active_coils': 8.0, 'torque_nm': 1.2},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_torsion_leaf_spring',
                'arguments': {
                    'mode': 'leaf',
                    'spec': {
                        'span_mm': 900.0,
                        'leaf_width_mm': 50.0,
                        'leaf_thickness_mm': 8.0,
                        'n_full_leaves': 2,
                        'n_graduated_leaves': 4,
                        'central_load_n': 4000.0,
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 4,
            'method': 'tools/call',
            'params': {'name': 'kenforma_neuber_notch_strain', 'arguments': {}},
        },
    ])
    p1 = _payload(replies[0])
    assert p1['ok'] is True
    assert p1['ramberg_osgood']['total_strain'] > 0.0
    assert p1['neuber']['local_stress_mpa'] > 0.0

    p2 = _payload(replies[1])
    assert p2['ok'] is True
    assert p2['result']['angular_rate_nm_per_deg'] > 0.0

    p3 = _payload(replies[2])
    assert p3['ok'] is True
    assert p3['result']['spring_rate_n_per_mm'] > 0.0

    assert _payload(replies[3])['ok'] is False
    assert replies[3]['result']['isError'] is True


def test_mcp_forming_die_and_cam_setup_sheet(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_forming_die_analysis',
                'arguments': {
                    'mode': 'punching',
                    'spec': {'perimeter_mm': 100.0, 'thickness_mm': 2.0, 'material': 'steel_mild_1018', 'feature_diameter_mm': 20.0},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_forming_die_analysis',
                'arguments': {
                    'mode': 'deep_draw',
                    'spec': {'cup_diameter_mm': 50.0, 'cup_height_mm': 40.0, 'thickness_mm': 1.5, 'material': 'steel_mild_1018'},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_cam_setup_sheet',
                'arguments': {
                    'spec': {
                        'part_number': 'MAN-200',
                        'revision': 'A',
                        'stock_dims_mm': [100.0, 80.0, 30.0],
                        'material': '6061-T6 Aluminum',
                    },
                    'operations': [
                        {
                            'op_number': 10,
                            'name': 'Face',
                            'tool_number': 1,
                            'tool_description': '50mm Face Mill',
                            'spindle_rpm': 4500.0,
                            'feed_rate_mm_min': 1200.0,
                            'cycle_time_s': 45.0,
                        },
                        {
                            'op_number': 20,
                            'name': 'Pocket',
                            'tool_number': 2,
                            'tool_description': '10mm Endmill',
                            'spindle_rpm': 8000.0,
                            'feed_rate_mm_min': 1000.0,
                            'cycle_time_s': 95.0,
                        },
                    ],
                    'batch_qty': 25,
                },
            },
        },
    ])
    p1 = _payload(replies[0])
    assert p1['ok'] is True
    assert p1['result']['total_press_tonnes'] > 0.0

    p2 = _payload(replies[1])
    assert p2['ok'] is True
    assert p2['result']['blank_diameter_mm'] > 50.0

    p3 = _payload(replies[2])
    assert p3['ok'] is True
    assert p3['result']['tool_change_count'] == 1
    assert 'MAN-200' in p3['markdown']


def test_mcp_pump_system_npsh_and_lpbf_process_window(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_pump_system_npsh',
                'arguments': {
                    'pump': {'shutoff_head_m': 45.0, 'head_coeff_k': 0.00025, 'bep_flow_lpm': 250.0},
                    'system': {'static_head_m': 12.0, 'friction_coeff_k': 0.0003},
                    'affinity': {'rpm_ratio': 1.0, 'impeller_dia_ratio': 1.0},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_lpbf_process_window',
                'arguments': {
                    'evaluate': {
                        'laser_power_w': 280.0,
                        'scan_speed_mm_s': 1200.0,
                        'hatch_spacing_mm': 0.14,
                        'layer_thickness_mm': 0.03,
                        'alloy': 'ti6al4v',
                    },
                    'recommend_speed': {
                        'laser_power_w': 280.0,
                        'hatch_spacing_mm': 0.14,
                        'layer_thickness_mm': 0.03,
                        'alloy': 'ti6al4v',
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {'name': 'kenforma_lpbf_process_window', 'arguments': {}},
        },
    ])
    p1 = _payload(replies[0])
    assert p1['ok'] is True
    assert p1['result']['operating_flow_lpm'] > 0.0
    assert p1['result']['cavitation_safe'] is True

    p2 = _payload(replies[1])
    assert p2['ok'] is True
    assert p2['evaluate']['ved_j_mm3'] > 0.0
    assert p2['recommended_scan_speed_mm_s'] > 0.0

    assert _payload(replies[2])['ok'] is False
    assert replies[2]['result']['isError'] is True


def test_zero_occ_qt_llm_import_probe():
    code = (
        'import sys\n'
        'from kenforma.mcp import KenformaMCPServer, TOOL_NAMES\n'
        'from kenforma.mcp.tools_v8 import TOOLS_V8_NAMES\n'
        'assert len(TOOL_NAMES) == 209\n'
        'for n in TOOLS_V8_NAMES:\n'
        '    assert n in TOOL_NAMES\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL", "openai", "anthropic", "httpx"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout
