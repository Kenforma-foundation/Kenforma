"""Tests for MCP Server v22 tools (Sprint 90 Track 2, 128 -> 134 tools)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from kenforma.mcp.server import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v22 import TOOLS_V22_NAMES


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


def test_tools_list_includes_all_134_tools(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    resp = srv.handle_request({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
    tools = resp['result']['tools']
    assert len(tools) == 194
    assert len(TOOL_NAMES) == 194
    names = {t['name'] for t in tools}
    assert names == set(TOOL_NAMES)
    for n in TOOLS_V22_NAMES:
        assert n in names


def test_mcp_rocket_nozzle_cooling(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(srv, 'kenforma_rocket_nozzle_cooling', {'chamber_pressure_mpa': 6.5})
    assert res['exit_mach'] > 2.5
    assert res['thrust_vac_kn'] > 20.0
    assert res['isp_vac_s'] > 280.0
    assert res['throat_heat_flux_mw_m2'] > 5.0


def test_mcp_hexapod_ik_statics(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_hexapod_ik_statics',
        {'tx_mm': 10.0, 'tz_mm': 15.0, 'rz_deg': 5.0, 'include_workspace': True},
    )
    assert res['is_feasible'] is True
    assert len(res['leg_lengths_mm']) == 6
    assert res['jacobian_condition_number'] < 15.0
    assert res['max_tx_mm'] > 30.0


def test_mcp_composite_delamination(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_composite_delamination',
        {'material': 'im7_8552_epoxy', 'applied_g_i_j_m2': 80.0, 'applied_g_ii_j_m2': 150.0},
    )
    assert 0.0 < res['mode_mixity_ratio'] < 1.0
    assert res['bk_critical_gc_j_m2'] > 100.0
    assert res['cai_allowable_mpa'] > 100.0


def test_mcp_aeroelastic_flutter(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_aeroelastic_flutter',
        {'semi_span_m': 6.0, 'mean_chord_m': 1.2, 'dive_speed_eas_m_s': 120.0},
    )
    assert res['divergence_speed_m_s'] > 100.0
    assert res['flutter_speed_m_s'] > 50.0
    assert res['governing_mode'] in ('static_divergence', 'bending_torsion_flutter', 'control_reversal')


def test_mcp_cleanroom_hvac_iso14644(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_cleanroom_hvac_iso14644',
        {'iso_class': 6, 'length_m': 10.0, 'width_m': 8.0, 'height_m': 3.2},
    )
    assert res['iso_class'] == 6
    assert res['total_supply_m3_s'] > 1.0
    assert res['filter_count_2x4'] >= 1
    assert res['all_cascades_compliant'] is True


def test_mcp_lifecycle_lca_iso14040(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_lifecycle_lca_iso14040',
        {
            'product_name': 'hexapod_stage',
            'items': [
                {'part_id': 'P1', 'material_key': 'aluminum_6061', 'mass_kg': 4.5, 'recycled_content_frac': 0.5},
                {'part_id': 'P2', 'material_key': 'steel_carbon', 'mass_kg': 2.0, 'recycled_content_frac': 0.3},
            ],
        },
    )
    assert res['total_mass_kg'] == 6.5
    assert res['cradle_to_gate_kgco2e'] > 0.0
    assert res['recyclability_rate'] > 0.5
    assert res['cbam_scenarios'] == 3


def test_mcp_v22_zero_occ_and_sketch_import_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.mcp.server import TOOL_NAMES\n'
        'from kenforma.mcp.tools_v22 import TOOLS_V22_NAMES\n'
        'assert len(TOOL_NAMES) == 194\n'
        'assert len(TOOLS_V22_NAMES) == 6\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
