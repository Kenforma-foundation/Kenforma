"""End-to-end stdio JSON-RPC 2.0 tests for Sprint 33 MCP v6 advanced manufacturing tools."""

from __future__ import annotations

import io
import json
import subprocess
import sys

from kenforma.mcp import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.advanced_mfg_tools import ADVANCED_MFG_TOOL_NAMES


def _rpc(tmp_path, requests: list[dict]) -> list[dict]:
    srv = KenformaMCPServer(tmp_path, allow_occ=False)
    stdin = io.StringIO('\n'.join(json.dumps(r) for r in requests) + '\n')
    stdout = io.StringIO()
    srv.serve_stdio(stdin=stdin, stdout=stdout)
    return [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]


def _payload(reply: dict) -> dict:
    return json.loads(reply['result']['content'][0]['text'])


def test_stdio_tools_list_includes_all_38_tools(tmp_path):
    replies = _rpc(tmp_path, [{'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}}])
    tools = replies[0]['result']['tools']
    names = {t['name'] for t in tools}
    assert len(tools) == 206
    assert set(TOOL_NAMES) == names
    for name in ADVANCED_MFG_TOOL_NAMES:
        assert name in names


def test_mcp_topology_opt_and_5axis_indexed(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_topology_optimize',
                'arguments': {'nx': 12, 'ny': 4, 'volfrac': 0.5, 'max_iter': 8, 'support': 'mbb_beam'},
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_cam_5axis_indexed',
                'arguments': {
                    'face_normal': [0.0, 0.5, 0.8660254],
                    'config': {'kinematics': 'trunnion_AC'},
                    'facing': {
                        'stock_x_mm': 60.0,
                        'stock_y_mm': 40.0,
                        'top_z_mm': 2.0,
                        'target_z_mm': 0.0,
                        'tool': {'tool_type': 'flat', 'diameter_mm': 12.0, 'flute_length_mm': 25.0, 'flutes': 4},
                        'params': {
                            'spindle_rpm': 6000.0,
                            'feed_rate_mm_min': 800.0,
                            'plunge_rate_mm_min': 200.0,
                            'stepdown_mm': 1.0,
                            'stepover_ratio': 0.6,
                            'clearance_z_mm': 5.0,
                        },
                    },
                },
            },
        },
    ])
    p1 = _payload(replies[0])
    assert p1['ok'] is True
    assert p1['result']['final_compliance'] <= p1['result']['initial_compliance']
    assert p1['result']['iterations'] >= 1

    p2 = _payload(replies[1])
    assert p2['ok'] is True
    assert p2['workplane']['within_limits'] is True
    assert 'G68.2' in p2['facing']['gcode']
    assert p2['facing']['move_count'] > 0


