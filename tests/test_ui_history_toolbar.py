"""
tests/test_ui_history_toolbar.py
================================
Undo / Redo sit beside Run on the primary toolbar.

Display-marked so hardware quick's xvfb step collects it (xcb +
llvmpipe). Offscreen Qt also runs the same bodies. The Qt-free
enabled-state contract is ``tests/test_primary_chrome.py``. This
file paints the bar, checks the order, and checks that the
buttons stay in sync with Ctrl+Z / Ctrl+Y.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import Qt                                  # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.ui.drawing_context import populate_toolbar     # noqa: E402
from kenforma.ui.qt_alive import toolbar_widget_for_action   # noqa: E402
# Qualifies this file for EXCLUDED_GL_WIDGET_IMPORTERS / quick_xvfb_files.
from kenforma.ui.gl.viewport import KenformaGLViewport       # noqa: F401, E402
from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.ui.primary_chrome import (                     # noqa: E402
    STEM_REDO,
    STEM_RUN,
    STEM_SKETCH,
    STEM_UNDO,
)
from ._ui_window import closing, without_gl                  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'history-toolbar-settings.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    with without_gl():
        built = KenformaMainWindow()
    yield built
    closing(built, destroy=True)


class _Part:
    def __init__(self, can_undo=False, can_redo=False):
        self.can_undo = can_undo
        self.can_redo = can_redo
        self.calls = []

    def undo(self):
        self.calls.append('undo')
        self.can_undo = False
        self.can_redo = True

    def redo(self):
        self.calls.append('redo')
        self.can_undo = True
        self.can_redo = False


def _stems(window):
    return [
        action.iconText()
        for action in window._toolbar.actions()
        if not action.isSeparator()
    ]


def _toolbar_actions(window):
    return list(window._toolbar.actions())


def _history_button(window, action_attr: str):
    """Fresh qt_alive lookup. Do not cache the return across rebuilds."""
    return toolbar_widget_for_action(
        window._toolbar, getattr(window, action_attr),
    )


class TestHistoryButtonsSitBesideRun:
    def test_stems_are_run_undo_redo(self, window):
        stems = _stems(window)
        run = stems.index(STEM_RUN)
        assert stems[run + 1] == STEM_UNDO
        assert stems[run + 2] == STEM_REDO

    def test_actions_are_run_separator_undo_redo_separator_sketch(self, window):
        actions = _toolbar_actions(window)
        run = next(i for i, a in enumerate(actions) if a is window._run_action)
        assert actions[run + 1].isSeparator()
        assert actions[run + 2] is window._undo_toolbar_action
        assert actions[run + 3] is window._redo_toolbar_action
        assert actions[run + 4].isSeparator()
        assert actions[run + 5].iconText() == STEM_SKETCH

    def test_toolbar_reuses_the_window_history_actions(self, window):
        """Same QActions as the window already owns — not a second stack."""
        assert window._undo_toolbar_action is not window._undo_action
        assert window._redo_toolbar_action is not window._redo_action
        assert window._toolbar.widgetForAction(
            window._undo_toolbar_action) is not None
        assert window._toolbar.widgetForAction(
            window._redo_toolbar_action) is not None

    def test_tooltips_name_the_shortcut(self, window, monkeypatch):
        """B1 — literal text and Linux tooltip, editor focused, empty history."""
        assert window._undo_toolbar_action.text() == 'Undo'
        assert window._redo_toolbar_action.text() == 'Redo'
        monkeypatch.setattr(window, '_editor_is_focused', lambda: True)
        window._last_part = _Part()
        window._refresh_undo_redo_actions()
        assert window._undo_toolbar_action.toolTip() == 'Undo (Ctrl+Z)'
        assert window._redo_toolbar_action.toolTip() == 'Redo (Ctrl+Y)'

    def test_icons_are_set(self, window):
        assert not window._undo_toolbar_action.icon().isNull()
        assert not window._redo_toolbar_action.icon().isNull()


class TestButtonsStayInSyncWithShortcuts:
    def test_toolbar_and_key_actions_share_the_focus_split_handler(
            self, window, monkeypatch):
        from kenforma.ui import undo_scope

        calls: list[str] = []
        real_target = undo_scope.undo_target

        def _target(**kwargs):
            calls.append('undo_target')
            return real_target(**kwargs)

        monkeypatch.setattr(undo_scope, 'undo_target', _target)
        for attr in (
            '_undo_toolbar_action', '_undo_key_action',
            '_redo_toolbar_action', '_redo_key_action',
        ):
            action = getattr(window, attr)
            action.setEnabled(True)
            calls.clear()
            action.trigger()
            assert calls == ['undo_target'], attr

    def test_clicking_the_toolbar_action_uses_the_existing_part_stack(
            self, window, monkeypatch):
        part = _Part(can_undo=True, can_redo=True)
        monkeypatch.setattr(
            window._viewport, 'load_part', lambda part, **kwargs: None)
        monkeypatch.setattr(window, '_editor_is_focused', lambda: False)
        monkeypatch.setattr(window, '_chrome_is_focused', lambda: False)
        window._last_part = part
        window._refresh_undo_redo_actions()
        window._undo_toolbar_action.trigger()
        window._redo_toolbar_action.trigger()
        assert part.calls == ['undo', 'redo']


class TestEnabledStateTracksTheStacks:
    def test_disabled_when_nothing_to_undo_or_redo(self, window):
        window._last_part = _Part()
        window._refresh_undo_redo_actions()
        assert not window._undo_toolbar_action.isEnabled()
        assert not window._redo_toolbar_action.isEnabled()
        undo_btn = _history_button(window, '_undo_toolbar_action')
        redo_btn = _history_button(window, '_redo_toolbar_action')
        assert undo_btn is not None
        assert redo_btn is not None
        assert not undo_btn.isEnabled()
        assert not redo_btn.isEnabled()

    def test_live_after_undo_and_redo(self, window, monkeypatch):
        monkeypatch.setattr(
            window._viewport, 'load_part', lambda part, **kwargs: None)
        monkeypatch.setattr(window, '_editor_is_focused', lambda: False)
        monkeypatch.setattr(window, '_chrome_is_focused', lambda: False)
        monkeypatch.setattr(window, '_sketch_source_undo_active', lambda: False)
        part = _Part(can_undo=True)
        window._last_part = part
        window._refresh_undo_redo_actions()
        assert window._undo_toolbar_action.isEnabled()
        assert not window._redo_toolbar_action.isEnabled()

        window._undo()
        assert part.calls == ['undo']
        assert not window._undo_toolbar_action.isEnabled()
        assert window._redo_toolbar_action.isEnabled()

        window._redo()
        assert part.calls == ['undo', 'redo']
        assert window._undo_toolbar_action.isEnabled()
        assert not window._redo_toolbar_action.isEnabled()

    def test_live_after_a_run_and_after_an_edit(
            self, window, monkeypatch, qapp):
        monkeypatch.setattr(
            window._viewport, 'load_part', lambda part, **kwargs: None)
        monkeypatch.setattr(window, '_chrome_is_focused', lambda: False)
        monkeypatch.setattr(window, '_editor_is_focused', lambda: False)
        part = _Part(can_undo=True, can_redo=True)
        window._last_part = part
        window._refresh_undo_redo_actions()
        assert window._undo_toolbar_action.isEnabled()
        part.can_undo = False
        part.can_redo = False
        window._editor.setText('this is not python(\n')
        window._run_now()
        assert not window._undo_toolbar_action.isEnabled()
        assert not window._redo_toolbar_action.isEnabled()

        monkeypatch.setattr(window, '_editor_is_focused', lambda: True)
        window._editor.setText('part = Part(name="t")\n')
        window._refresh_undo_redo_actions()
        assert not window._undo_toolbar_action.isEnabled()
        window._editor.insert('x')
        qapp.processEvents()
        assert window._editor.isUndoAvailable()
        assert window._undo_toolbar_action.isEnabled()
        assert window._undo_action.isEnabled()


class TestHistoryButtonsLookedUpFresh:
    def test_rebuild_does_not_cache_a_tool_button(self, window):
        """#3101 — look widgets up fresh after populate_toolbar."""
        first = _history_button(window, '_undo_toolbar_action')
        assert first is not None
        assert not hasattr(window, '_undo_toolbar_button')
        assert not hasattr(window, '_redo_toolbar_button')
        populate_toolbar(window)
        second = _history_button(window, '_undo_toolbar_action')
        assert second is not None
        assert getattr(window, '_undo_toolbar_button', None) is None
        assert getattr(window, '_redo_toolbar_button', None) is None
        redo = _history_button(window, '_redo_toolbar_action')
        assert redo is not None
        assert redo.focusPolicy() == Qt.FocusPolicy.NoFocus
        assert second.focusPolicy() == Qt.FocusPolicy.NoFocus
        stems = _stems(window)
        assert stems[stems.index(STEM_RUN) + 1] == STEM_UNDO
        assert stems[stems.index(STEM_RUN) + 2] == STEM_REDO
