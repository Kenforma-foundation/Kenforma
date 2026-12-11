"""End-to-end stdio JSON-RPC 2.0 tests for Sprint 45 MCP v9 tools (50 -> 56 tools)."""

from __future__ import annotations

import io
import json
import subprocess
import sys

from kenforma.mcp import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v9 import TOOLS_V9_NAMES


def _rpc(tmp_path, requests: list[dict]) -> list[dict]:
    srv = KenformaMCPServer(tmp_path, allow_occ=False)
    stdin = io.StringIO('\n'.join(json.dumps(r) for r in requests) + '\n')
    stdout = io.StringIO()
    srv.serve_stdio(stdin=stdin, stdout=stdout)
    return [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]


def _payload(reply: dict) -> dict:
    return json.loads(reply['result']['content'][0]['text'])


def test_stdio_tools_list_includes_all_56_tools(tmp_path):
    replies = _rpc(tmp_path, [{'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}}])
    tools = replies[0]['result']['tools']
    names = {t['name'] for t in tools}
    assert len(tools) == 206
    assert set(TOOL_NAMES) == names
    for name in TOOLS_V9_NAMES:
        assert name in names


def test_mcp_rotordynamics_and_spline_coupling(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_rotordynamics_campbell',
                'arguments': {
                    'spec': {
                        'shaft_length_mm': 500.0,
                        'shaft_diameter_mm': 30.0,
                        'disk_outer_diameter_mm': 180.0,
                        'disk_thickness_mm': 20.0,
                        'operating_rpm': 3000.0,
                    },
                    'n_points': 21,
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_spline_coupling_sizing',
                'arguments': {
                    'mode': 'spline',
                    'spec': {'module_mm': 2.0, 'z_teeth': 20, 'engagement_length_mm': 35.0},
                    'torque_nm': 450.0,
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_spline_coupling_sizing',
                'arguments': {
                    'mode': 'flanged',
                    'spec': {
                        'shaft_diameter_mm': 40.0,
                        'bolt_circle_diameter_mm': 110.0,
                        'bolt_diameter_mm': 12.0,
                        'num_bolts': 6,
                        'flange_thickness_mm': 16.0,
                        'hub_length_mm': 50.0,
                        'key_width_mm': 12.0,
                        'key_height_mm': 8.0,
                    },
                    'torque_nm': 600.0,
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 4,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_spline_coupling_sizing',
                'arguments': {'mode': 'bogus', 'spec': {}, 'torque_nm': 100.0},
            },
        },
    ])
    p1 = _payload(replies[0])
    assert p1['ok'] is True
    assert p1['result']['jeffcott_1st_rpm'] > 0.0

    p2 = _payload(replies[1])
    assert p2['ok'] is True
    assert p2['result']['pitch_diameter_mm'] == 40.0

    p3 = _payload(replies[2])
    assert p3['ok'] is True
    assert p3['result']['min_safety_factor'] > 0.0

    assert _payload(replies[3])['ok'] is False
    assert replies[3]['result']['isError'] is True


def test_mcp_swarf_5axis_and_control_valve(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_swarf_5axis_cam',
                'arguments': {
                    'lower_curve_mm': [[0.0, 0.0, 0.0], [25.0, 0.0, 0.0], [50.0, 0.0, 0.0]],
                    'upper_curve_mm': [[0.0, 2.0, 20.0], [25.0, 3.0, 20.0], [50.0, 2.0, 20.0]],
                    'tool_diameter_mm': 10.0,
                    'flute_length_mm': 30.0,
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_control_valve_cv',
                'arguments': {
                    'mode': 'liquid',
                    'spec': {'flow_rate_m3_hr': 12.0, 'p1_kpa': 600.0, 'p2_kpa': 400.0, 'pv_kpa': 2.34},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_control_valve_cv',
                'arguments': {
                    'mode': 'gas',
                    'spec': {'mass_flow_kg_hr': 500.0, 'p1_kpa': 800.0, 'p2_kpa': 500.0, 't1_k': 300.0},
                },
            },
        },
    ])
    p1 = _payload(replies[0])
    assert p1['ok'] is True
    assert p1['result']['total_path_length_mm'] > 0.0
    assert 'G01' in p1['result']['gcode']

    p2 = _payload(replies[1])
    assert p2['ok'] is True
    assert p2['result']['cv_gpm'] > 0.0

    p3 = _payload(replies[2])
    assert p3['ok'] is True
    assert p3['result']['cv_gpm'] > 0.0


def test_mcp_random_vibration_and_statistical_cpk(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_random_vibration_psd',
                'arguments': {
                    'psd_profile': 'nasa_gevs_14_1grms',
                    'miles': {'fn_hz': 150.0, 'q_factor': 10.0, 'psd_or_w0': 'nasa_gevs_14_1grms'},
                    'steinberg_fatigue': {
                        'fn_hz': 150.0,
                        'sigma_1_mpa': 40.0,
                        'duration_hours': 2.0,
                        's_ref_mpa': 200.0,
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_statistical_tolerance_cpk',
                'arguments': {
                    'contributors': [
                        {'name': 'housing', 'nominal_mm': 50.0, 'plus_tol_mm': 0.10, 'sensitivity': 1.0},
                        {'name': 'shaft', 'nominal_mm': 49.0, 'plus_tol_mm': 0.08, 'sensitivity': -1.0},
                    ],
                    'lsl_mm': 0.75,
                    'usl_mm': 1.25,
                    'n_samples': 5000,
                    'optimize_target_half_tol_mm': 0.10,
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {'name': 'kenforma_random_vibration_psd', 'arguments': {}},
        },
    ])
    p1 = _payload(replies[0])
    assert p1['ok'] is True
    assert p1['psd_profile']['g_rms'] > 0.0
    assert p1['miles']['g_rms_response'] > 0.0
    assert p1['steinberg_fatigue']['cumulative_damage'] >= 0.0

    p2 = _payload(replies[1])
    assert p2['ok'] is True
    assert p2['result']['cpk'] > 1.0
    assert p2['allocation']['feasible'] is True

    assert _payload(replies[2])['ok'] is False
    assert replies[2]['result']['isError'] is True


def test_zero_occ_qt_llm_import_probe():
    code = (
        'import sys\n'
        'from kenforma.mcp import KenformaMCPServer, TOOL_NAMES\n'
        'from kenforma.mcp.tools_v9 import TOOLS_V9_NAMES\n'
        'assert len(TOOL_NAMES) == 206\n'
        'for n in TOOLS_V9_NAMES:\n'
        '    assert n in TOOL_NAMES\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL", "openai", "anthropic", "httpx"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout
