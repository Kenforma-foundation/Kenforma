"""Tests for MCP Server v20 tools (Sprint 81 Track 1, 116 -> 122 tools)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from kenforma.mcp.server import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v20 import TOOLS_V20_NAMES


def _call_tool(srv: KenformaMCPServer, name: str, arguments: dict) -> dict:
    resp = srv.handle_request({
        'jsonrpc': '2.0',
        'id': 1,
        'method': 'tools/call',
        'params': {'name': name, 'arguments': arguments},
    })
    assert 'result' in resp, resp
    assert not resp['result'].get('isError'), resp
    return json.loads(resp['result']['content'][0]['text'])


def test_tools_list_includes_all_122_tools(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    resp = srv.handle_request({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
    tools = resp['result']['tools']
    assert len(tools) == 194
    assert len(TOOL_NAMES) == 194
    names = {t['name'] for t in tools}
    assert names == set(TOOL_NAMES)
    for n in TOOLS_V20_NAMES:
        assert n in names


def test_mcp_api579_lbb_and_fad(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    lbb = _call_tool(
        srv,
        'kenforma_api579_lbb_assessment',
        {
            'mode': 'lbb',
            'spec': {
                'cylinder_radius_mm': 250.0,
                'wall_thickness_mm': 12.0,
                'internal_pressure_mpa': 8.0,
                'yield_strength_mpa': 350.0,
                'uts_mpa': 520.0,
                'fracture_toughness_mpa_sqrt_m': 110.0,
            },
        },
    )
    assert lbb['mode'] == 'lbb'
    assert lbb['critical_crack_length_2c_mm'] > lbb['detectable_crack_length_2c_mm']
    assert lbb['lbb_length_ratio'] > 1.0

    fad = _call_tool(
        srv,
        'kenforma_api579_lbb_assessment',
        {
            'mode': 'fad',
            'spec': {
                'crack_type': 'through_wall',
                'wall_thickness_mm': 12.0,
                'crack_half_length_mm': 8.0,
                'primary_membrane_mpa': 120.0,
                'yield_strength_mpa': 350.0,
                'uts_mpa': 520.0,
                'fracture_toughness_mpa_sqrt_m': 90.0,
            },
        },
    )
    assert fad['mode'] == 'fad'
    assert fad['reserve_factor'] > 1.0
    assert fad['is_acceptable'] is True


def test_mcp_copv_autofrettage_opt(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_copv_autofrettage_opt',
        {
            'inner_radius_mm': 160.0,
            'cyl_length_mm': 500.0,
            'polar_boss_radius_mm': 35.0,
            'meop_mpa': 35.0,
            'burst_factor': 2.0,
        },
    )
    assert res['passes_burst'] is True
    assert res['autofrettage_pressure_mpa'] > 35.0
    assert res['pv_over_w_km'] > 10.0


def test_mcp_pem_fuel_cell_stack(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_pem_fuel_cell_stack',
        {
            'n_cells': 120,
            'active_area_cm2': 250.0,
            'current_density_a_cm2': 0.8,
            'include_polarization': True,
        },
    )
    assert res['n_cells'] == 120
    assert res['net_power_kw'] > 10.0
    assert 0.3 < res['efficiency_lhv'] < 0.8
    assert res['polarization_points'] == 9


def test_mcp_grinding_thermal_burn(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_grinding_thermal_burn',
        {
            'material': 'bearing_steel_52100',
            'wheel': 'alumina_a60',
            'wheel_diameter_mm': 300.0,
            'wheel_speed_m_s': 35.0,
            'work_speed_m_min': 18.0,
            'depth_of_cut_mm': 0.015,
            'grinding_width_mm': 20.0,
        },
    )
    assert res['grinding_power_kw'] > 0.0
    assert res['peak_surface_temp_c'] > 22.0
    assert res['dresser_overlap_ratio_ud'] > 0.0


def test_mcp_six_sigma_rty_coq(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_six_sigma_rty_coq',
        {
            'product_name': 'servo_actuator',
            'annual_volume': 5000,
            'steps': [
                {'name': 'cnc_turn', 'first_pass_yield': 0.985, 'opportunities_per_unit': 3},
                {'name': 'grind', 'first_pass_yield': 0.99, 'opportunities_per_unit': 2},
                {'name': 'assembly', 'first_pass_yield': 0.975, 'opportunities_per_unit': 4},
            ],
        },
    )
    assert 0.9 < res['rolled_throughput_yield'] < 0.96
    assert res['total_coq_per_unit_usd'] > 0.0
    assert res['line_sigma_level'] > 2.5


def test_mcp_cad_preflight_gate_watertight_tetrahedron(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    v0 = [0.0, 0.0, 0.0]
    v1 = [10.0, 0.0, 0.0]
    v2 = [0.0, 10.0, 0.0]
    v3 = [0.0, 0.0, 10.0]
    tris = [
        [v0, v2, v1],
        [v0, v1, v3],
        [v1, v2, v3],
        [v2, v0, v3],
    ]
    res = _call_tool(srv, 'kenforma_cad_preflight_gate', {'triangles': tris})
    assert res['n_triangles'] == 4
    assert res['is_watertight'] is True
    assert res['open_boundary_edges'] == 0
    assert res['non_manifold_edges'] == 0
    assert abs(res['signed_volume'] - (1000.0 / 6.0)) < 1e-6


def test_mcp_v20_zero_occ_import_probe() -> None:
    code = (
        'import sys\n'
        'from kenforma.mcp.server import TOOL_NAMES\n'
        'from kenforma.mcp.tools_v20 import TOOLS_V20_NAMES\n'
        'assert len(TOOL_NAMES) == 194\n'
        'assert len(TOOLS_V20_NAMES) == 6\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
