"""Follow-on chain segments reuse the previous end point (UXC #4529).

A line chain used to mint a NEW point at the previous segment's end
with no coincident, so the chain looked closed but tore on drag. The
H/V inference at the previous end was also carried onto the next
segment (a diagonal closing line got ``vertical``). The next segment
now starts on the existing named point and never inherits H/V.
"""

from __future__ import annotations

import re

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QEvent  # noqa: E402

from kenforma.ui.sketch_constraint import overlay_entities  # noqa: E402
from kenforma.ui.sketch_on_plane import place_on_standard  # noqa: E402
from kenforma.ui.sketch_snap import (  # noqa: E402
    KIND_HORIZONTAL, KIND_POINT, KIND_TANGENT, KIND_VERTICAL, LinkCheck,
    SnapTarget)

from ._ui_window import closing  # noqa: E402
from .test_ui_sketch_snap_wiring import (  # noqa: E402,F401
    _arm_uv, _drive_viewport_mouse, _isolate_sketch_snap_settings, _mouse,
    _sit, _window, qapp)

SRC = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    return sk
'''

TRIANGLE = [(0.0, 0.0), (0.02, 0.0), (0.02, 0.015), (0.0, 0.0)]
H_THEN_DIAG = [(0.0, 0.0), (0.02, 0.0), (0.03, 0.01)]
OPEN4 = [(0.0, 0.0), (0.02, 0.0), (0.02, 0.015), (0.01, 0.025)]

LINE_RE = re.compile(r'(\w+) = sk\.line\((\w+), (\w+)\)')


def _draw_chain(window, pts, *, real_check=True):
    if real_check:
        del window._snap_link_check  # run the real check_snap_link
    _sit(window, SRC)
    vp = window._viewport
    vp.set_sketch_draw_mode(True)
    vp.set_sketch_tool('line')
    uvs = _arm_uv(vp, pts[0])
    placed = place_on_standard('xy')
    for uv in pts:
        # The live path repaints from the file after each write.
        vp.set_overlay_lines(overlay_entities(window._editor.text(), placed))
        uvs.append(uv)
        for kind in (QEvent.Type.MouseMove, QEvent.Type.MouseButtonPress,
                     QEvent.Type.MouseButtonRelease):
            _drive_viewport_mouse(vp, _mouse(kind, 10.0, 10.0))
    return window._editor.text()


def _lines(text):
    return LINE_RE.findall(text)


def test_closed_triangle_shares_every_corner(qapp):
    window = _window()
    try:
        text = _draw_chain(window, TRIANGLE)
        assert text.count('sk.point(') == 3, text
        lines = _lines(text)
        assert len(lines) == 3, text
        for (_n, _a, end), (_m, start, _b) in zip(lines, lines[1:]):
            assert start == end, text
        assert lines[-1][2] == lines[0][1], text
        assert 'error' not in window._statusbar._msg_label.text().lower()
    finally:
        closing(window, destroy=True)


def test_closing_diagonal_gets_no_carried_vertical(qapp):
    window = _window()
    try:
        text = _draw_chain(window, TRIANGLE)
        last = _lines(text)[-1][0]
        assert f'sk.vertical({last})' not in text, text
        assert f'sk.horizontal({last})' not in text, text
        assert 'sk.vertical(line_2)' in text, text
        assert 'sk.horizontal(line)' in text, text
    finally:
        closing(window, destroy=True)


def test_diagonal_after_horizontal_is_not_flattened(qapp):
    window = _window()
    try:
        text = _draw_chain(window, H_THEN_DIAG)
        lines = _lines(text)
        assert lines[1][1] == lines[0][2], text
        assert f'sk.horizontal({lines[1][0]})' not in text, text
        assert text.count('sk.point(') == 3, text
    finally:
        closing(window, destroy=True)


def test_open_chain_every_segment_starts_on_previous_end(qapp):
    window = _window()
    try:
        text = _draw_chain(window, OPEN4)
        lines = _lines(text)
        assert len(lines) == 3, text
        for (_n, _a, end), (_m, start, _b) in zip(lines, lines[1:]):
            assert start == end, text
        assert text.count('sk.point(') == 4, text
    finally:
        closing(window, destroy=True)


def test_unlinked_write_falls_back_to_a_fresh_point(qapp):
    # A finished over-define (link=False) writes what main wrote: a new
    # point at the snapped coordinate, never an error.
    window = _window()
    window._snap_link_check = lambda *_a, **_k: LinkCheck(
        linked=False, pending=False, overdefined=True)
    try:
        text = _draw_chain(window, H_THEN_DIAG, real_check=False)
        lines = _lines(text)
        assert len(lines) == 2, text
        assert lines[1][1] != lines[0][2], text
    finally:
        closing(window, destroy=True)


def _named_point_overlay(window):
    _sit(window, SRC.replace(
        '    return sk\n',
        "    A = sk.point(0.0 * mm, 0.0 * mm, name='A')\n"
        "    B = sk.point(20.0 * mm, 0.0 * mm, name='B')\n"
        '    line = sk.line(A, B)\n'
        '    return sk\n'))
    vp = window._viewport
    vp.set_sketch_draw_mode(True)
    vp.set_overlay_lines(overlay_entities(
        window._editor.text(), place_on_standard('xy')))
    return vp


@pytest.mark.parametrize('carried_kind', [
    None, KIND_HORIZONTAL, KIND_VERTICAL, KIND_TANGENT])
def test_chain_point_target_reuses_named_point(qapp, carried_kind):
    window = _window()
    try:
        vp = _named_point_overlay(window)
        carried = None if carried_kind is None else SnapTarget(
            kind=carried_kind, uv=(0.02, 0.0))
        got = vp._chain_point_target((0.02, 0.0), carried)
        assert got is not None and got.point_name == 'B'
        assert got.kind in ('endpoint', KIND_POINT)
    finally:
        closing(window, destroy=True)


def test_chain_point_target_off_point_drops_hv_keeps_tangent(qapp):
    window = _window()
    try:
        vp = _named_point_overlay(window)
        off = (0.02 + 1e-6, 0.0)
        hv = SnapTarget(kind=KIND_HORIZONTAL, uv=off)
        assert vp._chain_point_target(off, hv) is None
        tan = SnapTarget(kind=KIND_TANGENT, uv=off)
        assert vp._chain_point_target(off, tan) is tan
        assert vp._chain_point_target(None, tan) is tan
    finally:
        closing(window, destroy=True)


def test_chain_point_target_snap_off_keeps_carried(qapp):
    window = _window()
    try:
        vp = _named_point_overlay(window)
        vp.set_sketch_snap(False)
        tan = SnapTarget(kind=KIND_TANGENT, uv=(0.02, 0.0))
        assert vp._chain_point_target((0.02, 0.0), tan) is tan
        hv = SnapTarget(kind=KIND_VERTICAL, uv=(0.02, 0.0))
        assert vp._chain_point_target((0.02, 0.0), hv) is None
    finally:
        closing(window, destroy=True)
