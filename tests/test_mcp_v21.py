"""Tests for MCP Server v21 tools (Sprint 89 Track 1, 122 -> 128 tools)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from kenforma.mcp.server import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v21 import TOOLS_V21_NAMES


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


def test_tools_list_includes_all_128_tools(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    resp = srv.handle_request({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
    tools = resp['result']['tools']
    assert len(tools) == 206
    assert len(TOOL_NAMES) == 206
    names = {t['name'] for t in tools}
    assert names == set(TOOL_NAMES)
    for n in TOOLS_V21_NAMES:
        assert n in names


def test_mcp_bolted_flange_pcc1(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(srv, 'kenforma_bolted_flange_pcc1', {'design_pressure_mpa': 4.0})
    assert res['seating_gasket_stress_mpa'] > res['operating_gasket_stress_mpa'] > 0.0
    assert res['tightening_torque_nm'] > 50.0
    assert res['bolt_yield_sf'] > 1.0


def test_mcp_rotor_campbell_iso1940(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(srv, 'kenforma_rotor_campbell_iso1940', {'operating_rpm': 12000.0})
    assert res['jeffcott_critical_rpm'] > 1000.0
    assert res['forward_critical_1x_rpm'] > res['backward_critical_1x_rpm']
    assert res['permissible_unbalance_g_mm'] > 0.0
    assert res['campbell_points'] == 21


def test_mcp_datum_shift_mmc(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_datum_shift_mmc',
        {
            'feature': {
                'feature_kind': 'internal',
                'nominal_size_mm': 10.0,
                'plus_tol_mm': 0.2,
                'minus_tol_mm': 0.0,
                'position_tol_mm': 0.25,
                'material_condition': 'MMC',
                'actual_mating_size_mm': 10.12,
            },
            'datum': {
                'datum_letter': 'B',
                'feature_kind': 'internal',
                'nominal_size_mm': 20.0,
                'plus_tol_mm': 0.15,
                'minus_tol_mm': 0.0,
                'actual_mating_size_mm': 20.10,
            },
            'measured_position_error_mm': 0.30,
        },
    )
    assert res['bonus_tolerance_mm'] > 0.1
    assert res['datum_shift_mm'] > 0.05
    assert res['passes_position'] is True


def test_mcp_manifold_surge_cavitation(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_manifold_surge_cavitation',
        {'inlet_pressure_mpa': 21.0, 'outlet_pressure_mpa': 4.0},
    )
    assert res['orifice_flow_lpm'] > 10.0
    assert res['peak_surge_pressure_mpa'] > 21.0
    assert res['wall_burst_sf'] > 1.0


def test_mcp_hv_busbar_ampacity(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_hv_busbar_ampacity',
        {'bar_width_mm': 40.0, 'bar_thickness_mm': 5.0, 'rms_current_a': 400.0},
    )
    assert res['steady_temp_c'] > 40.0
    assert res['iec60865_peak_force_n'] > 100.0
    assert res['iec60664_min_clearance_mm'] > 0.0


def test_mcp_fmea_fta_aiag(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    fmea = _call_tool(
        srv,
        'kenforma_fmea_fta_aiag',
        {
            'mode': 'fmea',
            'items': [
                {'item_id': 'F1', 'failure_mode': 'Seal leak', 'severity': 8, 'occurrence': 4, 'detection': 5},
                {'item_id': 'F2', 'failure_mode': 'Label peel', 'severity': 2, 'occurrence': 3, 'detection': 2},
            ],
        },
    )
    assert fmea['total_items'] == 2
    assert fmea['max_rpn'] == 160

    fta = _call_tool(
        srv,
        'kenforma_fmea_fta_aiag',
        {
            'mode': 'fta',
            'tree': {
                'node_id': 'TOP',
                'kind': 'OR',
                'children': [
                    {'node_id': 'E1', 'kind': 'BASIC', 'probability': 1e-4},
                    {
                        'node_id': 'G1',
                        'kind': 'AND',
                        'children': [
                            {'node_id': 'E2', 'kind': 'BASIC', 'probability': 1e-2},
                            {'node_id': 'E3', 'kind': 'BASIC', 'probability': 1e-2},
                        ],
                    },
                ],
            },
        },
    )
    assert fta['n_minimal_cut_sets'] == 2
    assert 'E1' in fta['single_point_failures']
    assert fta['top_event_probability'] > 1e-4


def test_mcp_v21_zero_occ_and_sketch_import_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.mcp.server import TOOL_NAMES\n'
        'from kenforma.mcp.tools_v21 import TOOLS_V21_NAMES\n'
        'assert len(TOOL_NAMES) == 206\n'
        'assert len(TOOLS_V21_NAMES) == 6\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
