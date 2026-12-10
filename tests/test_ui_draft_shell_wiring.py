"""
tests/test_ui_draft_shell_wiring.py
===================================
Place draft / shell, wired to the window. Display tier.

The dialog is stubbed: this file checks that choosing the face
row writes ``part.draft`` / ``part.shell`` on the handle under
the cursor, and that Features ▸ Draft / Shell use the same path.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QSettings  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.context_menu import (  # noqa: E402
    FACE_IN_PART, KEY_DRAFT, KEY_SHELL, Target,
)
from kenforma.ui.draft_place import DraftPlacement  # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.shell_place import ShellPlacement  # noqa: E402
from ._ui_window import closing  # noqa: E402

pytestmark = pytest.mark.display


class Chosen:
    def __init__(self, key):
        self.key = key


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'kenforma.ini'
    store = QSettings(str(settings_file), QSettings.Format.IniFormat)
    monkeypatch.setattr(
        KenformaMainWindow, '_settings', lambda self: store)
    win = KenformaMainWindow()
    yield win
    closing(win, destroy=True)


PART = (
    "from kenforma.units import mm\n"
    "from kenforma.part import Part\n"
    "part = Part(name='box')\n"
)


class TestPlaceDraftWritesTheCall:

    def test_the_context_row_writes_part_draft(self, window):
        window._editor.setText(PART)
        window._ask_draft_place = lambda ident: DraftPlacement(
            face=ident, angle=2.0)
        window._run_now = lambda: None
        window._act_on_viewport_entry(
            Chosen(KEY_DRAFT),
            Target(FACE_IN_PART, None, 'Box.side_0'))
        text = window._editor.text()
        assert "part.draft('Box.side_0', 2.0 * degree)" in text
        assert 'Placed draft 2.0 degree' in window._statusbar._msg_label.text()

    def test_features_menu_uses_the_selected_face(self, window):
        asked = []
        window._selected_face_identifier = 'Boss.side_0'
        window._place_draft_on_face = asked.append
        window._place_draft_from_menu()
        assert asked == ['Boss.side_0']

    def test_no_face_says_so(self, window):
        window._selected_face_identifier = ''
        window._place_draft_on_face()
        assert 'named face' in window._statusbar._msg_label.text()

    def test_cancel_writes_nothing(self, window):
        window._editor.setText(PART)
        window._ask_draft_place = lambda ident: None
        window._place_draft_on_face('Box.side_0')
        assert 'part.draft(' not in window._editor.text()

    def test_an_assembly_run_refuses(self, window):
        window._editor.setText(PART)
        window._mate_result = type('R', (), {'assembly': object()})()
        window._ask_draft_place = lambda ident: DraftPlacement(
            face=ident, angle=1.0)
        window._place_draft_on_face('Box.side_0')
        assert 'part.draft(' not in window._editor.text()
        assert 'part' in window._statusbar._msg_label.text().lower()


class TestPlaceShellWritesTheCall:

    def test_the_context_row_writes_part_shell(self, window):
        window._editor.setText(PART)
        window._ask_shell_place = lambda ident: ShellPlacement(
            face=ident, thickness=2.0)
        window._run_now = lambda: None
        window._act_on_viewport_entry(
            Chosen(KEY_SHELL),
            Target(FACE_IN_PART, None, 'Box.top'))
        text = window._editor.text()
        assert "part.shell(2.0 * mm, openings='Box.top')" in text
        assert 'Placed shell 2.0 mm opening Box.top' in (
            window._statusbar._msg_label.text())

    def test_features_menu_uses_the_selected_face(self, window):
        asked = []
        window._selected_face_identifier = 'Box.top'
        window._place_shell_on_face = asked.append
        window._place_shell_from_menu()
        assert asked == ['Box.top']

    def test_no_face_still_opens_the_dialog(self, window):
        asked = []
        window._selected_face_identifier = ''
        window._editor.setText(PART)
        window._ask_shell_place = lambda ident: asked.append(ident) or None
        window._place_shell_on_face()
        assert asked == ['']
        assert 'part.shell(' not in window._editor.text()

    def test_cancel_writes_nothing(self, window):
        window._editor.setText(PART)
        window._ask_shell_place = lambda ident: None
        window._place_shell_on_face('Box.top')
        assert 'part.shell(' not in window._editor.text()

    def test_an_assembly_run_refuses(self, window):
        window._editor.setText(PART)
        window._mate_result = type('R', (), {'assembly': object()})()
        window._ask_shell_place = lambda ident: ShellPlacement(
            face=ident, thickness=1.0)
        window._place_shell_on_face('Box.top')
        assert 'part.shell(' not in window._editor.text()
        assert 'part' in window._statusbar._msg_label.text().lower()
