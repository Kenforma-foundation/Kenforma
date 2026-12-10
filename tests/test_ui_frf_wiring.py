"""
tests/test_ui_frf_wiring.py
==========================
Mark as FCF reference, wired to the window.
Display tier.

The dialog is stubbed: this file checks that choosing the
face row writes ``reference=True`` on the last
tolerance on the handle under the cursor,
and that Drawing ▸ Mark as FCF reference uses
the same path.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.context_menu import (  # noqa: E402
    FACE_IN_PART, KEY_FRF, Target,
)
from kenforma.ui.frf_place import FcfReferencePlacement  # noqa: E402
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
    "from kenforma.drawing.annotation import Characteristic, ToleranceZone\n"
    "from kenforma.part import Part\n"
    "part = Part(name='box')\n"
    "part.named_face('Box.top').tolerance(\n"
    "    Characteristic.POSITION,\n"
    "    ToleranceZone(0.5, diametral=True),\n"
    "    datums=('A', 'B', 'C'),\n"
    ")\n"
)


class TestPlaceFrfWritesTheCall:

    def test_the_context_row_writes_reference(self, window):
        window._editor.setText(PART)
        window._ask_frf_place = lambda ident: FcfReferencePlacement(
            face=ident)
        window._run_now = lambda: None
        window._act_on_viewport_entry(
            Chosen(KEY_FRF),
            Target(FACE_IN_PART, None, 'Box.top'))
        text = window._editor.text()
        assert 'reference=True' in text
        assert '.tolerance(' in text
        assert text.index('.tolerance(') < text.index('reference=True')
        assert 'Marked Box.top reference' in (
            window._statusbar._msg_label.text())

    def test_drawing_menu_uses_the_selected_face(self, window):
        asked = []
        window._selected_face_identifier = 'Boss.top'
        window._place_frf_on_face = asked.append
        window._place_frf_from_menu()
        assert asked == ['Boss.top']

    def test_no_face_says_so(self, window):
        window._selected_face_identifier = ''
        window._place_frf_on_face()
        assert 'named face' in window._statusbar._msg_label.text()

    def test_cancel_writes_nothing(self, window):
        window._editor.setText(PART)
        window._ask_frf_place = lambda ident: None
        window._place_frf_on_face('Box.top')
        assert 'reference=' not in window._editor.text()

    def test_an_assembly_run_refuses(self, window):
        window._editor.setText(PART)
        window._mate_result = type('R', (), {'assembly': object()})()
        window._ask_frf_place = lambda ident: FcfReferencePlacement(
            face=ident)
        window._place_frf_on_face('Box.top')
        assert 'reference=' not in window._editor.text()
        assert 'part' in window._statusbar._msg_label.text().lower()

    def test_a_face_without_tolerance_refuses(self, window):
        window._editor.setText(
            "from kenforma.part import Part\n"
            "part = Part(name='box')\n")
        window._ask_frf_place = lambda ident: FcfReferencePlacement(
            face=ident)
        window._place_frf_on_face('Box.top')
        assert 'reference=' not in window._editor.text()
        assert 'tolerance' in window._statusbar._msg_label.text().lower()

    def test_a_dimension_reference_is_left_alone(self, window):
        window._editor.setText(
            "from kenforma.drawing.annotation import "
            "Characteristic, ToleranceZone\n"
            "from kenforma.geometry.dimension import DimensionKind\n"
            "from kenforma.part import Part\n"
            "from kenforma.units import mm\n"
            "part = Part(name='box')\n"
            "part.named_face('Box.top').tolerance(\n"
            "    Characteristic.POSITION,\n"
            "    ToleranceZone(0.5, diametral=True),\n"
            "    datums=('A', 'B', 'C'),\n"
            ")\n"
            "part.named_face('Box.top').dimension(\n"
            "    DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom',\n"
            "    reference=True)\n")
        window._ask_frf_place = lambda ident: FcfReferencePlacement(
            face=ident)
        window._run_now = lambda: None
        window._place_frf_on_face('Box.top')
        text = window._editor.text()
        assert text.count('reference=True') == 2
        assert text.index('.tolerance(') < text.index('reference=True')

    def test_a_flatness_tolerance_writes_reference(self, window):
        window._editor.setText(
            "from kenforma.drawing.annotation import "
            "Characteristic, ToleranceZone\n"
            "from kenforma.part import Part\n"
            "part = Part(name='box')\n"
            "part.named_face('Box.top').tolerance(\n"
            "    Characteristic.FLATNESS,\n"
            "    ToleranceZone(0.05),\n"
            ")\n")
        window._ask_frf_place = lambda ident: FcfReferencePlacement(
            face=ident)
        window._run_now = lambda: None
        window._place_frf_on_face('Box.top')
        assert 'reference=True' in window._editor.text()

    def test_drawing_menu_carries_the_row(self, window):
        labels = []
        for action in window.menuBar().actions():
            menu = action.menu()
            if menu is None or action.text().replace('&', '') != 'Drawing':
                continue
            labels = [a.text().replace('&', '') for a in menu.actions()]
        assert 'Mark as FCF reference…' in labels
        assert 'Mark as FCF basic…' in labels
        assert 'Mark as reference…' in labels
        assert 'Mark as FCF average…' in labels
        assert 'Mark as FCF unit-basis…' in labels
        assert 'Mark as FCF derived…' in labels
        assert 'Mark as FCF tangent plane…' in labels
        assert 'Mark as FCF unequally disposed offset…' in labels
        assert 'Mark as FCF unequally disposed…' in labels
        assert 'Mark as FCF translation…' in labels

    def test_the_form_keeps_the_face(self, window, monkeypatch):
        seen = []

        def fake_ask(parent, face):
            seen.append(face)
            return FcfReferencePlacement(face=face)

        monkeypatch.setattr(
            'kenforma.ui.frf_dialog.ask_frf_place', fake_ask)
        window._editor.setText(PART)
        window._run_now = lambda: None
        window._place_frf_on_face('Box.top')
        assert seen == ['Box.top']
        assert 'reference=True' in window._editor.text()
