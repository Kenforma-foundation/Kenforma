"""
tests/test_ui_pmi_wiring.py
===========================
The PMI dock, wired to a run. Display tier.

``tests/test_pmi_model.py`` decides what the rows say and needs no
display. This checks when the window fills the dock, when it must
stay empty, and that Ctrl+Shift+T is bound.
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


def _plate_with_flatness() -> Part:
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
    part.named_face('Boss1.top').tolerance(
        Characteristic.FLATNESS, ToleranceZone(0.05))
    return part


def _result(*, success=True, part=None, drawing=None, assembly=None):
    return SimpleNamespace(
        success=success, part=part, drawing=drawing, assembly=assembly,
    )


class TestTheDock:

    def test_the_dock_and_shortcut_exist(self, window):
        assert window._pmi_dock is not None
        assert window._pmi_panel is not None
        assert window._pmi_action.shortcut().toString() == 'Ctrl+Shift+T'

    def test_a_failed_run_empties_it(self, window):
        window._update_pmi(_result(part=_plate_with_flatness()))
        window._update_pmi(_result(success=False, part=_plate_with_flatness()))
        assert window._pmi_panel._tree.topLevelItemCount() == 0
        assert 'no PMI' in window._pmi_panel._header.text()

    def test_a_part_run_fills_it(self, window):
        window._update_pmi(_result(part=_plate_with_flatness()))
        assert window._pmi_panel._tree.topLevelItemCount() == 1
        item = window._pmi_panel._tree.topLevelItem(0)
        assert item.text(0) == 'Boss1.top'
        assert item.text(1) == 'FLATNESS'
        assert item.text(4) == 'part'

    def test_an_empty_part_stays_listed_as_empty(self, window):
        window._update_pmi(_result(part=_plate_with_flatness()))
        window._update_pmi(_result(part=None, drawing=None))
        assert window._pmi_panel._tree.topLevelItemCount() == 0

    def test_toggling_it_is_remembered(self, window):
        window._pmi_action.setChecked(True)
        assert str(window._settings().value('pmiVisible')).lower() \
            in ('true', '1')
        window._pmi_action.setChecked(False)
        assert str(window._settings().value('pmiVisible')).lower() \
            in ('false', '0')

    def test_the_dock_survives_a_window_without_the_panel(self, window):
        panel = window._pmi_panel
        try:
            del window._pmi_panel
            window._update_pmi(_result(part=_plate_with_flatness()))
            window._update_pmi(_result(success=False))
        finally:
            window._pmi_panel = panel


class TestInsert:

    def test_insert_puts_the_snippet_in_the_editor(self, window):
        snippet = "FeatureControlFrame.of(part.named_face('Boss1.top'))"
        window._editor.setText('')
        window._insert_pmi_snippet(snippet)
        assert snippet in window._editor.text()
