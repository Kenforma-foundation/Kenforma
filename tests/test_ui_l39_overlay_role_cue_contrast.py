"""Idle role cue reaches 3:1 on the viewport gradient (#4298 UXC LOW).

The conic legs and spline control polygon were drawn at half the curve
pen's alpha. On the idle (under-defined blue) curve that is 2.5:1 on
the dark viewport, under the 3:1 non-text floor. An idle cue is now
raised from half alpha to the least alpha that reaches 3:1 on both
gradient ends of the live palette, capped at 0.7 of the curve alpha so
it stays below the curve. Hover and selected already clear 3:1 at
half alpha and stay exactly half.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtGui import QColor                               # noqa: E402
from kenforma.ui.sketch_overlay import SketchOverlay         # noqa: E402
from kenforma.ui.theme import (                              # noqa: E402
    PALETTE_A_NAME, PALETTE_B_NAME, composite_hex, contrast_ratio,
    current_theme, set_current_theme,
)

from .test_ui_l39_overlay_shaped_curves import _part         # noqa: E402
from .test_ui_l39_overlay_shaped_role_cue import (           # noqa: E402
    _A, _E, _POLES, _S, _curve_row, _row_index, _strokes, overlay, qapp,
)

_ = (overlay, qapp)
_CAP = 0.7  # literal pin: the cue never passes 0.7 of the curve alpha
_PALETTES = [PALETTE_A_NAME, PALETTE_B_NAME]
# Idle DOF/state pens a shaped curve can take, and the 'inactive'
# other-sketch pen (dimmed on purpose: only the cap is pinned).
_IDLE_KEYS = ['underconstrained', 'well_constrained', 'overconstrained',
              'conflict', 'construction', 'active']


@pytest.fixture(autouse=True)
def _restore_palette():
    incoming = current_theme().name
    yield
    set_current_theme(incoming, settings=None)


def _backs():
    t = current_theme()
    return (t.gradient_top, t.gradient_bottom)


def _cue_contrast(color):
    return min(contrast_ratio(
        composite_hex(color.name(), back, color.alpha()), back)
        for back in _backs())


def _leg_and_curve(overlay, which, selected):
    part = _part()
    name, legs, ends = (
        ('CN1', [_S, _A, _E], (_S, _E)) if which == 'conic'
        else ('SS1', _POLES, (_POLES[0], _POLES[-1])))
    rows, _pix = _strokes(overlay, part, {name} if selected else ())
    return rows[_row_index(rows, legs)][1], rows[_curve_row(rows, *ends)][1]


@pytest.mark.parametrize('which', ['conic', 'spline'])
@pytest.mark.parametrize('palette', _PALETTES)
def test_idle_cue_reaches_3_to_1_below_the_curve(overlay, palette, which):
    set_current_theme(palette, settings=None)
    leg, curve = _leg_and_curve(overlay, which, selected=False)
    assert _cue_contrast(leg) >= 3.0, (palette, leg.alpha())
    assert leg.alpha() > round(curve.alpha() * 0.5)
    assert leg.alpha() <= round(curve.alpha() * _CAP)
    assert leg.alpha() < curve.alpha()
    assert leg.rgb() == curve.rgb()


@pytest.mark.parametrize('which', ['conic', 'spline'])
@pytest.mark.parametrize('palette', _PALETTES)
def test_selected_cue_stays_half_alpha(overlay, palette, which):
    set_current_theme(palette, settings=None)
    leg, curve = _leg_and_curve(overlay, which, selected=True)
    assert leg.alpha() == max(1, round(curve.alpha() * 0.5))
    assert _cue_contrast(leg) >= 3.0


@pytest.mark.parametrize('key', _IDLE_KEYS + ['selected', 'hover'])
@pytest.mark.parametrize('palette', _PALETTES)
def test_every_state_pen_cue_reaches_3_to_1(qapp, palette, key):
    set_current_theme(palette, settings=None)
    ov = SketchOverlay()
    try:
        pen = ov._style_pen(key, 2.0)
        leg = ov._role_leg_pen(pen).color()
        a = pen.color().alpha()
        assert _cue_contrast(leg) >= 3.0, (palette, key, leg.alpha())
        assert max(1, round(a * 0.5)) <= leg.alpha()
        assert leg.alpha() <= round(a * _CAP)
        if key in ('selected', 'hover'):
            assert leg.alpha() == max(1, round(a * 0.5))
        if leg.alpha() > max(1, round(a * 0.5)):
            # The least raise: one step less is under 3:1 somewhere.
            less = QColor(leg)
            less.setAlpha(leg.alpha() - 1)
            assert _cue_contrast(less) < 3.0, (palette, key)
    finally:
        ov.deleteLater()


@pytest.mark.parametrize('palette', _PALETTES)
def test_dimmed_cue_is_capped_below_its_curve(qapp, palette):
    set_current_theme(palette, settings=None)
    ov = SketchOverlay()
    try:
        pen = ov._style_pen('inactive', 1.5)
        leg = ov._role_leg_pen(pen).color()
        a = pen.color().alpha()
        assert max(1, round(a * 0.5)) <= leg.alpha()
        assert leg.alpha() <= round(a * _CAP) < a
    finally:
        ov.deleteLater()


@pytest.mark.parametrize('palette', _PALETTES)
def test_construction_cue_is_176_under_the_178_cap(qapp, palette):
    """Opaque construction @255; cue is the least 3:1 raise, cap 178."""
    set_current_theme(palette, settings=None)
    ov = SketchOverlay()
    try:
        pen = ov._style_pen('construction', 2.0)
        leg = ov._role_leg_pen(pen).color()
        a = pen.color().alpha()
        assert a == 255
        assert round(a * _CAP) == 178
        assert leg.alpha() == 176
        assert _cue_contrast(leg) >= 3.0
    finally:
        ov.deleteLater()
