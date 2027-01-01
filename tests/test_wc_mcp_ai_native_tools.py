"""Wave C PR C1/2 tests: MCP AI-native tool discovery, optimize_part, and diagnose_* wiring."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from kenforma.mcp.server import KenformaMCPServer, TOOL_NAMES
from kenforma.mcp.tool_catalog import classify_tool

_EXPECTED_AI_NATIVE = {
    'inspect_part',
    'render_annotated_views',
    'diagnose_part',
    'diagnose_assembly',
    'optimize_part',
    'run_design_loop',
}

_BOX_PART = (
    "# Classification: UNCONTROLLED\n"
    "from kenforma.color import ColorRegistry\n"
    "from kenforma.part import Material, Part\n"
    "from kenforma.units import UnitSystem, mm\n\n"
    "part = Part(name='box', units=UnitSystem('mm', 'degree'), "
    "material=Material.aluminum(), registry=ColorRegistry())\n"
    "@part.sketch(part.XY_plane)\n"
    "def prof(sk):\n"
    "    sk.polyline([(0*mm, 0*mm), (20*mm, 0*mm), (20*mm, 20*mm), (0*mm, 20*mm)], name='p')\n"
    "    return sk\n"
    "part.extrude(prof, depth=10*mm, name='Pad')\n"
)


def _write_box(ws: Path, name: str = 'box.kenforma') -> Path:
    p = ws / name
    p.write_text(_BOX_PART, encoding='utf-8')
    return p


def _rpc(srv: KenformaMCPServer, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    req: dict[str, Any] = {'jsonrpc': '2.0', 'id': 1, 'method': method}
    if params is not None:
        req['params'] = params
    return srv.handle_request(req)


def _call_tool(srv: KenformaMCPServer, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    resp = _rpc(srv, 'tools/call', {'name': name, 'arguments': arguments})
    assert 'result' in resp, f'Unexpected RPC response: {resp}'
    text = resp['result']['content'][0]['text']
    return json.loads(text)


def test_tools_list_preserves_legacy_count_and_exposes_ai_native_tools(tmp_path: Path) -> None:
    srv = KenformaMCPServer(tmp_path)
    default_resp = _rpc(srv, 'tools/list')
    res = default_resp['result']
    assert len(res['tools']) == len(TOOL_NAMES) == 209
    ai_names = {t['name'] for t in res['ai_native_tools']}
    assert ai_names == _EXPECTED_AI_NATIVE

    opt_in = _rpc(srv, 'tools/list', {'include_ai_native': True})['result']
    opt_names = {t['name'] for t in opt_in['tools']}
    assert len(opt_in['tools']) == 209 + len(_EXPECTED_AI_NATIVE)
    assert _EXPECTED_AI_NATIVE.issubset(opt_names)


def test_tool_catalog_classifies_ai_native_tools() -> None:
    assert classify_tool('inspect_part') == 'cad_core'
    assert classify_tool('render_annotated_views') == 'cad_core'
    assert classify_tool('optimize_part') == 'surfacing_routing_gpu_ai'
    assert classify_tool('run_design_loop') == 'surfacing_routing_gpu_ai'
    assert classify_tool('diagnose_part') == 'cad_core'
    assert classify_tool('diagnose_assembly') == 'cad_core'


def test_mcp_optimize_part_volume_and_clearance(tmp_path: Path) -> None:
    _write_box(tmp_path)
    srv = KenformaMCPServer(tmp_path)

    vol = _call_tool(
        srv,
        'optimize_part',
        {
            'mode': 'volume',
            'path': 'box.kenforma',
            'init_params': {'lx': 20.0, 'ly': 20.0, 'lz': 20.0},
            'target_volume_mm3': 16000.0,
            'max_iter': 20,
            'lr': 0.8,
            'backend': 'numpy',
        },
    )
    assert vol['ok'] is True
    assert vol['mode'] == 'volume'
    assert vol['final_loss'] < vol['initial_loss']
    assert '--param' in vol['cli_params']

    clr = _call_tool(
        srv,
        'optimize_part',
        {
            'mode': 'clearance',
            'init_params': {'dx': 14.0},
            'min_clearance_mm': 2.0,
            'max_iter': 20,
            'lr': 0.8,
            'backend': 'numpy',
        },
    )
    assert clr['ok'] is True
    assert clr['mode'] == 'clearance'
    assert clr['final_loss'] < clr['initial_loss']
    assert clr['best_params']['dx'] > 14.0


def test_mcp_diagnose_and_inspect_tools_and_jail(tmp_path: Path) -> None:
    _write_box(tmp_path)
    srv = KenformaMCPServer(tmp_path)

    diag = _call_tool(srv, 'diagnose_part', {'path': 'box.kenforma'})
    assert diag['ok'] is True
    assert isinstance(diag.get('hints'), list)

    insp = _call_tool(srv, 'inspect_part', {'path': 'box.kenforma'})
    assert insp['ok'] is True
    assert insp['views_base64']

    views = _call_tool(srv, 'render_annotated_views', {'path': 'box.kenforma'})
    assert views['ok'] is True
    assert views['views_base64']

    for tool_name in ('optimize_part', 'diagnose_part', 'diagnose_assembly', 'inspect_part'):
        resp = _rpc(srv, 'tools/call', {'name': tool_name, 'arguments': {'path': '../escape.kenforma'}})
        assert resp['result']['isError'] is True, f'{tool_name} must reject workspace escape'
        payload = json.loads(resp['result']['content'][0]['text'])
        assert payload['ok'] is False
        assert payload['error_type'] == 'WorkspaceJailError'