def test_mcp_turning_lathe_od_and_threading(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_cam_turning_lathe',
                'arguments': {
                    'mode': 'od_turning',
                    'spec': {
                        'profile_xz_mm': [[10.0, 0.0], [10.0, -20.0], [15.0, -20.0], [15.0, -40.0]],
                        'stock_diameter_mm': 40.0,
                        'tool': {'kind': 'od_rough', 'nose_radius_mm': 0.8, 'tool_number': 1},
                        'params': {
                            'spindle_rpm': 1200.0,
                            'feed_mm_per_rev': 0.2,
                            'depth_of_cut_mm': 2.0,
                            'finish_allowance_mm': 0.25,
                            'clearance_x_mm': 2.0,
                            'clearance_z_mm': 2.0,
                        },
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_cam_turning_lathe',
                'arguments': {
                    'mode': 'threading',
                    'spec': {
                        'major_diameter_mm': 20.0,
                        'pitch_mm': 2.5,
                        'thread_length_mm': 25.0,
                        'passes': 6,
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {'name': 'kenforma_cam_turning_lathe', 'arguments': {'mode': 'invalid', 'spec': {}}},
        },
    ])
    p1 = _payload(replies[0])
    assert p1['ok'] is True
    assert p1['result']['rough_passes'] >= 1
    assert p1['result']['material_removal_mm3'] > 0.0

    p2 = _payload(replies[1])
    assert p2['ok'] is True
    assert p2['result']['passes'] == 6
    assert 'G32' in p2['result']['gcode'] or 'G76' in p2['result']['gcode']

    assert _payload(replies[2])['ok'] is False
    assert replies[2]['result']['isError'] is True


def test_mcp_exploded_view_and_interference_audit(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_exploded_view',
                'arguments': {
                    'instance_bboxes_mm': {
                        'base': [[0.0, 0.0, 0.0], [50.0, 50.0, 10.0]],
                        'spacer': [[10.0, 10.0, 10.0], [40.0, 40.0, 20.0]],
                        'cap': [[0.0, 0.0, 20.0], [50.0, 50.0, 30.0]],
                    },
                    'gap_mm': 15.0,
                    'progress': 1.0,
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_interference_audit',
                'arguments': {
                    'bboxes_mm': {
                        'part_a': [[0.0, 0.0, 0.0], [20.0, 20.0, 20.0]],
                        'part_b': [[15.0, 0.0, 0.0], [35.0, 20.0, 20.0]],
                        'part_c': [[50.0, 0.0, 0.0], [70.0, 20.0, 20.0]],
                    },
                    'min_required_clearance_mm': 1.0,
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {'name': 'kenforma_interference_audit', 'arguments': {'bboxes_mm': {'only_one': [[0, 0, 0], [1, 1, 1]]}}},
        },
    ])
    p1 = _payload(replies[0])
    assert p1['ok'] is True
    assert len(p1['steps']) >= 1
    assert p1['result']['separated_all_pairs'] is True

    p2 = _payload(replies[1])
    assert p2['ok'] is True
    assert p2['result']['n_interferences'] == 1
    assert p2['result']['passed'] is False

    assert _payload(replies[2])['ok'] is False
    assert replies[2]['result']['isError'] is True


def test_mcp_sheet_nesting_weld_sizing_and_fracture_lefm(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_sheet_nesting',
                'arguments': {
                    'parts': [
                        {'part_id': 'bracket_a', 'width_mm': 120.0, 'height_mm': 80.0, 'quantity': 4},
                        {'part_id': 'gusset_b', 'width_mm': 60.0, 'height_mm': 50.0, 'quantity': 3},
                    ],
                    'stock': {'width_mm': 500.0, 'height_mm': 300.0, 'kerf_mm': 0.5, 'margin_mm': 5.0},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_weld_sizing',
                'arguments': {
                    'mode': 'fillet',
                    'spec': {'leg_size_mm': 6.0, 'weld_length_mm': 100.0, 'shear_load_n': 25000.0, 'electrode': 'E70XX'},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_weld_sizing',
                'arguments': {
                    'mode': 'eccentric_group',
                    'spec': {
                        'segments': [
                            {'x1_mm': 0.0, 'y1_mm': 0.0, 'x2_mm': 0.0, 'y2_mm': 100.0},
                            {'x1_mm': 0.0, 'y1_mm': 100.0, 'x2_mm': 80.0, 'y2_mm': 100.0},
                        ],
                        'leg_size_mm': 6.0,
                        'load_xy_n': [0.0, -15000.0],
                        'load_point_xy_mm': [150.0, 50.0],
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 4,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_fracture_lefm',
                'arguments': {
                    'sif': {'stress_mpa': 180.0, 'crack_length_mm': 3.0, 'plate_width_mm': 100.0, 'material': 'steel_4340'},
                    'paris': {
                        'initial_crack_mm': 1.0,
                        'final_crack_mm': 5.0,
                        'delta_stress_mpa': 120.0,
                        'plate_width_mm': 100.0,
                        'material': 'steel_4340',
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 5,
            'method': 'tools/call',
            'params': {'name': 'kenforma_fracture_lefm', 'arguments': {}},
        },
    ])
    p1 = _payload(replies[0])
    assert p1['ok'] is True
    assert p1['result']['total_parts_placed'] == 7
    assert p1['result']['overall_utilization_pct'] > 0.0

    p2 = _payload(replies[1])
    assert p2['ok'] is True
    assert p2['result']['safety_factor'] > 1.0

    p3 = _payload(replies[2])
    assert p3['ok'] is True
    assert p3['result']['max_throat_stress_mpa'] > 0.0

    p4 = _payload(replies[3])
    assert p4['ok'] is True
    assert p4['sif']['k_i_mpa_sqrt_m'] > 0.0
    assert p4['paris']['cycles_to_failure'] > 0.0

    assert _payload(replies[4])['ok'] is False
    assert replies[4]['result']['isError'] is True


def test_zero_occ_qt_llm_import_probe():
    code = (
        'import sys\n'
        'from kenforma.mcp import KenformaMCPServer, TOOL_NAMES\n'
        'from kenforma.mcp.advanced_mfg_tools import ADVANCED_MFG_TOOL_NAMES\n'
        'assert len(TOOL_NAMES) == 206\n'
        'for n in ADVANCED_MFG_TOOL_NAMES:\n'
        '    assert n in TOOL_NAMES\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL", "openai", "anthropic", "httpx"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout
