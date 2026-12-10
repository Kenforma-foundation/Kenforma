"""End-to-end stdio JSON-RPC 2.0 tests for Sprint 71 MCP v17 tools (98 -> 104 tools)."""

from __future__ import annotations

import io
import json
import math
import subprocess
import sys

from kenforma.mcp import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v17 import TOOLS_V17_NAMES


def _rpc(tmp_path, requests: list[dict]) -> list[dict]:
    srv = KenformaMCPServer(tmp_path, allow_occ=False)
    stdin = io.StringIO('\n'.join(json.dumps(r) for r in requests) + '\n')
    stdout = io.StringIO()
    srv.serve_stdio(stdin=stdin, stdout=stdout)
    return [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]


def _payload(reply: dict) -> dict:
    return json.loads(reply['result']['content'][0]['text'])


def test_stdio_tools_list_includes_all_104_tools(tmp_path):
    replies = _rpc(tmp_path, [{'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}}])
    tools = replies[0]['result']['tools']
    names = {t['name'] for t in tools}
    assert len(tools) == 194
    assert set(TOOL_NAMES) == names
    for name in TOOLS_V17_NAMES:
        assert name in names


def test_mcp_optics_servo_and_cfrp_3dp(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_optical_lens_raytrace',
                'arguments': {'diameter_mm': 50.0, 'center_thickness_mm': 10.0, 'r1_mm': 100.0, 'r2_mm': -100.0},
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_hydraulic_servo_bw',
                'arguments': {
                    'bore_diameter_mm': 50.0,
                    'rod_diameter_mm': 25.0,
                    'stroke_mm': 150.0,
                    'moving_mass_kg': 20.0,
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_cfrp_3dp_layup',
                'arguments': {'part_length_mm': 120.0, 'part_width_mm': 30.0, 'material_preset': 'carbon_onyx'},
            },
        },
    ])
    p1 = _payload(replies[0])
    assert p1['efl_mm'] > 50.0
    assert abs(p1['abcd_determinant'] - 1.0) < 1e-9

    p2 = _payload(replies[1])
    assert p2['natural_freq_hz'] > 10.0
    assert p2['effective_bulk_modulus_mpa'] > 0.0

    p3 = _payload(replies[2])
    assert p3['ex_flexural_gpa'] > 5.0
    assert p3['total_cost_usd'] > 0.0


def test_mcp_dfmea_fault_tree_adhesive_and_cmm(tmp_path):
    circle_pts = [[25.0 * math.cos(2.0 * math.pi * i / 20), 25.0 * math.sin(2.0 * math.pi * i / 20)] for i in range(20)]
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_dfmea_fault_tree',
                'arguments': {
                    'mode': 'dfmea',
                    'spec': {
                        'assembly_name': 'ServoValve',
                        'items': [
                            {
                                'item_id': 'FM-1',
                                'component': 'Spool',
                                'failure_mode': 'Jam',
                                'effect': 'Loss of control',
                                'severity': 9,
                                'occurrence': 3,
                                'detection': 5,
                            }
                        ],
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_dfmea_fault_tree',
                'arguments': {
                    'mode': 'fault_tree',
                    'spec': {
                        'root': {
                            'name': 'TopFail',
                            'gate': 'AND',
                            'children': [
                                {'name': 'A', 'gate': 'BASIC', 'probability': 0.01},
                                {'name': 'B', 'gate': 'BASIC', 'probability': 0.02},
                            ],
                        }
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_adhesive_lap_joint',
                'arguments': {
                    'mode': 'lap',
                    'spec': {
                        'overlap_length_mm': 25.0,
                        'bond_width_mm': 25.0,
                        'adherend1_thickness_mm': 2.0,
                        'adhesive_thickness_mm': 0.2,
                        'applied_load_n': 4000.0,
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 4,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_cmm_form_error',
                'arguments': {'mode': 'roundness', 'points': circle_pts, 'tolerance_mm': 0.05},
            },
        },
    ])
    p1 = _payload(replies[0])
    assert p1['top_risk_id'] == 'FM-1'
    assert p1['priority_counts_before']['H'] == 1

    p2 = _payload(replies[1])
    assert abs(p2['top_probability_exact'] - 0.0002) < 1e-12

    p3 = _payload(replies[2])
    assert p3['volkersen_scf'] > 1.0
    assert p3['governing_sf'] > 0.0

    p4 = _payload(replies[3])
    assert p4['passes_tolerance'] is True
    assert p4['roundness_error_mm'] < 1e-6


def test_mcp_v17_zero_occ_import_probe():
    code = (
        'import sys\n'
        'from kenforma.mcp import TOOL_NAMES\n'
        'from kenforma.mcp.tools_v17 import TOOLS_V17_NAMES\n'
        'assert len(TOOL_NAMES) == 194\n'
        'assert len(TOOLS_V17_NAMES) == 6\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
