"""
tests/test_mcp_server.py
========================
Tests for RFC-3: ``Part.to_semantic_graph()`` and the headless stdio
JSON-RPC 2.0 ``kenforma mcp`` server.

Plain-tier tests cover the semantic graph schema, JSON-RPC 2.0 stdio
framing, workspace jail path-traversal refusal, atomic rollback on bad
``kenforma_patch_source``, sandbox sessions, and #2715 governance.
``@pytest.mark.occ`` tests cover ``with_occ=True``, ``kenforma_verify_brep``,
and ``kenforma_export`` (including the ``allow_itar=False`` gate).
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.geometry.semantic_graph import SCHEMA_VERSION, to_semantic_graph
from kenforma.mcp import (
    MCP_PROTOCOL_VERSION,
    TOOL_NAMES,
    KenformaMCPServer,
    WorkspaceJail,
    WorkspaceJailError,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


_VALID_PART_SRC = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='mcp_box',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
w = 40.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane)
def base_sk(sk):
    sk.polyline([(zero, zero), (w, zero), (w, w), (zero, w)], name='outline')
    return sk

part.extrude(base_sk, depth=20.0 * mm, name='Base')
"""

_ITAR_PART_SRC = """\
# Classification: ITAR
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='itar_box',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
w = 20.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane)
def base_sk(sk):
    sk.polyline([(zero, zero), (w, zero), (w, w), (zero, w)], name='outline')
    return sk

part.extrude(base_sk, depth=10.0 * mm, name='Base')
"""

_BLANK_DRAWING_SRC = """\
from kenforma.drawing import Drawing, Sheet, DrawingMetadata

d = Drawing(
    sheet=Sheet.A(scale='1:1'),
    metadata=DrawingMetadata(title='MCP Blank Sheet'),
)
"""


