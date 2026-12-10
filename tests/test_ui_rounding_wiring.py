"""
tests/test_ui_rounding_wiring.py
================================
Place fillet / chamfer, wired to the window. Display tier.

The dialog is stubbed: this file checks that choosing the edge or
face row writes ``part.fillet`` / ``part.chamfer`` on the handle
under the cursor, and that Features ▸ Fillet / Chamfer use the
same path (edge if one is selected, else the face).
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.context_menu import (  # noqa: E402
    EDGE_IN_PART, FACE_IN_PART, KEY_CHAMFER, KEY_FILLET, Target,
)
from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.rounding_place import RoundingPlacement  # noqa: E402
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
)


class TestPlaceFilletWritesTheCall:

    def test_the_context_row_writes_part_fillet(self, window):
        window._editor.setText(PART)
        window._ask_fillet_place = lambda ident: RoundingPlacement(
            kind='fillet', edge=ident, magnitude=2.0)
        window._run_now = lambda: None
        window._act_on_viewport_entry(
            Chosen(KEY_FILLET),
            Target(EDGE_IN_PART, None, 'Box.top.edge_0'))
        text = window._editor.text()
        assert "part.fillet('Box.top.edge_0', radius=2.0 * mm, tangent_chain=True)" in text
        assert 'Placed fillet 2.0 mm' in window._statusbar._msg_label.text()

    def test_the_chamfer_row_writes_part_chamfer(self, window):
        window._editor.setText(PART)
        window._ask_chamfer_place = lambda ident: RoundingPlacement(
            kind='chamfer', edge=ident, magnitude=0.5)
        window._run_now = lambda: None
        window._act_on_viewport_entry(
            Chosen(KEY_CHAMFER),
            Target(EDGE_IN_PART, None, 'Box.top.edge_2'))
        text = window._editor.text()
        assert "part.chamfer('Box.top.edge_2', distance=0.5 * mm)" in text
        assert 'Placed chamfer 0.5 mm' in window._statusbar._msg_label.text()

    def test_features_menu_uses_the_selected_edge(self, window):
        asked = []
        window._selected_edge_identifier = 'Boss.top.edge_1'
        window._place_fillet_on_edge = asked.append
        window._place_fillet_from_menu()
        assert asked == ['Boss.top.edge_1']

    def test_features_chamfer_uses_the_selected_edge(self, window):
        asked = []
        window._selected_edge_identifier = 'Boss.top.edge_1'
        window._place_chamfer_on_edge = asked.append
        window._place_chamfer_from_menu()
        assert asked == ['Boss.top.edge_1']

    def test_features_menu_uses_the_selected_face_when_no_edge(self, window):
        asked = []
        window._selected_edge_identifier = ''
        window._selected_face_identifier = 'Box.top'
        window._place_fillet_on_edge = asked.append
        window._place_fillet_from_menu()
        assert asked == ['Box.top']

    def test_features_prefers_the_edge_over_the_face(self, window):
        """An edge click also names the face that owns it. The edge
        is the more specific handle, so Features ▸ Fillet writes
        that — not a whole-face call the user did not aim at."""
        asked = []
        window._selected_edge_identifier = 'Box.top.edge_0'
        window._selected_face_identifier = 'Box.top'
        window._place_chamfer_on_edge = asked.append
        window._place_chamfer_from_menu()
        assert asked == ['Box.top.edge_0']

    def test_no_selector_says_so(self, window):
        window._selected_edge_identifier = ''
        window._selected_face_identifier = ''
        window._place_fillet_on_edge()
        assert 'named face or named edge' in window._statusbar._msg_label.text()

    def test_the_context_row_writes_part_fillet_on_the_face(self, window):
        window._editor.setText(PART)
        window._ask_fillet_place = lambda ident: RoundingPlacement(
            kind='fillet', edge=ident, magnitude=2.0)
        window._run_now = lambda: None
        window._act_on_viewport_entry(
            Chosen(KEY_FILLET),
            Target(FACE_IN_PART, None, 'Box.top'))
        text = window._editor.text()
        assert "part.fillet('Box.top', radius=2.0 * mm, tangent_chain=True)" in text
        assert 'Placed fillet 2.0 mm on Box.top' in (
            window._statusbar._msg_label.text())

    def test_the_chamfer_row_writes_part_chamfer_on_the_face(self, window):
        window._editor.setText(PART)
        window._ask_chamfer_place = lambda ident: RoundingPlacement(
            kind='chamfer', edge=ident, magnitude=0.5)
        window._run_now = lambda: None
        window._act_on_viewport_entry(
            Chosen(KEY_CHAMFER),
            Target(FACE_IN_PART, None, 'Box.top'))
        text = window._editor.text()
        assert "part.chamfer('Box.top', distance=0.5 * mm)" in text

    def test_cancel_writes_nothing(self, window):
        window._editor.setText(PART)
        window._ask_fillet_place = lambda ident: None
        window._place_fillet_on_edge('Box.top.edge_0')
        assert 'part.fillet(' not in window._editor.text()

    def test_offer_pick_adds_the_edge_to_the_open_fillet(self, window):
        """Fillet open: a stubbed viewport edge click writes nothing."""
        from kenforma.ui.pick_session import active, close_for_run, offer_pick

        window._editor.setText(PART)
        before = window._editor.text()
        window._place_fillet_on_edge('Box.top.edge_0')
        session = active()
        assert session is not None
        offer_pick('Box.top.edge_1')
        assert 'Box.top.edge_1' in session.owner._edges
        assert window._editor.text() == before
        close_for_run()

    def test_an_assembly_run_refuses(self, window):
        window._editor.setText(PART)
        window._mate_result = type('R', (), {'assembly': object()})()
        window._ask_fillet_place = lambda ident: RoundingPlacement(
            kind='fillet', edge=ident, magnitude=1.0)
        window._place_fillet_on_edge('Box.top.edge_0')
        assert 'part.fillet(' not in window._editor.text()
        assert 'part' in window._statusbar._msg_label.text().lower()
