"""
tests/test_ui_mdt_wiring.py
===========================
Mark as movable datum target, wired to the window. Display tier.

The dialog is stubbed: this file checks that choosing the
face row writes ``part.named_face(...).datum_target(...,
movable=True)`` on the handle under the cursor, and that
Drawing ▸ Mark as movable datum target uses the same path.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.context_menu import (  # noqa: E402
    FACE_IN_PART, KEY_MDT, Target,
)
from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.mdt_place import MovableDatumTargetPlacement  # noqa: E402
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
    "from kenforma.part import Part\n"
    "part = Part(name='box')\n"
    "part.named_face('Box.top').as_datum('A')\n"
)


class TestPlaceMdtWritesTheCall:

    def test_the_context_row_writes_movable_datum_target(self, window):
        window._editor.setText(PART)
        window._ask_mdt_place = lambda ident: MovableDatumTargetPlacement(
            face=ident, index=1)
        window._run_now = lambda: None
        window._act_on_viewport_entry(
            Chosen(KEY_MDT),
            Target(FACE_IN_PART, None, 'Box.top'))
        text = window._editor.text()
        assert (
            "part.named_face('Box.top').datum_target(1, movable=True)"
        ) in text
        assert 'Marked Box.top A1 movable' in (
            window._statusbar._msg_label.text())

    def test_drawing_menu_uses_the_selected_face(self, window):
        asked = []
        window._selected_face_identifier = 'Boss.top'
        window._place_mdt_on_face = asked.append
        window._place_mdt_from_menu()
        assert asked == ['Boss.top']

    def test_no_face_says_so(self, window):
        window._selected_face_identifier = ''
        window._place_mdt_on_face()
        assert 'named face' in window._statusbar._msg_label.text()

    def test_cancel_writes_nothing(self, window):
        window._editor.setText(PART)
        window._ask_mdt_place = lambda ident: None
        window._place_mdt_on_face('Box.top')
        assert '.datum_target(' not in window._editor.text()

    def test_an_assembly_run_refuses(self, window):
        window._editor.setText(PART)
        window._mate_result = type('R', (), {'assembly': object()})()
        window._ask_mdt_place = lambda ident: MovableDatumTargetPlacement(
            face=ident, index=1)
        window._place_mdt_on_face('Box.top')
        assert '.datum_target(' not in window._editor.text()
        assert 'part' in window._statusbar._msg_label.text().lower()

    def test_a_face_without_as_datum_refuses(self, window):
        window._editor.setText(
            "from kenforma.part import Part\n"
            "part = Part(name='box')\n")
        window._ask_mdt_place = lambda ident: MovableDatumTargetPlacement(
            face=ident, index=1)
        window._place_mdt_on_face('Box.top')
        assert '.datum_target(' not in window._editor.text()
        assert 'datum' in window._statusbar._msg_label.text().lower()

    def test_a_fixed_target_at_that_index_refuses(self, window):
        window._editor.setText(
            PART + "part.named_face('Box.top').datum_target(1)\n")
        window._ask_mdt_place = lambda ident: MovableDatumTargetPlacement(
            face=ident, index=1)
        window._place_mdt_on_face('Box.top')
        assert 'movable=True' not in window._editor.text()
        assert 'fixed' in window._statusbar._msg_label.text().lower()

    def test_drawing_menu_carries_the_row(self, window):
        labels = []
        for action in window.menuBar().actions():
            menu = action.menu()
            if menu is None or action.text().replace('&', '') != 'Drawing':
                continue
            labels = [a.text().replace('&', '') for a in menu.actions()]
        assert 'Mark as movable datum target…' in labels
        assert 'Mark as datum target…' in labels

    def test_the_form_is_prefilled_with_the_next_index(
            self, window, monkeypatch):
        seen = []

        def fake_ask(parent, face, *, index=1, area=None):
            seen.append(index)
            return MovableDatumTargetPlacement(face=face, index=index)

        monkeypatch.setattr(
            'kenforma.ui.mdt_dialog.ask_mdt_place', fake_ask)
        window._editor.setText(
            PART + "part.named_face('Box.top').datum_target(1)\n")
        window._run_now = lambda: None
        window._place_mdt_on_face('Box.top')
        assert seen == [2]
        assert (
            "part.named_face('Box.top').datum_target(2, movable=True)"
        ) in window._editor.text()
        assert "datum_target(1)" in window._editor.text()
