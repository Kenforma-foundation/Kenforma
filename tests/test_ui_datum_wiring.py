"""
tests/test_ui_datum_wiring.py
=============================
Mark as datum, wired to the window. Display tier.

The dialog is stubbed: this file checks that choosing the face
row writes ``part.named_face(...).as_datum`` on the handle under
the cursor, and that Drawing ▸ Mark as datum uses the same path.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.context_menu import (  # noqa: E402
    FACE_IN_PART, KEY_DATUM, Target,
)
from kenforma.ui.datum_place import DatumPlacement  # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing  # noqa: E402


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
)


class TestPlaceDatumWritesTheCall:

    def test_the_context_row_writes_as_datum(self, window):
        window._editor.setText(PART)
        window._ask_datum_place = lambda ident: DatumPlacement(
            face=ident, letter='A')
        window._run_now = lambda: None
        window._act_on_viewport_entry(
            Chosen(KEY_DATUM),
            Target(FACE_IN_PART, None, 'Box.top'))
        text = window._editor.text()
        assert "part.named_face('Box.top').as_datum('A')" in text
        assert 'Placed datum A on Box.top' in window._statusbar._msg_label.text()

    def test_drawing_menu_uses_the_selected_face(self, window):
        asked = []
        window._selected_face_identifier = 'Boss.top'
        window._place_datum_on_face = asked.append
        window._place_datum_from_menu()
        assert asked == ['Boss.top']

    def test_no_face_says_so(self, window):
        window._selected_face_identifier = ''
        window._place_datum_on_face()
        assert 'named face' in window._statusbar._msg_label.text()

    def test_cancel_writes_nothing(self, window):
        window._editor.setText(PART)
        window._ask_datum_place = lambda ident: None
        window._place_datum_on_face('Box.top')
        assert '.as_datum(' not in window._editor.text()

    def test_an_assembly_run_refuses(self, window):
        window._editor.setText(PART)
        window._mate_result = type('R', (), {'assembly': object()})()
        window._ask_datum_place = lambda ident: DatumPlacement(
            face=ident, letter='A')
        window._place_datum_on_face('Box.top')
        assert '.as_datum(' not in window._editor.text()
        assert 'part' in window._statusbar._msg_label.text().lower()

    def test_drawing_menu_carries_the_row(self, window):
        labels = []
        for action in window.menuBar().actions():
            menu = action.menu()
            if menu is None or action.text().replace('&', '') != 'Drawing':
                continue
            labels = [a.text().replace('&', '') for a in menu.actions()]
        assert 'Mark as datum…' in labels

    def test_the_form_is_prefilled_with_the_next_letter(
            self, window, monkeypatch):
        seen = []

        def fake_ask(parent, face, *, letter='A'):
            seen.append(letter)
            return DatumPlacement(face=face, letter=letter)

        monkeypatch.setattr(
            'kenforma.ui.datum_dialog.ask_datum_place', fake_ask)
        window._editor.setText(
            PART + "part.named_face('Box.top').as_datum('A')\n")
        window._run_now = lambda: None
        window._place_datum_on_face('Box.side_0')
        assert seen == ['B']
        assert "part.named_face('Box.side_0').as_datum('B')" in (
            window._editor.text())
