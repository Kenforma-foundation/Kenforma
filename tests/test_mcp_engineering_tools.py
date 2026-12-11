"""End-to-end stdio JSON-RPC 2.0 tests for Sprint 21 MCP v4 engineering tools."""

from __future__ import annotations

import io
import json
import subprocess
import sys

import pytest

from kenforma.mcp import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.engineering_tools import ENGINEERING_TOOL_NAMES


def _rpc_roundtrip(tmp_path, requests: list[dict]) -> list[dict]:
    srv = KenformaMCPServer(tmp_path, allow_occ=False)
    stdin = io.StringIO('\n'.join(json.dumps(r) for r in requests) + '\n')
    stdout = io.StringIO()
    srv.serve_stdio(stdin=stdin, stdout=stdout)
    return [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]


def _tool_payload(reply: dict) -> dict:
    return json.loads(reply['result']['content'][0]['text'])


def test_stdio_tools_list_includes_all_23_tools(tmp_path):
    replies = _rpc_roundtrip(tmp_path, [
        {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}},
    ])
    tools = replies[0]['result']['tools']
    names = {t['name'] for t in tools}
    assert len(tools) == 206
    assert set(TOOL_NAMES) == names
    for name in ENGINEERING_TOOL_NAMES:
        assert name in names


def test_mcp_tolerance_stackup_and_bonus(tmp_path):
    replies = _rpc_roundtrip(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_tolerance_stackup',
                'arguments': {
                    'dimensions': [
                        {'name': 'housing', 'nominal_mm': 50.0, 'plus_tol_mm': 0.15, 'minus_tol_mm': 0.15, 'sign': 1},
                        {'name': 'gear_1', 'nominal_mm': 24.0, 'plus_tol_mm': 0.08, 'minus_tol_mm': 0.08, 'sign': -1},
                        {'name': 'gear_2', 'nominal_mm': 24.0, 'plus_tol_mm': 0.08, 'minus_tol_mm': 0.08, 'sign': -1},
                    ],
                    'spec_min_mm': 1.75,
                    'spec_max_mm': 2.25,
                    'seed': 42,
                    'samples': 2000,
                    'bonus': {
                        'feature_type': 'hole',
                        'mmc_or_lmc': 'MMC',
                        'feature_size_mm': 10.12,
                        'mmc_size_mm': 10.0,
                        'lmc_size_mm': 10.2,
                        'geometric_tol_mm': 0.10,
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {'name': 'kenforma_tolerance_stackup', 'arguments': {}},
        },
    ])
    p1 = _tool_payload(replies[0])
    assert p1['ok'] is True
    assert p1['stackup']['worst_case']['pass'] is False
    assert p1['stackup']['rss']['pass'] is True
    assert p1['bonus']['virtual_condition_mm'] == pytest.approx(9.90)

    p2 = _tool_payload(replies[1])
    assert p2['ok'] is False
    assert replies[1]['result']['isError'] is True


def test_mcp_mass_properties_box_and_assembly(tmp_path):
    replies = _rpc_roundtrip(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_mass_properties',
                'arguments': {
                    'mode': 'box',
                    'spec': {'dx_mm': 100.0, 'dy_mm': 50.0, 'dz_mm': 20.0, 'density_kg_m3': 2700.0},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_mass_properties',
                'arguments': {
                    'mode': 'assembly',
                    'components': [
                        {
                            'name': 'base',
                            'mode': 'box',
                            'spec': {'dx_mm': 100.0, 'dy_mm': 100.0, 'dz_mm': 10.0, 'density_kg_m3': 2700.0},
                            'translation_mm': [0.0, 0.0, 0.0],
                        },
                        {
                            'name': 'post',
                            'mode': 'cylinder',
                            'spec': {'radius_mm': 10.0, 'height_mm': 40.0, 'density_kg_m3': 7850.0},
                            'translation_mm': [0.0, 0.0, 25.0],
                        },
                    ],
                },
            },
        },
    ])
    p1 = _tool_payload(replies[0])
    assert p1['ok'] is True
    assert p1['mass_properties']['mass_kg'] == pytest.approx(0.27, abs=1e-6)

    p2 = _tool_payload(replies[1])
    assert p2['ok'] is True
    assert p2['n_components'] == 2
    assert p2['mass_properties']['mass_kg'] > 0.27


def test_mcp_fatigue_and_bolts(tmp_path):
    replies = _rpc_roundtrip(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_fatigue_and_bolts',
                'arguments': {
                    'fatigue': {
                        'material': 'steel_4140',
                        'correction': 'goodman',
                        'blocks': [
                            {'name': 'cruise', 'sigma_max_mpa': 200.0, 'sigma_min_mpa': -200.0, 'applied_cycles': 1e5},
                        ],
                    },
                    'bolted_joint': {
                        'bolt_diameter_mm': 10.0,
                        'grip_length_mm': 20.0,
                        'preload_n': 25000.0,
                        'external_tensile_n': 5000.0,
                        'external_shear_n': 2000.0,
                    },
                },
            },
        },
    ])
    p = _tool_payload(replies[0])
    assert p['ok'] is True
    assert 'fatigue' in p and 'bolted_joint' in p
    assert p['bolted_joint']['separation_safety_factor'] > 1.0


def test_mcp_design_power_transmission_all_three_kinds(tmp_path):
    replies = _rpc_roundtrip(tmp_path, [
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_design_power_transmission',
                'arguments': {
                    'kind': 'gear_pair',
                    'spec': {'module_mm': 2.0, 'z1': 20, 'z2': 40, 'face_width_mm': 20.0, 'torque_nm': 50.0},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 2,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_design_power_transmission',
                'arguments': {
                    'kind': 'compression_spring',
                    'spec': {
                        'wire_diameter_mm': 2.0,
                        'mean_diameter_mm': 16.0,
                        'active_coils': 8.0,
                        'free_length_mm': 50.0,
                        'load_n': 100.0,
                    },
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 3,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_design_power_transmission',
                'arguments': {
                    'kind': 'bearing_l10',
                    'spec': {'dynamic_rating_kn': 25.0, 'equivalent_load_kn': 5.0, 'rpm': 1500.0, 'bearing_type': 'ball'},
                },
            },
        },
        {
            'jsonrpc': '2.0',
            'id': 4,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_design_power_transmission',
                'arguments': {'kind': 'belt', 'spec': {}},
            },
        },
    ])
    assert _tool_payload(replies[0])['ok'] is True
    assert _tool_payload(replies[0])['result']['gear_ratio'] == pytest.approx(2.0)
    assert _tool_payload(replies[1])['ok'] is True
    assert _tool_payload(replies[1])['result']['spring_index_c'] == pytest.approx(8.0)
    assert _tool_payload(replies[2])['ok'] is True
    assert _tool_payload(replies[2])['result']['l10_million_revs'] == pytest.approx(125.0)
    assert _tool_payload(replies[3])['ok'] is False


def test_zero_occ_qt_llm_import_probe():
    code = (
        'import sys\n'
        'from kenforma.mcp import KenformaMCPServer, TOOL_NAMES\n'
        'from kenforma.mcp.engineering_tools import ENGINEERING_TOOL_NAMES\n'
        'assert len(TOOL_NAMES) == 206\n'
        'for n in ENGINEERING_TOOL_NAMES:\n'
        '    assert n in TOOL_NAMES\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL", "openai", "anthropic", "httpx"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout
