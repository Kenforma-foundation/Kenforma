"""
tests/test_ui_present_wiring.py
===============================
Place PMI here, wired to the window. Display tier.

The dialog is stubbed: this file checks that choosing the face
row writes ``part.named_face(...).present_at`` on the handle under
the cursor, and that Drawing ▸ Place PMI here uses the same path.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.context_menu import (  # noqa: E402
    FACE_IN_PART, KEY_PRESENT, Target,
)
from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.present_place import DEFAULT_TEXT, PresentPlacement  # noqa: E402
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


class TestPlacePresentWritesTheCall:

    def test_the_context_row_writes_present_at(self, window):
        window._editor.setText(PART)
        window._ask_present_place = lambda ident: PresentPlacement(
            face=ident, x=35.0, y=10.0, z=15.0)
        window._run_now = lambda: None
        window._act_on_viewport_entry(
            Chosen(KEY_PRESENT),
            Target(FACE_IN_PART, None, 'Box.top'))
        text = window._editor.text()
        assert '.present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))' in text
        assert 'Placed PMI on Box.top' in (
            window._statusbar._msg_label.text())

    def test_drawing_menu_uses_the_selected_face(self, window):
        asked = []
        window._selected_face_identifier = 'Boss.top'
        window._place_present_on_face = asked.append
        window._place_present_from_menu()
        assert asked == ['Boss.top']

    def test_no_face_says_so(self, window):
        window._selected_face_identifier = ''
        window._place_present_on_face()
        assert 'named face' in window._statusbar._msg_label.text()

    def test_cancel_writes_nothing(self, window):
        window._editor.setText(PART)
        window._ask_present_place = lambda ident: None
        window._place_present_on_face('Box.top')
        assert '.present_at(' not in window._editor.text()

    def test_an_assembly_run_refuses(self, window):
        window._editor.setText(PART)
        window._mate_result = type('R', (), {'assembly': object()})()
        window._ask_present_place = lambda ident: PresentPlacement(
            face=ident, x=35.0, y=10.0, z=15.0)
        window._place_present_on_face('Box.top')
        assert '.present_at(' not in window._editor.text()
        assert 'part' in window._statusbar._msg_label.text().lower()

    def test_drawing_menu_carries_the_row(self, window):
        labels = []
        for action in window.menuBar().actions():
            menu = action.menu()
            if menu is None or action.text().replace('&', '') != 'Drawing':
                continue
            labels = [a.text().replace('&', '') for a in menu.actions()]
        assert 'Place PMI here…' in labels

    def test_the_form_is_prefilled_with_the_default(
            self, window, monkeypatch):
        seen = []

        def fake_ask(parent, face, *, x=DEFAULT_TEXT[0],
                     y=DEFAULT_TEXT[1], z=DEFAULT_TEXT[2]):
            seen.append((x, y, z))
            return PresentPlacement(face=face, x=x, y=y, z=z)

        monkeypatch.setattr(
            'kenforma.ui.present_dialog.ask_present_place', fake_ask)
        window._editor.setText(PART)
        window._run_now = lambda: None
        window._last_part = None
        window._place_present_on_face('Box.top')
        assert seen == [DEFAULT_TEXT]
        assert '.present_at((10.0 * mm, 10.0 * mm, 10.0 * mm))' in (
            window._editor.text())
