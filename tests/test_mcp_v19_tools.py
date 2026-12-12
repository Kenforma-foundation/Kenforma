"""End-to-end stdio JSON-RPC 2.0 tests for Sprint 80 MCP v19 tools (110 -> 116 tools)."""

from __future__ import annotations

import io
import json
import subprocess
import sys

from kenforma.mcp import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v19 import TOOLS_V19_NAMES


def _rpc(tmp_path, requests: list[dict]) -> list[dict]:
    srv = KenformaMCPServer(tmp_path, allow_occ=False)
    stdin = io.StringIO('\n'.join(json.dumps(r) for r in requests) + '\n')
    stdout = io.StringIO()
    srv.serve_stdio(stdin=stdin, stdout=stdout)
    return [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]


def _payload(reply: dict) -> dict:
    return json.loads(reply['result']['content'][0]['text'])


def test_stdio_tools_list_includes_all_116_tools(tmp_path):
    replies = _rpc(tmp_path, [{'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}}])
    tools = replies[0]['result']['tools']
    names = {t['name'] for t in tools}
    assert len(tools) == 209
    assert set(TOOL_NAMES) == names
    for name in TOOLS_V19_NAMES:
        assert name in names


def test_mcp_flexure_copv_and_parabolic_dish(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {'name': 'kenforma_flexure_stage_sizing', 'arguments': {'target_stroke_mm': 0.20}},
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_copv_netting_vessel',
                'arguments': {
                    'inner_radius_mm': 150.0,
                    'cyl_length_mm': 500.0,
                    'polar_boss_radius_mm': 30.0,
                    'meop_mpa': 35.0,
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {'name': 'kenforma_parabolic_dish_rf', 'arguments': {'dish_diameter_mm': 1200.0, 'frequency_ghz': 12.0}},
        },
    ])
    p1 = _payload(replies[0])
    assert p1['passes_design'] is True
    assert p1['first_resonant_freq_hz'] > 100.0

    p2 = _payload(replies[1])
    assert p2['helical_thickness_mm'] > 0.0 and p2['hoop_thickness_mm'] > 0.0

    p3 = _payload(replies[2])
    assert p3['net_gain_dbi'] > 35.0
    assert p3['wind_overturning_moment_nm'] > 0.0


def test_mcp_subsea_gage_rr_gum_and_cubesat(tmp_path):
    replies = _rpc(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_subsea_hull_implosion',
                'arguments': {
                    'mode': 'pressure_hull',
                    'spec': {
                        'geometry': 'sphere',
                        'outer_diameter_mm': 600.0,
                        'wall_thickness_mm': 22.0,
                        'material': 'ti_6al_4v',
                        'operating_depth_m': 2000.0,
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_gage_rr_gum_budget',
                'arguments': {
                    'mode': 'gum',
                    'spec': {
                        'components': [
                            {'name': 'Cal', 'value': 0.005},
                            {'name': 'Res', 'value': 0.002},
                        ],
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {'name': 'kenforma_cubesat_6u_sizing', 'arguments': {'orbit_altitude_km': 550.0}},
        },
    ])
    p1 = _payload(replies[0])
    assert p1['governing_collapse_mpa'] > p1['operating_pressure_mpa']

    p2 = _payload(replies[1])
    assert p2['expanded_uncertainty_u'] > p2['combined_standard_uncertainty_uc'] > 0.0

    p3 = _payload(replies[2])
    assert p3['passes_design'] is True
    assert len(p3['bom']) == 8


def test_mcp_v19_zero_occ_import_probe():
    code = (
        'import sys\n'
        'from kenforma.mcp import TOOL_NAMES\n'
        'from kenforma.mcp.tools_v19 import TOOLS_V19_NAMES\n'
        'assert len(TOOL_NAMES) == 209\n'
        'assert len(TOOLS_V19_NAMES) == 6\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
