"""
tests/test_ui_ind_wiring.py
===========================
Mark as independency, wired to the window. Display tier.

The dialog is stubbed: this file checks that choosing the
face row writes ``independency=True`` on the last
feature-of-size dimension on the handle under the cursor,
and that Drawing ▸ Mark as independency uses the same path.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.context_menu import (  # noqa: E402
    FACE_IN_PART, KEY_IND, Target,
)
from kenforma.ui.ind_place import IndependencyPlacement  # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing  # noqa: E402

pytestmark = pytest.mark.display


class Chosen:
    def __init__(self, key):
        self.key = key


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    win = KenformaMainWindow()
    yield win
    closing(win, destroy=True)


PART = (
    "from kenforma.units import mm\n"
    "from kenforma.geometry.dimension import DimensionKind\n"
    "from kenforma.part import Part\n"
    "part = Part(name='box')\n"
    "part.named_face('Box.top').dimension("
    "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom')\n"
)


class TestPlaceIndWritesTheCall:

    def test_the_context_row_writes_independency(self, window):
        window._editor.setText(PART)
        window._ask_ind_place = lambda ident: IndependencyPlacement(
            face=ident)
        window._run_now = lambda: None
        window._act_on_viewport_entry(
            Chosen(KEY_IND),
            Target(FACE_IN_PART, None, 'Box.top'))
        text = window._editor.text()
        assert 'independency=True' in text
        assert 'Marked Box.top \u24BE' in (
            window._statusbar._msg_label.text())

    def test_drawing_menu_uses_the_selected_face(self, window):
        asked = []
        window._selected_face_identifier = 'Boss.top'
        window._place_ind_on_face = asked.append
        window._place_ind_from_menu()
        assert asked == ['Boss.top']

    def test_no_face_says_so(self, window):
        window._selected_face_identifier = ''
        window._place_ind_on_face()
        assert 'named face' in window._statusbar._msg_label.text()

    def test_cancel_writes_nothing(self, window):
        window._editor.setText(PART)
        window._ask_ind_place = lambda ident: None
        window._place_ind_on_face('Box.top')
        assert 'independency=' not in window._editor.text()

    def test_an_assembly_run_refuses(self, window):
        window._editor.setText(PART)
        window._mate_result = type('R', (), {'assembly': object()})()
        window._ask_ind_place = lambda ident: IndependencyPlacement(
            face=ident)
        window._place_ind_on_face('Box.top')
        assert 'independency=' not in window._editor.text()
        assert 'part' in window._statusbar._msg_label.text().lower()

    def test_a_face_without_dimension_refuses(self, window):
        window._editor.setText(
            "from kenforma.part import Part\n"
            "part = Part(name='box')\n")
        window._ask_ind_place = lambda ident: IndependencyPlacement(
            face=ident)
        window._place_ind_on_face('Box.top')
        assert 'independency=' not in window._editor.text()
        assert 'dimension' in window._statusbar._msg_label.text().lower()

    def test_an_angular_dimension_refuses(self, window):
        window._editor.setText(
            "from kenforma.geometry.dimension import DimensionKind\n"
            "from kenforma.part import Part\n"
            "part = Part(name='box')\n"
            "part.named_face('Box.top').dimension("
            "DimensionKind.ANGULAR, 90.0)\n")
        window._ask_ind_place = lambda ident: IndependencyPlacement(
            face=ident)
        window._place_ind_on_face('Box.top')
        assert 'independency=' not in window._editor.text()
        assert 'angular' in window._statusbar._msg_label.text().lower()

    def test_a_hole_dimension_refuses(self, window):
        window._editor.setText(
            "from kenforma.geometry.dimension import DimensionKind\n"
            "from kenforma.part import Part\n"
            "part = Part(name='box')\n"
            "part.named_face('Box.top').dimension("
            "DimensionKind.HOLE, 9.0 * mm)\n")
        window._ask_ind_place = lambda ident: IndependencyPlacement(
            face=ident)
        window._place_ind_on_face('Box.top')
        assert 'independency=' not in window._editor.text()
        assert 'hole' in window._statusbar._msg_label.text().lower()

    def test_drawing_menu_carries_the_row(self, window):
        labels = []
        for action in window.menuBar().actions():
            menu = action.menu()
            if menu is None or action.text().replace('&', '') != 'Drawing':
                continue
            labels = [a.text().replace('&', '') for a in menu.actions()]
        assert 'Mark as independency…' in labels
        assert 'Mark as projected…' in labels

    def test_the_form_keeps_the_face(self, window, monkeypatch):
        seen = []

        def fake_ask(parent, face):
            seen.append(face)
            return IndependencyPlacement(face=face)

        monkeypatch.setattr(
            'kenforma.ui.ind_dialog.ask_ind_place', fake_ask)
        window._editor.setText(PART)
        window._run_now = lambda: None
        window._place_ind_on_face('Box.top')
        assert seen == ['Box.top']
        assert 'independency=True' in window._editor.text()
