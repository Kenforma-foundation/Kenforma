"""Undo/focus Qt wrappers must not outlive their C++ objects.

#3101 / #3108 / #3109 is the toolbar-button class. The same wrapper
lifetime hits ``_refresh_undo_redo_actions`` → ``_editor_is_focused``
when ``_undo_focus_widget`` or ``QApplication.focusWidget()`` is
already deleted — the gw0 abort in ``tests/test_ui_extrude_place*``.
``except RuntimeError`` does not catch a sip wrapper whose C++ object
is gone without sip knowing. These tests delete a focused child, close
one window and open another, and drop the Part history hook.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6 import sip                                          # noqa: E402
from PyQt6.QtCore import QSettings                             # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget              # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow          # noqa: E402
from kenforma.ui.qt_alive import live_qt                       # noqa: E402
from ._ui_window import closing, reset_main_window, without_gl  # noqa: E402


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _bind_settings(monkeypatch, path):
    def _settings(self):
        return QSettings(str(path), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)


def _make_window(monkeypatch, tmp_path, name):
    _bind_settings(monkeypatch, tmp_path / f'{name}.ini')
    with without_gl():
        return KenformaMainWindow()


def _sip_delete(obj) -> None:
    sip.delete(obj)


class _Part:
    def __init__(self, can_undo=False, can_redo=False):
        self.can_undo = can_undo
        self.can_redo = can_redo
        self._history_changed_hooks = []


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    win = _make_window(monkeypatch, tmp_path, 'undo-focus')
    try:
        yield win
    finally:
        closing(win, destroy=True)


class TestDeletedFocusChild:
    """(a) sip.delete of a focused child must not abort refresh."""

    def test_sip_deleted_focused_child_does_not_crash_refresh(self, window):
        child = QWidget(window)
        window._remember_undo_focus(child)
        assert window._undo_focus_widget is child
        _sip_delete(child)
        assert live_qt(child) is None
        assert window._editor_is_focused() is False
        window._refresh_undo_redo_actions()

    def test_stale_cached_focus_widget_is_ignored(self, window):
        child = QWidget(window)
        window._undo_focus_widget = child
        _sip_delete(child)
        assert window._focus_widget_for_undo() is not child
        assert window._editor_is_focused() is False
        window._refresh_undo_redo_actions()

    def test_remember_undo_focus_drops_a_deleted_widget(self, window):
        live = window._editor
        window._undo_focus_widget = live
        dead = QWidget()
        _sip_delete(dead)
        window._remember_undo_focus(dead)
        assert window._undo_focus_widget is live

    def test_on_focus_changed_ignores_deleted_old_and_now(self, window):
        dead = QWidget()
        _sip_delete(dead)
        window._on_focus_changed(dead, dead)
        window._on_focus_changed(dead, None)
        window._refresh_undo_redo_actions()


class TestClosedWindowFocusSlot:
    """(b) A closed, deleted window must not receive focusChanged."""

    def test_focus_change_does_not_run_closed_window_slot(
            self, qapp, tmp_path, monkeypatch):
        first = _make_window(monkeypatch, tmp_path, 'first')
        app = QApplication.instance()
        calls = []

        def boom(old, now):
            calls.append((old, now))
            raise AssertionError('closed window 1 focus slot ran')

        app.focusChanged.disconnect(first._on_focus_changed)
        first._on_focus_changed = boom
        app.focusChanged.connect(boom)

        first._dirty = False
        first.close()
        QApplication.processEvents()
        with pytest.raises((TypeError, RuntimeError)):
            app.focusChanged.disconnect(boom)
        _sip_delete(first)
        QApplication.processEvents()

        second = _make_window(monkeypatch, tmp_path, 'second')
        try:
            app.focusChanged.emit(None, second._editor)
            QApplication.processEvents()
            assert calls == []
            second._on_focus_changed(None, second._editor)
            assert live_qt(second) is second
        finally:
            closing(second, destroy=True)


class TestPartHistoryUnbind:
    """(c) Close must drop the bound-method hook on Part."""

    def test_close_unbinds_part_history_hook(self, window):
        part = _Part()
        window._last_part = part
        window._bind_part_history(part)
        assert window._on_part_history_changed in part._history_changed_hooks
        window._dirty = False
        window.close()
        QApplication.processEvents()
        assert window._history_bound_part is None
        assert window._undo_focus_widget is None
        assert window._on_part_history_changed not in part._history_changed_hooks
        ran = []
        window._refresh_undo_redo_actions = lambda: ran.append('refresh')
        part.can_undo = True
        for hook in list(part._history_changed_hooks):
            hook()
        assert ran == []

    def test_reset_then_monkeypatch_undo_does_not_raise(
            self, window, monkeypatch):
        """reset_main_window drops stubs; pytest undo must not abort.

        Instance-level only: the stubs shadow class methods, so pytest
        records the bound method, not NOTSET, and undo never hits the
        skip path. The NOTSET case that failed on hardware is
        ``tests/test_ui_window_monkeypatch_undo.py``.
        """
        monkeypatch.setattr(window, '_chrome_is_focused', lambda: False)
        monkeypatch.setattr(window, '_ask_extrude_place', lambda *a, **k: None)
        reset_main_window(window)
        assert '_chrome_is_focused' not in vars(window)
        assert '_ask_extrude_place' not in vars(window)

    def test_refresh_is_noop_once_closing(self, window):
        window._last_part = None
        window._undo_action.setEnabled(True)
        window._closing = True
        window._refresh_undo_redo_actions()
        assert window._undo_action.isEnabled() is True
        before = window._undo_focus_widget
        window._on_focus_changed(window._editor, None)
        assert window._undo_focus_widget is before
