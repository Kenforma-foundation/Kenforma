"""#4300 test follow-ups: role-cue cap fallback and bottom-binding theme.

QA2 (comment 7086200889) and UI found two survivors of the #4300 pins:
U2  the "no alpha reaches 3:1" fallback returns half instead of the cap;
U4  contrast is checked on the gradient top only (the top is the
    binding end on both shipped palettes, so nothing caught it).
The dimmed other-sketch ('inactive') cue is where the cap binds: its
curve alpha is low, so 0.7 of it stays under 3:1 (about 2.44-2.54:1,
QA2 FU-2 LOW). That is by design, the cue never passes 0.7 of its
curve, so this file pins the cap value exactly and not the contrast.
"""

from __future__ import annotations

import dataclasses

import pytest

from ._qt import require_qt

require_qt()

import kenforma.ui.theme as theme_mod                        # noqa: E402
from kenforma.ui.sketch_overlay import (                     # noqa: E402
    SketchOverlay, _role_leg_alpha,
)
from kenforma.ui.theme import (                              # noqa: E402
    PALETTE_A_NAME, PALETTE_B_NAME, composite_hex, contrast_ratio,
    current_theme, set_current_theme,
)

from .test_ui_l39_overlay_shaped_role_cue import qapp        # noqa: E402

_ = (qapp,)
_PALETTES = [PALETTE_A_NAME, PALETTE_B_NAME]


@pytest.fixture(autouse=True)
def _restore_palette():
    incoming = current_theme().name
    yield
    set_current_theme(incoming, settings=None)


def _min_contrast(color, backs):
    return min(contrast_ratio(
        composite_hex(color.name(), back, color.alpha()), back)
        for back in backs)


def _leg(key, width=2.0):
    ov = SketchOverlay()
    try:
        pen = ov._style_pen(key, width)
        return ov._role_leg_pen(pen).color(), pen.color().alpha()
    finally:
        ov.deleteLater()


@pytest.mark.parametrize('rgb, alpha, backs, want', [
    ('#808080', 200, ('#808080',), 140),
    ('#000000', 255, ('#000000', '#000000'), 178),
])
def test_unreachable_floor_returns_the_cap(rgb, alpha, backs, want):
    """No alpha in [half, cap] reaches 3:1: the cap, round(0.7 * a)."""
    assert want == round(alpha * 0.7)
    assert _role_leg_alpha(rgb, alpha, backs) == want


@pytest.mark.parametrize('palette', _PALETTES)
def test_inactive_cue_is_exactly_the_cap(qapp, palette):
    set_current_theme(palette, settings=None)
    leg, a = _leg('inactive', 1.5)
    assert leg.alpha() == round(a * 0.7), (palette, a, leg.alpha())
    assert leg.alpha() < a


@pytest.mark.parametrize('key', ['underconstrained', 'active'])
@pytest.mark.parametrize('palette', _PALETTES)
def test_a_bottom_binding_theme_still_reaches_3_to_1(
        qapp, monkeypatch, palette, key):
    """Swap the gradient ends so the binding end is gradient_bottom."""
    set_current_theme(palette, settings=None)
    shipped = current_theme()
    normal, _a = _leg(key)
    swapped = dataclasses.replace(
        shipped, gradient_top=shipped.gradient_bottom,
        gradient_bottom=shipped.gradient_top)
    monkeypatch.setattr(theme_mod, 'current_theme', lambda: swapped)
    leg, a = _leg(key)
    backs = (swapped.gradient_top, swapped.gradient_bottom)
    assert _min_contrast(leg, backs) >= 3.0, (palette, key, leg.alpha())
    assert leg.alpha() == normal.alpha()
    assert round(a * 0.5) < leg.alpha() <= round(a * 0.7)


@pytest.mark.parametrize('palette', _PALETTES)
def test_end_order_does_not_change_the_raise(palette):
    set_current_theme(palette, settings=None)
    t = current_theme()
    for rgb, alpha in (('#82c4ff', 200), ('#96d2ff', 200)):
        assert (_role_leg_alpha(rgb, alpha, (t.gradient_top, t.gradient_bottom))
                == _role_leg_alpha(rgb, alpha,
                                   (t.gradient_bottom, t.gradient_top)))
