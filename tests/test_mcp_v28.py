"""Tests for MCP Server v28 tools (Sprint 120 Track 2, 164 -> 170 tools)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from kenforma.mcp.server import TOOL_NAMES, KenformaMCPServer
from kenforma.mcp.tools_v28 import TOOLS_V28_NAMES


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


def test_tools_list_includes_all_170_tools(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    resp = srv.handle_request({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
    tools = resp['result']['tools']
    assert len(tools) == 194
    assert len(TOOL_NAMES) == 194
    names = {t['name'] for t in tools}
    assert names == set(TOOL_NAMES)
    for n in TOOLS_V28_NAMES:
        assert n in names


def test_mcp_harness_3d_nailboard(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_harness_3d_nailboard',
        {
            'segments': [{'segment_id': 'S1', 'waypoints_mm': [[0, 0, 0], [200, 0, 0], [350, 80, 0]]}],
            'wires': [{'wire_id': 'W1', 'awg': 18, 'from_pin': 'J1-1', 'to_pin': 'J2-1', 'segment_ids': ['S1']}],
        },
    )
    assert res['all_bend_radii_ok'] is True
    assert res['n_nailboard_branches'] == 1


def test_mcp_drawing_section_detail(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(srv, 'kenforma_drawing_section_detail', {'mode': 'stepped', 'hatch_pattern': 'ansi31_steel'})
    assert res['n_hatch_lines'] > 20
    assert res['svg_bytes'] > 500


def test_mcp_step_ap242_assembly(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_step_ap242_assembly',
        {
            'part_number': 'ASM-1',
            'name': 'Gearbox',
            'children': [
                {
                    'part_number': 'P-1',
                    'name': 'Housing',
                    'pmi_callouts': [{'callout_id': 'G1', 'characteristic': 'FLATNESS', 'tolerance_mm': 0.02}],
                },
            ],
        },
    )
    assert res['total_nodes'] == 2
    assert res['total_pmi_callouts'] == 1
    assert len(res['canonical_sha256']) == 64


def test_mcp_spatial_hash_clash(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_spatial_hash_clash',
        {
            'aabb_min': [[0, 0, 0], [5, 0, 0], [50, 50, 50]],
            'aabb_max': [[10, 10, 10], [15, 10, 10], [60, 60, 60]],
        },
    )
    assert res['part_count'] == 3
    assert res['n_clash_pairs'] == 1


def test_mcp_step_stream_browse(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    step_txt = (
        'ISO-10303-21;\nHEADER;\n'
        "FILE_SCHEMA(('AP242_MANAGED_MODEL_BASED_3D_ENGINEERING_MIM_LF'));\n"
        'ENDSEC;\nDATA;\n'
        "#10=PRODUCT('P1','Housing','Main housing',(#1));\n"
        "#20=NEXT_ASSEMBLY_USAGE_OCCURRENCE('L1','Link1','',#10,#10,$);\n"
        'ENDSEC;\nEND-ISO-10303-21;\n'
    )
    res = _call_tool(srv, 'kenforma_step_stream_browse', {'step_text': step_txt})
    assert res['total_entities'] == 2
    assert res['n_products'] == 1
    assert res['n_assembly_links'] == 1


def test_mcp_cad_session_replay(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    res = _call_tool(
        srv,
        'kenforma_cad_session_replay',
        {
            'events': [
                {'event_id': 'e1', 'agent_id': 'a1', 'lamport_ts': 1, 'op': 'add_feature', 'target_id': 'Pad', 'payload': {'kind': 'extrude', 'params': {'depth': 10.0}}},
                {'event_id': 'e2', 'agent_id': 'a2', 'lamport_ts': 2, 'op': 'set_param', 'target_id': 'Pad', 'payload': {'name': 'depth', 'value': 14.0}},
            ],
            'n_shuffles': 5,
        },
    )
    assert res['deterministic'] is True
    assert res['runs_verified'] == 6
    assert res['n_features'] == 1


def test_mcp_v28_zero_occ_and_sketch_import_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.mcp.server import TOOL_NAMES\n'
        'from kenforma.mcp.tools_v28 import TOOLS_V28_NAMES\n'
        'assert len(TOOL_NAMES) == 194\n'
        'assert len(TOOLS_V28_NAMES) == 6\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
