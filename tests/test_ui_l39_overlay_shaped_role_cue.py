"""Conic legs, spline control polygon and parabola focus glyph (#4294 UXC F2).

A conic, parabola or style spline drew only its curve: nothing showed
which point is the apex, the focus or a spline pole. The overlay now
draws thin dashed legs start -> apex -> end for a conic and the control
polygon for a style spline, at half the curve pen's alpha in the same
hue (so hover and selected light them with the curve), and draws a
parabola's focus as a + glyph instead of a dot. The legs are a cue
only: idle-pick still yields the curve and the points, not the legs.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import Qt                                  # noqa: E402
from PyQt6.QtGui import QColor, QPixmap                      # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.ui.sketch_overlay import (                     # noqa: E402
    SketchOverlay, _build_projection, _project, _shaped_role_legs,
)

from .test_ui_l39_overlay_shaped_curves import (             # noqa: E402
    _Camera, _part, _sketch,
)

_S, _A, _E = (0.0, 0.0), (0.010, 0.010), (0.020, 0.0)
_POLES = [(0.090, 0.0), (0.100, 0.010), (0.110, -0.010), (0.120, 0.0)]


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def overlay(qapp):
    w = SketchOverlay()
    w.resize(400, 300)
    yield w
    w.deleteLater()


def _load(overlay, part):
    overlay.set_camera(_Camera())
    overlay.load_part(part)
    w, h = overlay.width(), overlay.height()
    return _build_projection(overlay._camera, w, h), w, h


def _approx_chain(chain, want):
    return len(chain) == len(want) and all(
        math.isclose(a[0], b[0], abs_tol=1e-12)
        and math.isclose(a[1], b[1], abs_tol=1e-12)
        for a, b in zip(chain, want))


def test_role_legs_per_curve_type():
    sketch = _sketch(_part())
    assert _approx_chain(
        _shaped_role_legs(sketch._conics['CN1'])[0], [_S, _A, _E])
    assert len(_shaped_role_legs(sketch._conics['CN1'])) == 1
    assert _approx_chain(
        _shaped_role_legs(sketch._style_splines['SS1'])[0], _POLES)
    assert _shaped_role_legs(sketch._parabolas['PB1']) == []


def _strokes(overlay, part, selected=frozenset()):
    _load(overlay, part)
    overlay._selected_names = set(selected)
    rows = []
    real = overlay._stroke_uv_polyline

    def record(painter, mvp, w, h, samples, frame):
        pen = painter.pen()
        rows.append(([(float(u), float(v)) for u, v in samples],
                     QColor(pen.color()), pen.widthF(), pen.style()))
        return real(painter, mvp, w, h, samples, frame)

    overlay._stroke_uv_polyline = record
    try:
        pixmap = QPixmap(overlay.size())
        pixmap.fill()
        overlay.render(pixmap)
    finally:
        overlay._stroke_uv_polyline = real
    return rows, pixmap


def _row_index(rows, want):
    hits = [i for i, row in enumerate(rows) if _approx_chain(row[0], want)]
    assert len(hits) == 1, want
    return hits[0]


def _curve_row(rows, start, end):
    """The shaped-curve polyline row from ``start`` to ``end``."""
    hits = [i for i, (chain, *_rest) in enumerate(rows)
            if len(chain) > 4
            and math.isclose(chain[0][0], start[0], abs_tol=1e-9)
            and math.isclose(chain[0][1], start[1], abs_tol=1e-9)
            and math.isclose(chain[-1][0], end[0], abs_tol=1e-9)
            and math.isclose(chain[-1][1], end[1], abs_tol=1e-9)]
    assert len(hits) == 1, (start, end)
    return hits[0]


@pytest.mark.parametrize('selected', [False, True])
@pytest.mark.parametrize('which', ['conic', 'spline'])
def test_legs_are_thin_dashed_half_alpha_same_hue(overlay, which, selected):
    part = _part()
    name, legs, ends = (
        ('CN1', [_S, _A, _E], (_S, _E)) if which == 'conic'
        else ('SS1', _POLES, (_POLES[0], _POLES[-1])))
    rows, _pix = _strokes(overlay, part, {name} if selected else ())
    i_leg = _row_index(rows, legs)
    i_curve = _curve_row(rows, *ends)
    assert i_leg < i_curve, 'legs are drawn under the curve'
    _chain, leg_col, leg_w, leg_style = rows[i_leg]
    _chain, cur_col, cur_w, cur_style = rows[i_curve]
    assert leg_style == Qt.PenStyle.DashLine
    assert cur_style != Qt.PenStyle.DashLine
    assert leg_w == pytest.approx(1.0)
    assert leg_w < cur_w
    assert (leg_col.red(), leg_col.green(), leg_col.blue()) == (
        cur_col.red(), cur_col.green(), cur_col.blue())
    if selected:
        assert leg_col.alpha() == max(1, round(cur_col.alpha() * 0.5))
    else:
        # Idle is raised to 3:1 on the viewport (#4298 UXC LOW),
        # capped below the curve: test_ui_l39_overlay_role_cue_contrast.
        assert (max(1, round(cur_col.alpha() * 0.5)) <= leg_col.alpha()
                < cur_col.alpha())


def test_selected_conic_lights_its_legs(overlay):
    part = _part()
    idle, _ = _strokes(overlay, part)
    lit, _ = _strokes(overlay, part, {'CN1'})
    leg_idle = idle[_row_index(idle, [_S, _A, _E])][1]
    leg_lit = lit[_row_index(lit, [_S, _A, _E])][1]
    assert leg_idle.rgb() != leg_lit.rgb()
    poles_idle = idle[_row_index(idle, _POLES)][1]
    poles_lit = lit[_row_index(lit, _POLES)][1]
    assert poles_idle.rgba() == poles_lit.rgba()


def test_parabola_focus_is_a_plus_glyph(overlay):
    part = _part()
    _load(overlay, part)
    marks = {}
    real = overlay._draw_one_mark

    def record(painter, sp, *, kind, name, curve_color, role=''):
        marks[name] = kind
        return real(painter, sp, kind=kind, name=name,
                    curve_color=curve_color, role=role)

    overlay._draw_one_mark = record
    try:
        pixmap = QPixmap(overlay.size())
        pixmap.fill()
        overlay.render(pixmap)
    finally:
        overlay._draw_one_mark = real
    assert marks['F'] == 'centre'
    for name in ('S', 'E', 'A', 'V', 'P0', 'P1', 'Q0', 'Q1', 'Q2', 'Q3'):
        assert marks[name] == 'point', name


def _ink(image, x, y):
    c = image.pixelColor(x, y)
    return (255 - c.red()) + (255 - c.green()) + (255 - c.blue())


def test_conic_leg_paints_pixels_off_the_curve(overlay):
    """The S->A leg midpoint (5, 5) mm is above the curve; it gets ink."""
    part = _part()
    _rows, pix = _strokes(overlay, part)
    mvp, w, h = _load(overlay, part)
    image = pix.toImage()
    a = _project(np.array((0.0, 0.0, 0.0)), mvp, w, h)
    b = _project(np.array((0.010, 0.010, 0.0)), mvp, w, h)
    inked = 0
    for k in range(4, 17):
        t = k / 20.0
        x = int(round(a[0] + (b[0] - a[0]) * t))
        y = int(round(a[1] + (b[1] - a[1]) * t))
        if max(_ink(image, x + dx, y + dy)
               for dx in (-1, 0, 1) for dy in (-1, 0, 1)) > 30:
            inked += 1
    assert inked >= 5, inked


def test_legs_are_not_pickable(overlay):
    """Idle pick: no leg or control-polygon segment; F keeps its cross."""
    part = _part()
    mvp, w, h = _load(overlay, part)
    ends = {
        (round(s[1]), round(s[2]), round(s[3]), round(s[4]))
        for s in overlay._drawn_sketch_segments(mvp, w, h)
        if s[0] == 'shaped'}

    def proj(uv):
        at = _project(np.array((uv[0], uv[1], 0.0)), mvp, w, h)
        return int(at[0]), int(at[1])

    for chain in ([_S, _A, _E], _POLES):
        for p, q in zip(chain, chain[1:]):
            a, b = proj(p), proj(q)
            assert (*a, *b) not in ends and (*b, *a) not in ends, (p, q)
    f = proj((0.050, 0.005))
    assert (f[0] - 4, f[1], f[0] + 4, f[1]) in ends