def _build_sample_part() -> Part:
    part = Part(
        name='sample_graph',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    side = 40.0 * mm
    zero = 0.0 * mm

    @part.sketch(part.XY_plane)
    def pad_sk(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    part.extrude(pad_sk, depth=10.0 * mm, name='Pad')
    part.fillet(part.named_face('Pad.top'), radius=2.0 * mm, name='TopRound')
    return part


# ── Part.to_semantic_graph() ─────────────────────────────────────────────────

class TestSemanticGraph:

    def test_schema_and_dag_structure(self):
        part = _build_sample_part()
        graph = part.to_semantic_graph()
        assert graph['schema_version'] == SCHEMA_VERSION == 1
        assert graph['target_kind'] == 'part'
        assert graph['part']['name'] == 'sample_graph'
        assert graph['n_features'] == 3

        by_name = {f['name']: f for f in graph['features']}
        assert set(by_name) == {'pad_sk', 'Pad', 'TopRound'}
        assert 'pad_sk' in by_name['Pad']['parents']
        assert 'Pad' in by_name['TopRound']['parents']
        assert by_name['Pad']['params_si']['depth_si'] == pytest.approx(0.01)
        assert by_name['TopRound']['params_si']['radius_si'] == pytest.approx(0.002)

        assert len(graph['sketches']) == 1
        sk = graph['sketches'][0]
        assert sk['name'] == 'pad_sk'
        assert sk['dof'] == 0
        assert sk['fully_defined'] is True

        face_ids = {f['identifier'] for f in graph['faces']}
        assert 'Pad.top' in face_ids
        assert 'Pad.bottom' in face_ids

        geom = graph['geometry']
        assert geom['volume_kind'] == 'aabb'
        assert geom['aabb_volume_si'] > 0.0
        assert 'brep_invariants' not in geom

        # Strictly JSON-serializable
        parsed = json.loads(json.dumps(graph))
        assert parsed['schema_version'] == 1

    def test_frozen_features_flagged(self):
        part = _build_sample_part()
        part.freeze(after='Pad')
        graph = to_semantic_graph(part)
        by_name = {f['name']: f for f in graph['features']}
        assert graph['part']['freeze_after'] == 'Pad'
        assert by_name['pad_sk']['frozen'] is True
        assert by_name['Pad']['frozen'] is True
        assert by_name['TopRound']['frozen'] is False


# ── Workspace Jail ───────────────────────────────────────────────────────────

class TestWorkspaceJail:

    def test_allows_paths_inside_workspace(self, tmp_path: Path):
        jail = WorkspaceJail(tmp_path)
        sub = tmp_path / 'parts' / 'a.kenforma'
        sub.parent.mkdir(parents=True)
        sub.write_text('# ok\n', encoding='utf-8')
        assert jail.resolve('parts/a.kenforma') == sub.resolve()

    def test_rejects_parent_traversal_and_absolute_escape(self, tmp_path: Path):
        jail = WorkspaceJail(tmp_path)
        with pytest.raises(WorkspaceJailError):
            jail.resolve('../outside.kenforma')
        with pytest.raises(WorkspaceJailError):
            jail.resolve('/etc/passwd')

    def test_rejects_symlink_escape(self, tmp_path: Path):
        outside = tmp_path.parent / f'{tmp_path.name}_outside.kenforma'
        outside.write_text('# secret\n', encoding='utf-8')
        try:
            link = tmp_path / 'escape_link.kenforma'
            link.symlink_to(outside)
            jail = WorkspaceJail(tmp_path)
            with pytest.raises(WorkspaceJailError):
                jail.resolve('escape_link.kenforma')
        finally:
            outside.unlink(missing_ok=True)


# ── JSON-RPC 2.0 Stdio Protocol & Tools ──────────────────────────────────────

class TestMCPProtocolAndTools:

    def test_initialize_list_ping_and_errors(self, tmp_path: Path):
        server = KenformaMCPServer(tmp_path)

        init = server.handle_request({
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'initialize',
            'params': {},
        })
        assert init is not None
        assert init['result']['protocolVersion'] == MCP_PROTOCOL_VERSION
        assert init['result']['serverInfo']['name'] == 'kenforma-mcp'

        # Notification returns None
        notif = server.handle_request({
            'jsonrpc': '2.0',
            'method': 'notifications/initialized',
        })
        assert notif is None

        ping = server.handle_request({'jsonrpc': '2.0', 'id': 2, 'method': 'ping'})
        assert ping == {'jsonrpc': '2.0', 'id': 2, 'result': {}}

        listed = server.handle_request({'jsonrpc': '2.0', 'id': 3, 'method': 'tools/list'})
        names = tuple(t['name'] for t in listed['result']['tools'])
        assert names == TOOL_NAMES
        assert len(names) == len(TOOL_NAMES)

        # Unknown method
        unknown = server.handle_request({'jsonrpc': '2.0', 'id': 4, 'method': 'no/such'})
        assert unknown['error']['code'] == -32601

        # Malformed JSON over serve_stdio
        in_buf = io.StringIO('not-json\n{"jsonrpc":"2.0","id":5,"method":"ping"}\n')
        out_buf = io.StringIO()
        assert server.serve_stdio(in_buf, out_buf) == 0
        lines = [json.loads(line) for line in out_buf.getvalue().splitlines() if line]
        assert lines[0]['error']['code'] == -32700
        assert lines[1] == {'jsonrpc': '2.0', 'id': 5, 'result': {}}

    def test_check_semantic_graph_and_query_faces(self, tmp_path: Path):
        part_file = tmp_path / 'box.kenforma'
        part_file.write_text(_VALID_PART_SRC, encoding='utf-8')
        server = KenformaMCPServer(tmp_path, allow_occ=False)

        chk = server.call_tool('kenforma_check', {'path': 'box.kenforma'})
        assert chk['ok'] is True
        assert chk['exit_code'] == 0
        assert chk['n_features'] == 2

        sg = server.call_tool('kenforma_semantic_graph', {'path': 'box.kenforma'})
        assert sg['ok'] is True
        assert sg['graph']['schema_version'] == 1
        assert sg['graph']['n_features'] == 2

        faces = server.call_tool(
            'kenforma_query_faces',
            {'path': 'box.kenforma', 'status': 'active', 'feature': 'Base'},
        )
        assert faces['ok'] is True
        ids = {f['identifier'] for f in faces['faces']}
        assert {'Base.top', 'Base.bottom'}.issubset(ids)

        # Path traversal refused in-band via tools/call
        resp = server.handle_request({
            'jsonrpc': '2.0',
            'id': 10,
            'method': 'tools/call',
            'params': {
                'name': 'kenforma_check',
                'arguments': {'path': '../escape.kenforma'},
            },
        })
        assert resp['result']['isError'] is True
        payload = json.loads(resp['result']['content'][0]['text'])
        assert payload['error_type'] == 'WorkspaceJailError'

    def test_patch_source_applies_valid_and_rolls_back_bad_edits(self, tmp_path: Path):
        part_file = tmp_path / 'box.kenforma'
        part_file.write_text(_VALID_PART_SRC, encoding='utf-8')
        server = KenformaMCPServer(tmp_path)

        # 1. Valid edit succeeds
        ok_res = server.call_tool(
            'kenforma_patch_source',
            {
                'path': 'box.kenforma',
                'target': 'depth=20.0 * mm',
                'replacement': 'depth=30.0 * mm',
            },
        )
        assert ok_res['ok'] is True
        assert ok_res['rolled_back'] is False
        assert 'depth=30.0 * mm' in part_file.read_text(encoding='utf-8')

        # 2. SyntaxError rolls back without altering disk
        before = part_file.read_text(encoding='utf-8')
        syn_res = server.call_tool(
            'kenforma_patch_source',
            {
                'path': 'box.kenforma',
                'target': 'depth=30.0 * mm',
                'replacement': 'depth=(30.0 * mm',
            },
        )
        assert syn_res['ok'] is False
        assert syn_res['rolled_back'] is True
        assert syn_res['error_type'] == 'SyntaxError'
        assert part_file.read_text(encoding='utf-8') == before

        # 3. Bare float (Pint TypeError) rolls back atomically
        unit_res = server.call_tool(
            'kenforma_patch_source',
            {
                'path': 'box.kenforma',
                'target': 'depth=30.0 * mm',
                'replacement': 'depth=30.0',
            },
        )
        assert unit_res['ok'] is False
        assert unit_res['rolled_back'] is True
        assert part_file.read_text(encoding='utf-8') == before

    def test_sandbox_tool_session_and_exec_refusal(self, tmp_path: Path):
        server = KenformaMCPServer(tmp_path)

        refused = server.call_tool('kenforma_sandbox_tool', {'tool': 'exec'})
        assert refused['ok'] is False

        r1 = server.call_tool(
            'kenforma_sandbox_tool',
            {
                'tool': 'create_sketch_entity',
                'arguments': {
                    'sketch': 'p',
                    'kind': 'polyline',
                    'name': 'rect',
                    'unit': 'mm',
                    'points': [[0, 0], [20, 0], [20, 20], [0, 20]],
                },
            },
        )
        assert r1['ok'] is True
        assert r1['inspect']['n_features'] == 1

        r2 = server.call_tool(
            'kenforma_sandbox_tool',
            {
                'tool': 'extrude_sketch',
                'arguments': {'sketch': 'p', 'depth': 10, 'name': 'Block', 'unit': 'mm'},
            },
        )
        assert r2['ok'] is True
        assert r2['inspect']['n_features'] == 2
        assert r2['inspect']['aabb_volume_si'] > 0.0

    def test_drawing_report_on_blank_sheet(self, tmp_path: Path):
        draw_file = tmp_path / 'sheet.kendraw'
        draw_file.write_text(_BLANK_DRAWING_SRC, encoding='utf-8')
        server = KenformaMCPServer(tmp_path)
        res = server.call_tool('kenforma_drawing_report', {'path': 'sheet.kendraw'})
        assert res['ok'] is True
        assert res['n_views'] == 0
        assert res['named_faces'] == {}

    def test_occ_tools_refused_without_allow_occ(self, tmp_path: Path):
        part_file = tmp_path / 'box.kenforma'
        part_file.write_text(_VALID_PART_SRC, encoding='utf-8')
        server = KenformaMCPServer(tmp_path, allow_occ=False)

        for tool, args in (
            ('kenforma_verify_brep', {'path': 'box.kenforma'}),
            ('kenforma_clash_clearance', {'path': 'box.kenforma'}),
            ('kenforma_export', {'path': 'box.kenforma', 'out_path': 'out.step'}),
            ('kenforma_semantic_graph', {'path': 'box.kenforma', 'with_occ': True}),
        ):
            res = server.call_tool(tool, args)
            assert res['ok'] is False
            assert res['error_type'] == 'OCCDisabledError'

    def test_cli_stdio_subprocess_roundtrip(self, tmp_path: Path):
        part_file = tmp_path / 'box.kenforma'
        part_file.write_text(_VALID_PART_SRC, encoding='utf-8')
        requests = '\n'.join([
            json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {}}),
            json.dumps({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'}),
            json.dumps({
                'jsonrpc': '2.0',
                'id': 3,
                'method': 'tools/call',
                'params': {'name': 'kenforma_check', 'arguments': {'path': 'box.kenforma'}},
            }),
        ]) + '\n'
        env = dict(os.environ)
        env['MPLCONFIGDIR'] = '/tmp/mpl'
        proc = subprocess.run(
            [sys.executable, '-m', 'kenforma.runner', 'mcp', '--workspace', str(tmp_path)],
            input=requests,
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        replies = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
        assert len(replies) == 3
        assert replies[0]['result']['protocolVersion'] == MCP_PROTOCOL_VERSION
        assert len(replies[1]['result']['tools']) == len(TOOL_NAMES)
        check_payload = json.loads(replies[2]['result']['content'][0]['text'])
        assert check_payload['ok'] is True
        assert check_payload['exit_code'] == 0

    def test_honors_2715_no_llm_or_ui_imports(self):
        src = Path('kenforma/mcp/server.py').read_text(encoding='utf-8')
        for forbidden in ('PyQt6', 'openai', 'anthropic', 'ollama', 'urllib', 'requests', 'socket'):
            assert f'import {forbidden}' not in src
            assert f'from {forbidden}' not in src


# ── OCC-backed Verification & Export ─────────────────────────────────────────

@pytest.mark.occ
class TestMCPOCC:

    def test_semantic_graph_with_occ_and_verify_brep(self, tmp_path: Path):
        part_file = tmp_path / 'box.kenforma'
        part_file.write_text(_VALID_PART_SRC, encoding='utf-8')
        server = KenformaMCPServer(tmp_path, allow_occ=True)

        sg = server.call_tool(
            'kenforma_semantic_graph',
            {'path': 'box.kenforma', 'with_occ': True},
        )
        assert sg['ok'] is True
        geom = sg['graph']['geometry']
        assert geom['volume_kind'] == 'brep'
        assert geom['brep_invariants']['ok'] is True
        assert geom['brep_invariants']['watertight'] is True
        assert geom['brep_invariants']['free_edges'] == 0
        # 40 x 40 x 20 mm = 32000 mm^3
        assert geom['brep_invariants']['volume_mm3'] == pytest.approx(32000.0, rel=1e-3)

        vb = server.call_tool('kenforma_verify_brep', {'path': 'box.kenforma'})
        assert vb['ok'] is True
        assert vb['valid'] is True
        assert vb['n_solids'] == 1

    def test_export_step_stl_and_itar_refusal(self, tmp_path: Path):
        part_file = tmp_path / 'box.kenforma'
        part_file.write_text(_VALID_PART_SRC, encoding='utf-8')
        itar_file = tmp_path / 'itar.kenforma'
        itar_file.write_text(_ITAR_PART_SRC, encoding='utf-8')
        server = KenformaMCPServer(tmp_path, allow_occ=True)

        step_res = server.call_tool(
            'kenforma_export',
            {'path': 'box.kenforma', 'out_path': 'out/box.step', 'format': 'step'},
        )
        assert step_res['ok'] is True
        assert (tmp_path / 'out' / 'box.step').is_file()

        stl_res = server.call_tool(
            'kenforma_export',
            {'path': 'box.kenforma', 'out_path': 'out/box.stl', 'format': 'stl'},
        )
        assert stl_res['ok'] is True
        assert (tmp_path / 'out' / 'box.stl').is_file()

        # Jail refuses output path outside workspace
        esc_res = server.call_tool(
            'kenforma_export',
            {'path': 'box.kenforma', 'out_path': '../escape.step', 'format': 'step'},
        )
        assert esc_res['ok'] is False
        assert esc_res['error_type'] == 'WorkspaceJailError'

        # allow_itar=False strictly enforced on ITAR parts
        itar_res = server.call_tool(
            'kenforma_export',
            {'path': 'itar.kenforma', 'out_path': 'out/itar.step', 'format': 'step'},
        )
        assert itar_res['ok'] is False
        assert not (tmp_path / 'out' / 'itar.step').exists()
