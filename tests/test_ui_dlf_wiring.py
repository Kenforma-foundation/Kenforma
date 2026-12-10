"""
tests/test_ui_dlf_wiring.py
==========================
Mark as diametral form, wired to the window.
Display tier.

The dialog is stubbed: this file checks that choosing the
face row rewrites the last RADIAL DeclaredDimension on
the handle under the cursor to DimensionKind.DIAMETRAL,
and that Drawing ▸ Mark as diametral form uses
the same path.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.dlf_place import DiametralFormPlacement  # noqa: E402
from kenforma.ui.context_menu import (  # noqa: E402
    FACE_IN_PART, KEY_DLF, Target,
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
    "from kenforma.units import mm\n"
    "from kenforma.geometry.dimension import DimensionKind\n"
    "from kenforma.part import Part\n"
    "part = Part(name='box')\n"
    "part.named_face('Cut1.wall').dimension("
    "DimensionKind.RADIAL, 10.0 * mm)\n"
)


class TestPlaceDlfWritesTheCall:

    def test_the_context_row_rewrites_diametral(self, window):
        window._editor.setText(PART)
        window._ask_dlf_place = lambda ident: DiametralFormPlacement(
            face=ident)
        window._run_now = lambda: None
        window._act_on_viewport_entry(
            Chosen(KEY_DLF),
            Target(FACE_IN_PART, None, 'Cut1.wall'))
        text = window._editor.text()
        assert 'DimensionKind.DIAMETRAL' in text
        assert 'DimensionKind.RADIAL' not in text
        assert 'Marked Cut1.wall diametral form' in (
            window._statusbar._msg_label.text())

    def test_drawing_menu_uses_the_selected_face(self, window):
        asked = []
        window._selected_face_identifier = 'Boss.wall'
        window._place_dlf_on_face = asked.append
        window._place_dlf_from_menu()
        assert asked == ['Boss.wall']

    def test_no_face_says_so(self, window):
        window._selected_face_identifier = ''
        window._place_dlf_on_face()
        assert 'named face' in window._statusbar._msg_label.text()

    def test_cancel_writes_nothing(self, window):
        window._editor.setText(PART)
        window._ask_dlf_place = lambda ident: None
        window._place_dlf_on_face('Cut1.wall')
        assert 'DimensionKind.DIAMETRAL' not in window._editor.text()

    def test_an_assembly_run_refuses(self, window):
        window._editor.setText(PART)
        window._mate_result = type('R', (), {'assembly': object()})()
        window._ask_dlf_place = lambda ident: DiametralFormPlacement(
            face=ident)
        window._place_dlf_on_face('Cut1.wall')
        assert 'DimensionKind.DIAMETRAL' not in window._editor.text()
        assert 'part' in window._statusbar._msg_label.text().lower()

    def test_a_face_without_dimension_refuses(self, window):
        window._editor.setText(
            "from kenforma.part import Part\n"
            "part = Part(name='box')\n")
        window._ask_dlf_place = lambda ident: DiametralFormPlacement(
            face=ident)
        window._place_dlf_on_face('Cut1.wall')
        assert 'DimensionKind.DIAMETRAL' not in window._editor.text()
        assert 'dimension' in window._statusbar._msg_label.text().lower()

    def test_already_marked_refuses(self, window):
        window._editor.setText(
            "from kenforma.units import mm\n"
            "from kenforma.geometry.dimension import DimensionKind\n"
            "from kenforma.part import Part\n"
            "part = Part(name='box')\n"
            "part.named_face('Cut1.wall').dimension("
            "DimensionKind.DIAMETRAL, 10.0 * mm)\n")
        window._ask_dlf_place = lambda ident: DiametralFormPlacement(
            face=ident)
        window._place_dlf_on_face('Cut1.wall')
        assert window._editor.text().count('DimensionKind.DIAMETRAL') == 1
        assert 'diametral' in window._statusbar._msg_label.text()

    def test_a_location_kind_refuses(self, window):
        source = (
            "from kenforma.units import mm\n"
            "from kenforma.geometry.dimension import DimensionKind\n"
            "from kenforma.part import Part\n"
            "part = Part(name='box')\n"
            "part.named_face('Cut1.wall').dimension("
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom')\n")
        window._editor.setText(source)
        window._ask_dlf_place = lambda ident: DiametralFormPlacement(
            face=ident)
        window._place_dlf_on_face('Cut1.wall')
        assert window._editor.text() == source
        assert 'linear' in window._statusbar._msg_label.text()

    def test_drawing_menu_carries_the_row(self, window):
        labels = []
        for action in window.menuBar().actions():
            menu = action.menu()
            if menu is None or action.text().replace('&', '') != 'Drawing':
                continue
            labels = [a.text().replace('&', '') for a in menu.actions()]
        assert 'Mark as diametral form…' in labels
        assert 'Mark as linear form…' in labels
        assert 'Mark as offset span…' in labels
        assert 'Mark as dimension line…' in labels
        assert 'Mark as arrowed span…' in labels
        assert 'Mark as rim leader…' in labels
        assert 'Mark as circular leader…' in labels
        assert 'Mark as linear span…' in labels
        assert 'Mark as origin arrowhead…' in labels
        assert 'Mark as adjacent-feature line…' in labels
        assert 'Mark as shared-origin stack…' in labels
        assert 'Mark as opposite-rim span…' in labels
        assert 'Mark as radial…' in labels
        assert 'Mark as angular arc…' in labels
        assert 'Mark as hole callout…' in labels
        assert 'Mark as through-line diameter…' in labels
        assert 'Mark as ordinate form…' in labels
        assert 'Mark as baseline form…' in labels
        assert 'Mark as chain form…' in labels
        assert 'Mark as origin circle…' in labels
        assert 'Mark as ST hexagon…' in labels
        assert 'Mark as ST…' in labels
        assert 'Mark as CF hexagon…' in labels
        assert 'Mark as MMC / LMC size…' in labels

    def test_the_form_keeps_the_face(self, window, monkeypatch):
        seen = []

        def fake_ask(parent, face):
            seen.append(face)
            return DiametralFormPlacement(face=face)

        monkeypatch.setattr(
            'kenforma.ui.dlf_dialog.ask_dlf_place', fake_ask)
        window._editor.setText(PART)
        window._run_now = lambda: None
        window._place_dlf_on_face('Cut1.wall')
        assert seen == ['Cut1.wall']
        assert 'DimensionKind.DIAMETRAL' in window._editor.text()
