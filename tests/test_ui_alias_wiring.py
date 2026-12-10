"""
tests/test_ui_alias_wiring.py
=============================
Name this face, wired to the window. Display tier.

The dialog is stubbed: this file checks that choosing the face
row writes ``part.rename_face`` on the handle under the cursor,
and that Features ▸ Name this face uses the same path.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.alias_place import AliasPlacement, suggest_alias  # noqa: E402
from kenforma.ui.alias_roles import default_alias, suggest_role_aliases  # noqa: E402
from kenforma.ui.context_menu import (  # noqa: E402
    FACE_IN_PART, KEY_NAME_FACE, Target,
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
    "from kenforma.part import Part\n"
    "part = Part(name='box')\n"
)


class TestPlaceAliasWritesTheCall:

    def test_the_context_row_writes_rename_face(self, window):
        window._editor.setText(PART)
        window._ask_alias_place = lambda ident: AliasPlacement(
            face=ident, alias='seat')
        window._run_now = lambda: None
        window._act_on_viewport_entry(
            Chosen(KEY_NAME_FACE),
            Target(FACE_IN_PART, None, 'Box.top'))
        text = window._editor.text()
        assert "part.rename_face('Box.top', 'seat')" in text
        assert 'Named Box.top seat' in (
            window._statusbar._msg_label.text())

    def test_features_menu_uses_the_selected_face(self, window):
        asked = []
        window._selected_face_identifier = 'Boss.top'
        window._place_alias_on_face = asked.append
        window._place_alias_from_menu()
        assert asked == ['Boss.top']

    def test_no_face_says_so(self, window):
        window._selected_face_identifier = ''
        window._place_alias_on_face()
        assert 'named face' in window._statusbar._msg_label.text()

    def test_cancel_writes_nothing(self, window):
        window._editor.setText(PART)
        window._ask_alias_place = lambda ident: None
        window._place_alias_on_face('Box.top')
        assert 'rename_face(' not in window._editor.text()

    def test_an_assembly_run_refuses(self, window):
        window._editor.setText(PART)
        window._mate_result = type('R', (), {'assembly': object()})()
        window._ask_alias_place = lambda ident: AliasPlacement(
            face=ident, alias='seat')
        window._place_alias_on_face('Box.top')
        assert 'rename_face(' not in window._editor.text()
        assert 'part' in window._statusbar._msg_label.text().lower()

    def test_features_menu_carries_the_row(self, window):
        labels = []
        for action in window.menuBar().actions():
            menu = action.menu()
            if menu is None or action.text().replace('&', '') != 'Features':
                continue
            labels = [a.text().replace('&', '') for a in menu.actions()]
        assert 'Name this face…' in labels

    def test_the_form_is_prefilled_with_the_suggestion(
            self, window, monkeypatch):
        seen = []

        def fake_ask(parent, face, *, alias='', suggestions=None, **_kwargs):
            seen.append((alias, tuple(suggestions or ())))
            return AliasPlacement(face=face, alias=alias or suggest_alias(face))

        monkeypatch.setattr(
            'kenforma.ui.alias_dialog.ask_alias_place', fake_ask)
        window._editor.setText(PART)
        window._run_now = lambda: None
        window._place_alias_on_face('Box.top')
        assert seen == [(
            default_alias('Box.top'),
            suggest_role_aliases('Box.top'),
        )]
        assert "part.rename_face('Box.top', 'top')" in (
            window._editor.text())
