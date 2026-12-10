"""
tests/test_ui_dimension_wiring.py
=================================
Declare dimension, wired to the window. Display tier.

The dialog is stubbed: this file checks that choosing the face
row writes ``part.named_face(...).dimension`` on the handle under
the cursor, and that Drawing ▸ Declare dimension uses the same path.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.context_menu import (  # noqa: E402
    FACE_IN_PART, KEY_DIMENSION, Target,
)
from kenforma.ui.dimension_place import DimensionPlacement  # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.named_face_model import FaceRow  # noqa: E402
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


class TestPlaceDimensionWritesTheCall:

    def test_the_context_row_writes_dimension(self, window):
        window._editor.setText(PART)
        window._ask_dimension_place = lambda ident: DimensionPlacement(
            face=ident, kind='LINEAR', nominal=10.0, to='Box.bottom')
        window._run_now = lambda: None
        window._act_on_viewport_entry(
            Chosen(KEY_DIMENSION),
            Target(FACE_IN_PART, None, 'Box.top'))
        text = window._editor.text()
        assert "part.named_face('Box.top').dimension(" in text
        assert 'DimensionKind.LINEAR' in text
        assert "to='Box.bottom'" in text
        assert 'Placed LINEAR on Box.top–Box.bottom' in (
            window._statusbar._msg_label.text())

    def test_drawing_menu_uses_the_selected_face(self, window):
        asked = []
        window._selected_face_identifier = 'Boss.top'
        window._place_dimension_on_face = asked.append
        window._place_dimension_from_menu()
        assert asked == ['Boss.top']

    def test_no_face_says_so(self, window):
        window._selected_face_identifier = ''
        window._place_dimension_on_face()
        assert 'named face' in window._statusbar._msg_label.text()

    def test_cancel_writes_nothing(self, window):
        window._editor.setText(PART)
        window._ask_dimension_place = lambda ident: None
        window._place_dimension_on_face('Box.top')
        assert '.dimension(' not in window._editor.text()

    def test_an_assembly_run_refuses(self, window):
        window._editor.setText(PART)
        window._mate_result = type('R', (), {'assembly': object()})()
        window._ask_dimension_place = lambda ident: DimensionPlacement(
            face=ident, kind='DIAMETRAL', to='')
        window._place_dimension_on_face('Cut1.wall')
        assert '.dimension(' not in window._editor.text()
        assert 'part' in window._statusbar._msg_label.text().lower()

    def test_drawing_menu_carries_the_row(self, window):
        labels = []
        for action in window.menuBar().actions():
            menu = action.menu()
            if menu is None or action.text().replace('&', '') != 'Drawing':
                continue
            labels = [a.text().replace('&', '') for a in menu.actions()]
        assert 'Declare dimension…' in labels

    def test_the_form_is_prefilled_for_a_cylinder(
            self, window, monkeypatch):
        seen = []

        def fake_ask(parent, face, *, kind='LINEAR', nominal=10.0,
                     to='', **kwargs):
            seen.append((kind, nominal, to))
            return DimensionPlacement(
                face=face, kind=kind, nominal=nominal, to=to)

        monkeypatch.setattr(
            'kenforma.ui.dimension_dialog.ask_dimension_place', fake_ask)
        window._editor.setText(PART)
        window._run_now = lambda: None
        window._selected_face_kind = 'cylindrical'
        window._named_face_panel = type('P', (), {
            'model': type('M', (), {
                'all_rows': lambda self: (
                    FaceRow('Shaft.side', kind='cylindrical',
                            radius_mm=4.9655),
                    FaceRow('Box.top', kind='planar'),
                ),
                'row_for_identifier': lambda self, ident: FaceRow(
                    ident, kind='cylindrical', radius_mm=4.9655),
            })()
        })()
        window._place_dimension_on_face('Shaft.side')
        assert seen == [('DIAMETRAL', 9.931, '')]
        assert 'DimensionKind.DIAMETRAL' in window._editor.text()
        assert 'to=' not in window._editor.text()

    def test_the_form_prefills_the_opposite_face(
            self, window, monkeypatch):
        seen = []

        def fake_ask(parent, face, *, kind='LINEAR', nominal=10.0,
                     to='', **kwargs):
            seen.append((kind, to))
            return DimensionPlacement(
                face=face, kind=kind, nominal=nominal, to=to)

        monkeypatch.setattr(
            'kenforma.ui.dimension_dialog.ask_dimension_place', fake_ask)
        window._editor.setText(PART)
        window._run_now = lambda: None
        window._selected_face_kind = 'planar'
        window._named_face_panel = type('P', (), {
            'model': type('M', (), {
                'all_rows': lambda self: (
                    FaceRow('Box.top', kind='planar'),
                    FaceRow('Box.bottom', kind='planar'),
                ),
                'row_for_identifier': lambda self, ident: FaceRow(
                    ident, kind='planar'),
            })()
        })()
        window._place_dimension_on_face('Box.top')
        assert seen == [('LINEAR', 'Box.bottom')]
        assert "to='Box.bottom'" in window._editor.text()
