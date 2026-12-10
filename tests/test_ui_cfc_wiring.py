"""
tests/test_ui_cfc_wiring.py
===========================
Mark as composite FCF, wired to the window. Display tier.

The dialog is stubbed: this file checks that choosing the
face row writes ``composite=`` on the last tolerance on
the handle under the cursor, and that Drawing ▸ Mark as
composite FCF uses the same path.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.cfc_place import CompositeFcfPlacement  # noqa: E402
from kenforma.ui.context_menu import (  # noqa: E402
    FACE_IN_PART, KEY_CFC, Target,
)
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
    "from kenforma.drawing.annotation import Characteristic, ToleranceZone\n"
    "from kenforma.part import Part\n"
    "part = Part(name='box')\n"
    "part.named_face('Box.top').tolerance(\n"
    "    Characteristic.POSITION,\n"
    "    ToleranceZone(0.5, diametral=True),\n"
    "    datums=('A', 'B', 'C'),\n"
    ")\n"
)


class TestPlaceCfcWritesTheKeywords:

    def test_the_context_row_writes_composite(self, window):
        window._editor.setText(PART)
        window._ask_cfc_place = lambda ident: CompositeFcfPlacement(
            face=ident, zone=0.1, diametral=True, datums=('A',))
        window._run_now = lambda: None
        window._act_on_viewport_entry(
            Chosen(KEY_CFC),
            Target(FACE_IN_PART, None, 'Box.top'))
        text = window._editor.text()
        assert 'composite=ToleranceZone(0.1, diametral=True)' in text
        assert "composite_datums=('A',)" in text
        assert 'Marked Box.top // \u23000.100 A' in (
            window._statusbar._msg_label.text())

    def test_drawing_menu_uses_the_selected_face(self, window):
        asked = []
        window._selected_face_identifier = 'Boss.top'
        window._place_cfc_on_face = asked.append
        window._place_cfc_from_menu()
        assert asked == ['Boss.top']

    def test_no_face_says_so(self, window):
        window._selected_face_identifier = ''
        window._place_cfc_on_face()
        assert 'named face' in window._statusbar._msg_label.text()

    def test_cancel_writes_nothing(self, window):
        window._editor.setText(PART)
        window._ask_cfc_place = lambda ident: None
        window._place_cfc_on_face('Box.top')
        assert 'composite=' not in window._editor.text()

    def test_an_assembly_run_refuses(self, window):
        window._editor.setText(PART)
        window._mate_result = type('R', (), {'assembly': object()})()
        window._ask_cfc_place = lambda ident: CompositeFcfPlacement(
            face=ident, zone=0.1)
        window._place_cfc_on_face('Box.top')
        assert 'composite=' not in window._editor.text()
        assert 'part' in window._statusbar._msg_label.text().lower()

    def test_a_face_without_tolerance_refuses(self, window):
        window._editor.setText(
            "from kenforma.part import Part\n"
            "part = Part(name='box')\n")
        window._ask_cfc_place = lambda ident: CompositeFcfPlacement(
            face=ident, zone=0.1)
        window._place_cfc_on_face('Box.top')
        assert 'composite=' not in window._editor.text()
        assert 'tolerance' in window._statusbar._msg_label.text().lower()

    def test_a_looser_lower_zone_refuses(self, window):
        window._editor.setText(PART)
        window._ask_cfc_place = lambda ident: CompositeFcfPlacement(
            face=ident, zone=0.8, diametral=True)
        window._place_cfc_on_face('Box.top')
        assert 'composite=' not in window._editor.text()
        assert 'looser' in window._statusbar._msg_label.text().lower()

    def test_drawing_menu_carries_the_row(self, window):
        labels = []
        for action in window.menuBar().actions():
            menu = action.menu()
            if menu is None or action.text().replace('&', '') != 'Drawing':
                continue
            labels = [a.text().replace('&', '') for a in menu.actions()]
        assert 'Mark as composite FCF…' in labels

    def test_the_form_is_prefilled_from_the_upper_segment(
            self, window, monkeypatch):
        seen = []

        def fake_ask(parent, face, *, zone=0.1, diametral=False,
                     datums=(), upper=None):
            seen.append((zone, diametral, tuple(datums), upper))
            return CompositeFcfPlacement(
                face=face, zone=zone, diametral=diametral, datums=datums)

        monkeypatch.setattr(
            'kenforma.ui.cfc_dialog.ask_cfc_place', fake_ask)
        window._editor.setText(PART)
        window._run_now = lambda: None
        window._place_cfc_on_face('Box.top')
        assert seen == [(0.1, True, ('A',), 0.5)]
        assert 'composite=ToleranceZone(0.1, diametral=True)' in (
            window._editor.text())
