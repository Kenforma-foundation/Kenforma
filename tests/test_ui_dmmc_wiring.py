"""
tests/test_ui_dmmc_wiring.py
===========================
Mark as datum MMC / LMC, wired to the window. Display tier.

The dialog is stubbed: this file checks that choosing the
face row writes ``DatumReference(..., Modifier.MMC)`` on
the last FCF datum on the handle under the cursor, and
that Drawing ▸ Mark as datum MMC / LMC uses the same path.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.context_menu import (  # noqa: E402
    FACE_IN_PART, KEY_DMMC, Target,
)
from kenforma.ui.dmmc_place import DatumMmcPlacement  # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing, remember_built_gl_widget, reset_main_window  # noqa: E402

pytestmark = pytest.mark.display


class Chosen:
    def __init__(self, key):
        self.key = key


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(scope='module')
def shared_window(qapp):
    win = KenformaMainWindow()
    remember_built_gl_widget(win)
    yield win
    closing(win, destroy=True)


@pytest.fixture
def window(shared_window):
    reset_main_window(shared_window)
    yield shared_window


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


class TestPlaceDmmcWritesTheCall:

    def test_the_context_row_writes_datum_mmc(self, window):
        window._editor.setText(PART)
        window._ask_dmmc_place = lambda ident: DatumMmcPlacement(
            face=ident)
        window._run_now = lambda: None
        window._act_on_viewport_entry(
            Chosen(KEY_DMMC),
            Target(FACE_IN_PART, None, 'Box.top'))
        text = window._editor.text()
        assert "DatumReference('C', Modifier.MMC)" in text
        assert 'modifier=Modifier.MMC' not in text
        assert 'Marked Box.top datum MMC' in (
            window._statusbar._msg_label.text())

    def test_drawing_menu_uses_the_selected_face(self, window):
        asked = []
        window._selected_face_identifier = 'Boss.top'
        window._place_dmmc_on_face = asked.append
        window._place_dmmc_from_menu()
        assert asked == ['Boss.top']

    def test_no_face_says_so(self, window):
        window._selected_face_identifier = ''
        window._place_dmmc_on_face()
        assert 'named face' in window._statusbar._msg_label.text()

    def test_cancel_writes_nothing(self, window):
        window._editor.setText(PART)
        window._ask_dmmc_place = lambda ident: None
        window._place_dmmc_on_face('Box.top')
        assert 'DatumReference' not in window._editor.text()

    def test_an_assembly_run_refuses(self, window):
        window._editor.setText(PART)
        window._mate_result = type('R', (), {'assembly': object()})()
        window._ask_dmmc_place = lambda ident: DatumMmcPlacement(
            face=ident)
        window._place_dmmc_on_face('Box.top')
        assert 'DatumReference' not in window._editor.text()
        assert 'part' in window._statusbar._msg_label.text().lower()

    def test_a_face_without_tolerance_refuses(self, window):
        window._editor.setText(
            "from kenforma.part import Part\n"
            "part = Part(name='box')\n")
        window._ask_dmmc_place = lambda ident: DatumMmcPlacement(
            face=ident)
        window._place_dmmc_on_face('Box.top')
        assert 'DatumReference' not in window._editor.text()
        assert 'tolerance' in window._statusbar._msg_label.text().lower()

    def test_a_face_without_datums_refuses(self, window):
        window._editor.setText(
            "from kenforma.drawing.annotation import (\n"
            "    Characteristic, ToleranceZone)\n"
            "from kenforma.part import Part\n"
            "part = Part(name='box')\n"
            "part.named_face('Box.top').tolerance(\n"
            "    Characteristic.FLATNESS,\n"
            "    ToleranceZone(0.05),\n"
            ")\n")
        window._ask_dmmc_place = lambda ident: DatumMmcPlacement(
            face=ident)
        window._place_dmmc_on_face('Box.top')
        assert 'DatumReference' not in window._editor.text()
        assert 'datum' in window._statusbar._msg_label.text().lower()

    def test_an_already_mmc_datum_refuses(self, window):
        window._editor.setText(
            "from kenforma.drawing.annotation import (\n"
            "    Characteristic, DatumReference, Modifier, ToleranceZone)\n"
            "from kenforma.part import Part\n"
            "part = Part(name='box')\n"
            "part.named_face('Box.top').tolerance(\n"
            "    Characteristic.POSITION,\n"
            "    ToleranceZone(0.5, diametral=True),\n"
            "    datums=('A', 'B', DatumReference('C', Modifier.MMC)),\n"
            ")\n")
        window._ask_dmmc_place = lambda ident: DatumMmcPlacement(
            face=ident)
        window._place_dmmc_on_face('Box.top')
        assert window._editor.text().count(
            "DatumReference('C', Modifier.MMC)") == 1
        assert 'already' in window._statusbar._msg_label.text().lower()

    def test_zone_mmc_does_not_refuse_datum_mmc(self, window):
        window._editor.setText(
            "from kenforma.drawing.annotation import (\n"
            "    Characteristic, Modifier, ToleranceZone)\n"
            "from kenforma.part import Part\n"
            "part = Part(name='box')\n"
            "part.named_face('Box.top').tolerance(\n"
            "    Characteristic.POSITION,\n"
            "    ToleranceZone(0.5, diametral=True, "
            "modifier=Modifier.MMC),\n"
            "    datums=('A', 'B', 'C'),\n"
            ")\n")
        window._ask_dmmc_place = lambda ident: DatumMmcPlacement(
            face=ident)
        window._run_now = lambda: None
        window._place_dmmc_on_face('Box.top')
        text = window._editor.text()
        assert 'modifier=Modifier.MMC' in text
        assert "DatumReference('C', Modifier.MMC)" in text
        assert 'Marked Box.top datum MMC' in (
            window._statusbar._msg_label.text())

    def test_drawing_menu_carries_the_row(self, window):
        labels = []
        for action in window.menuBar().actions():
            menu = action.menu()
            if menu is None or action.text().replace('&', '') != 'Drawing':
                continue
            labels = [a.text().replace('&', '') for a in menu.actions()]
        assert 'Mark as datum MMC / LMC…' in labels
        assert 'Mark as MMC / LMC…' in labels
        assert 'Mark as diametral…' in labels
        assert 'Mark as arrows outside…' in labels

    def test_the_form_keeps_the_face(self, window, monkeypatch):
        seen = []

        def fake_ask(parent, face):
            seen.append(face)
            return DatumMmcPlacement(face=face, kind='LMC')

        monkeypatch.setattr(
            'kenforma.ui.dmmc_dialog.ask_dmmc_place', fake_ask)
        window._editor.setText(PART)
        window._run_now = lambda: None
        window._place_dmmc_on_face('Box.top')
        assert seen == ['Box.top']
        assert "DatumReference('C', Modifier.LMC)" in window._editor.text()
