"""Tests for Wave 29 PR 3/4: shaded multi-view + named-face visual inspection in kenforma mcp."""

from __future__ import annotations

import base64
import json
from pathlib import Path
import struct
import zlib

import numpy as np
import pytest

from kenforma.color import ColorRegistry
from kenforma.mcp.server import KenformaMCPServer
from kenforma.mcp.visual_inspect_tools import (
    VISUAL_INSPECT_TOOL_NAMES,
    visual_inspect_tool_definitions,
)
from kenforma.part import Material, Part
from kenforma.render.annotated_views import (
    VisualInspectionReport,
    inspect_part_visual,
    render_annotated_views,
)
from kenforma.units import UnitSystem, mm

_PAD_PART_SRC = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='VisualPad',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane, name='pad_sk')
def pad_sk(sk):
    sk.polyline(
        [(0.0 * mm, 0.0 * mm), (40.0 * mm, 0.0 * mm),
         (40.0 * mm, 30.0 * mm), (0.0 * mm, 30.0 * mm)],
        name='pad_outline',
    )
    return sk

part.extrude(pad_sk, depth=12.0 * mm, name='Pad')
"""


def _decode_png_rgb(png_bytes: bytes) -> np.ndarray:
    assert png_bytes[:8] == b'\x89PNG\r\n\x1a\n'
    pos = 8
    w = h = 0
    idat = bytearray()
    while pos < len(png_bytes):
        length = struct.unpack_from('>I', png_bytes, pos)[0]
        tag = png_bytes[pos + 4 : pos + 8]
        data = png_bytes[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if tag == b'IHDR':
            w, h = struct.unpack_from('>II', data, 0)
        elif tag == b'IDAT':
            idat.extend(data)
    raw = zlib.decompress(bytes(idat))
    stride = 1 + w * 3
    rows = np.frombuffer(raw, dtype=np.uint8).reshape(h, stride)
    return rows[:, 1:].reshape(h, w, 3)


def _make_pad_part() -> Part:
    part = Part(
        name='VisualPad',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane, name='pad_sk')
    def pad_sk(sk):
        sk.polyline(
            [(0.0 * mm, 0.0 * mm), (40.0 * mm, 0.0 * mm),
             (40.0 * mm, 30.0 * mm), (0.0 * mm, 30.0 * mm)],
            name='pad_outline',
        )
        return sk

    part.extrude(pad_sk, depth=12.0 * mm, name='Pad')
    return part


def test_render_annotated_views_png_signature_non_blank_and_face_callouts() -> None:
    part = _make_pad_part()
    views = ('iso', 'front', 'top', 'right', 'section_z')
    png_map, labels_map, bbox_mm, used_occ = render_annotated_views(
        part, views=views, width=160, height=120, use_occ=False
    )
    assert used_occ is False
    assert set(png_map.keys()) == set(views)
    assert bbox_mm['size'] == pytest.approx([40.0, 30.0, 12.0], abs=1e-3)

    decoded: dict[str, np.ndarray] = {}
    for v in views:
        rgb = _decode_png_rgb(png_map[v])
        assert rgb.shape == (120, 160, 3)
        # Must contain shaded geometry + callouts (not a uniform blank frame)
        bg = np.array([28, 32, 38], dtype=np.uint8)
        non_bg = int(np.sum(np.any(rgb != bg, axis=2)))
        assert non_bg > 500, f'view {v!r} appears blank ({non_bg} non-bg px)'
        decoded[v] = rgb

        names = {row['name']: row for row in labels_map[v]}
        assert 'Pad.top' in names and 'Pad.bottom' in names
        assert names['Pad.top']['in_frame'] is True
        assert 0.0 <= names['Pad.top']['x'] < 160.0
        assert 0.0 <= names['Pad.top']['y'] < 120.0

    # Section-cut view must visibly differ from standard top view
    assert not np.array_equal(decoded['section_z'], decoded['top'])


def test_inspect_part_visual_report_structure() -> None:
    part = _make_pad_part()
    report = inspect_part_visual(
        part, views=('iso', 'section_z'), width=160, height=120, use_occ=False
    )
    assert isinstance(report, VisualInspectionReport)
    data = report.to_dict()
    assert set(data['views_base64'].keys()) == {'iso', 'section_z'}
    assert base64.b64decode(data['views_base64']['iso'])[:8] == b'\x89PNG\r\n\x1a\n'
    assert data['volume_mm3'] == pytest.approx(40.0 * 30.0 * 12.0, abs=1.0)
    assert data['mass_kg'] is not None and data['mass_kg'] > 0.0
    assert data['n_features'] >= 2
    assert 'Pad.top' in data['named_faces']
    assert data['warnings'] == [] and data['errors'] == []


def test_mcp_tools_call_inspect_part_and_render_annotated_views(tmp_path: Path) -> None:
    defs = visual_inspect_tool_definitions()
    assert tuple(d['name'] for d in defs) == VISUAL_INSPECT_TOOL_NAMES

    part_file = tmp_path / 'pad.kenforma'
    part_file.write_text(_PAD_PART_SRC, encoding='utf-8')
    server = KenformaMCPServer(tmp_path, allow_occ=False)

    resp = server.handle_request({
        'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
        'params': {
            'name': 'inspect_part',
            'arguments': {'path': 'pad.kenforma', 'views': ['iso', 'top', 'section_z'], 'width': 160, 'height': 120},
        },
    })
    assert resp is not None and 'result' in resp
    assert resp['result']['isError'] is False
    payload = json.loads(resp['result']['content'][0]['text'])
    assert payload['ok'] is True
    assert set(payload['views_base64'].keys()) == {'iso', 'top', 'section_z'}
    assert base64.b64decode(payload['views_base64']['iso'])[:8] == b'\x89PNG\r\n\x1a\n'
    assert 'Pad.top' in payload['named_faces']
    assert payload['bbox_mm']['size'] == pytest.approx([40.0, 30.0, 12.0], abs=1e-3)

    # render_annotated_views tool call + workspace jail refusal
    resp2 = server.call_tool(
        'render_annotated_views',
        {'path': 'pad.kenforma', 'views': ['front'], 'width': 128, 'height': 96},
    )
    assert resp2['ok'] is True
    assert base64.b64decode(resp2['views_base64']['front'])[:8] == b'\x89PNG\r\n\x1a\n'

    blocked = server.call_tool('inspect_part', {'path': '../escape.kenforma'})
    assert blocked['ok'] is False
    assert blocked['error_type'] == 'WorkspaceJailError'
