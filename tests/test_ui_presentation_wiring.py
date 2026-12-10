"""
tests/test_ui_presentation_wiring.py
====================================
The 3D presentation-PMI overlay, wired to a run. Display tier.

``tests/test_geometry_presentation_view.py`` decides what the
callouts say and needs no display. This checks when the window
fills the overlay, when it must stay empty, and that Ctrl+Shift+3
is bound.

Filled Y14.2 arrows ride the same overlay. Not full D7.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication                   # noqa: E402

from kenforma.color import ColorRegistry                   # noqa: E402
from kenforma.drawing.annotation.gdt import (              # noqa: E402
    Characteristic, ToleranceZone,
)
from kenforma.geometry.dimension import DimensionKind      # noqa: E402
from kenforma.part import Material, Part                   # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow      # noqa: E402
from kenforma.units import UnitSystem, mm                  # noqa: E402
from ._ui_window import closing, without_gl                # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    with without_gl():
        w = KenformaMainWindow()
    yield w
    closing(w, destroy=True)


def _plate_with_height() -> Part:
    part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                material=Material.steel(), registry=ColorRegistry())

    @part.sketch(part.XY_plane)
    def base(sk):
        A = sk.point(0.0 * mm,  0.0 * mm)
        B = sk.point(40.0 * mm, 0.0 * mm)
        C = sk.point(40.0 * mm, 40.0 * mm)
        D = sk.point(0.0 * mm,  40.0 * mm)
        L1, L2 = sk.line(A, B), sk.line(B, C)
        L3, L4 = sk.line(C, D), sk.line(D, A)
        sk.constrain(
            sk.coincident(A, sk.origin),
            sk.horizontal(L1), sk.horizontal(L3),
            sk.vertical(L2),   sk.vertical(L4),
            sk.length(L1) == 40.0 * mm,
            sk.length(L2) == 40.0 * mm,
        )
        return sk

    part.extrude(base, depth=5.0 * mm, name='Boss1')
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
    part.named_face('Boss1.top').tolerance(
        Characteristic.FLATNESS, ToleranceZone(0.05))
    return part


def _result(*, success=True, part=None, drawing=None, assembly=None):
    return SimpleNamespace(
        success=success, part=part, drawing=drawing, assembly=assembly,
    )


class TestTheAction:

    def test_the_shortcut_exists(self, window):
        assert window._presentation_action is not None
        assert window._presentation_action.isCheckable()
        assert window._presentation_action.shortcut().toString() \
            == 'Ctrl+Shift+3'

    def test_toggling_it_is_remembered(self, window):
        # Setup writes the key even when the action starts checked —
        # setChecked(True) is then a no-op and must not leave None.
        window._presentation_action.setChecked(True)
        assert str(window._settings().value('presentationVisible')).lower() \
            in ('true', '1')
        window._presentation_action.setChecked(False)
        assert str(window._settings().value('presentationVisible')).lower() \
            in ('false', '0')


class TestTheOverlay:

    def test_a_part_run_fills_it(self, window):
        window._update_presentation(_result(part=_plate_with_height()))
        callouts = window._viewport.presentation_callouts()
        assert len(callouts) == 2
        assert callouts[0].kind == 'tolerance'
        assert callouts[1].kind == 'dimension'
        assert 'FLATNESS' in callouts[0].label
        assert 'LINEAR' in callouts[1].label

    def test_a_failed_run_empties_it(self, window):
        window._update_presentation(_result(part=_plate_with_height()))
        window._update_presentation(
            _result(success=False, part=_plate_with_height()))
        assert window._viewport.presentation_callouts() == ()

    def test_hiding_it_does_not_drop_the_callouts(self, window):
        window._update_presentation(_result(part=_plate_with_height()))
        window._presentation_action.setChecked(False)
        assert window._viewport.presentation_visible() is False
        assert len(window._viewport.presentation_callouts()) == 2
        window._presentation_action.setChecked(True)
        assert window._viewport.presentation_visible() is True
