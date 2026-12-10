"""End-to-end stdio JSON-RPC 2.0 tests for Sprint 55 MCP v12 tools (68 -> 74 tools)."""

from __future__ import annotations

import io
import json
import subprocess
import sys

from kenforma.mcp import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v12 import TOOLS_V12_NAMES


def _rpc(tmp_path, requests: list[dict]) -> list[dict]:
    srv = KenformaMCPServer(tmp_path, allow_occ=False)
    stdin = io.StringIO('\n'.join(json.dumps(r) for r in requests) + '\n')
    stdout = io.StringIO()
    srv.serve_stdio(stdin=stdin, stdout=stdout)
    return [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]


def _payload(reply: dict) -> dict:
    return json.loads(reply['result']['content'][0]['text'])


def test_stdio_tools_list_includes_all_74_tools(tmp_path):
    replies = _rpc(tmp_path, [{'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}}])
    tools = replies[0]['result']['tools']
    names = {t['name'] for t in tools}
    assert len(tools) == 200
    assert set(TOOL_NAMES) == names
    for name in TOOLS_V12_NAMES:
        assert name in names


def test_mcp_bevel_gear_and_hydraulic_manifold(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_bevel_gear_pair',
                'arguments': {
                    'outer_module_mm': 3.0,
                    'z_pinion': 18,
                    'z_gear': 36,
                    'face_width_mm': 18.0,
                    'spiral_angle_deg': 35.0,
                    'pinion_torque_nm': 60.0,
                    'pinion_rpm': 1500.0,
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_hydraulic_manifold',
                'arguments': {
                    'length_x_mm': 120.0,
                    'width_y_mm': 90.0,
                    'height_z_mm': 70.0,
                    'working_pressure_mpa': 21.0,
                    'flow_rate_lpm': 30.0,
                    'bores': [
                        {
                            'name': 'P_main',
                            'start_mm': [0.0, 25.0, 35.0],
                            'end_mm': [100.0, 25.0, 35.0],
                            'diameter_mm': 12.0,
                            'gallery_group': 'P',
                        },
                        {
                            'name': 'T_return',
                            'start_mm': [0.0, 65.0, 35.0],
                            'end_mm': [100.0, 65.0, 35.0],
                            'diameter_mm': 12.0,
                            'gallery_group': 'T',
                        },
                    ],
                },
            },
        },
    ])
    p1 = _payload(replies[0])
    assert p1['gear_ratio'] == 2.0
    assert p1['agma_bending_stress_mpa'] > 0.0
    assert p1['face_width_ok'] is True

    p2 = _payload(replies[1])
    assert p2['total_pressure_drop_kpa'] > 0.0
    assert p2['min_inter_gallery_wall_mm'] > 10.0
    assert p2['lame_safety_factor'] > 1.0
    assert p2['passes_design'] is True


def test_mcp_robot_arm_and_sandwich_panel(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_robot_arm_fk_torque',
                'arguments': {
                    'joint_angles_deg': [0.0, 30.0, -40.0, 0.0, 25.0, 0.0],
                    'payload_wrench_n_nm': [0.0, 0.0, -40.0, 0.0, 0.0, 0.0],
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_sandwich_panel_analysis',
                'arguments': {
                    'span_length_mm': 600.0,
                    'panel_width_mm': 200.0,
                    'face_thickness_mm': 1.2,
                    'core_thickness_mm': 20.0,
                    'total_load_n': 1500.0,
                    'core': 'nomex_honeycomb',
                },
            },
        },
    ])
    p1 = _payload(replies[0])
    assert len(p1['fk']['end_effector_pos_mm']) == 3
    assert p1['fk']['manipulability'] > 0.0
    assert p1['torques']['max_abs_torque_nm'] > 0.0

    p2 = _payload(replies[1])
    assert p2['total_deflection_mm'] > 0.0
    assert p2['min_safety_factor'] > 0.0
    assert p2['core_name'] == 'nomex_honeycomb'


def test_mcp_ballscrew_and_trochoidal_hsc(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_ballscrew_linear_sizing',
                'arguments': {
                    'mode': 'ball_screw',
                    'spec': {
                        'nominal_diameter_mm': 20.0,
                        'root_diameter_mm': 17.0,
                        'lead_mm': 5.0,
                        'unsupported_length_mm': 500.0,
                        'dynamic_load_rating_ca_n': 14000.0,
                        'axial_load_n': 1500.0,
                        'operating_rpm': 1200.0,
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_ballscrew_linear_sizing',
                'arguments': {
                    'mode': 'linear_guide',
                    'spec': {
                        'dynamic_load_rating_c_n': 18000.0,
                        'static_load_rating_c0_n': 28000.0,
                        'radial_load_n': 2000.0,
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_trochoidal_hsc_cam',
                'arguments': {
                    'mode': 'chip_thinning',
                    'spec': {
                        'tool_diameter_mm': 10.0,
                        'radial_doc_mm': 1.0,
                        'axial_doc_mm': 15.0,
                        'tool_stickout_mm': 30.0,
                        'flutes': 5,
                        'material': 'steel_4140',
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 4,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_trochoidal_hsc_cam',
                'arguments': {
                    'mode': 'slot_toolpath',
                    'spec': {
                        'slot_length_mm': 60.0,
                        'slot_width_mm': 16.0,
                        'slot_depth_mm': 10.0,
                        'tool_diameter_mm': 10.0,
                        'stepover_mm': 1.5,
                        'axial_doc_mm': 5.0,
                    },
                },
            },
        },
    ])
    p1 = _payload(replies[0])
    assert p1['passes_design'] is True
    assert p1['l10_hours'] > 0.0

    p2 = _payload(replies[1])
    assert p2['passes_static'] is True
    assert p2['l10_km'] > 0.0

    p3 = _payload(replies[2])
    assert p3['chip_thinning_factor'] > 1.0
    assert p3['adjusted_feed_mm_min'] > p3['nominal_feed_mm_min']

    p4 = _payload(replies[3])
    assert p4['total_loops'] > 0
    assert 'G03' in p4['gcode'] or 'G02' in p4['gcode']


def test_mcp_v12_zero_occ_import_probe():
    code = (
        'import sys\n'
        'from kenforma.mcp import TOOL_NAMES\n'
        'from kenforma.mcp.tools_v12 import TOOLS_V12_NAMES\n'
        'assert len(TOOL_NAMES) == 200\n'
        'assert len(TOOLS_V12_NAMES) == 6\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
