"""History toolbar buttons stay NoFocus across a chrome rebuild.

#3101 / #3108 / #3109 / CI 37156092458: ``QToolBar.widgetForAction``
(and a cached ``QMenu``) can return a wrapper whose C++ object
``clear()`` already deleted, or a stale intern from a previous window
in the same xdist worker. ``setFocusPolicy`` on that wrapper is a
segfault when sip does not know (not ``RuntimeError``). The protection
is ``qt_alive`` / ``apply_no_focus`` plus a fresh lookup. These tests
rebuild the drawing toolbar and menu, then call
``_apply_history_button_focus`` without touching a wrapper held across
``clear()``. Focus policy itself stays ``NoFocus`` (#2918 UX 4).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6 import sip                                          # noqa: E402
from PyQt6.QtCore import QSettings, Qt                         # noqa: E402
from PyQt6.QtGui import QAction                                # noqa: E402
from PyQt6.QtWidgets import (                                  # noqa: E402
    QApplication, QMainWindow, QMenu, QToolBar, QToolButton, QWidget,
)

from kenforma.ui.drawing_context import (                      # noqa: E402
    CONTEXT_DRAWING,
    _apply_history_button_focus,
    _group_menu,
    populate_toolbar,
)
from kenforma.ui.mainwindow import KenformaMainWindow          # noqa: E402
from kenforma.ui.menu_walk import menu_label                   # noqa: E402
from kenforma.ui.qt_alive import (                             # noqa: E402
    add_live_action,
    add_owned_menu,
    apply_history_action_no_focus,
    apply_no_focus,
    history_toolbar_actions,
    is_history_toolbar_widget,
    live_qt,
    qt_alive,
    toolbar_widget_for_action,
)
from ._ui_window import closing, without_gl                    # noqa: E402


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _sip_delete(obj) -> None:
    sip.delete(obj)


def _close_host(host) -> None:
    host.close()
    host.deleteLater()


class TestQtAlive:
    def test_none_is_dead(self):
        assert qt_alive(None) is False
        assert live_qt(None) is None

    def test_plain_object_is_alive(self):
        sentinel = object()
        assert qt_alive(sentinel) is True
        assert live_qt(sentinel) is sentinel

    def test_live_widget(self, qapp):
        widget = QWidget()
        try:
            assert qt_alive(widget) is True
            assert live_qt(widget) is widget
        finally:
            widget.close()
            widget.deleteLater()

    def test_sip_deleted_widget(self, qapp):
        widget = QWidget()
        _sip_delete(widget)
        assert qt_alive(widget) is False
        assert live_qt(widget) is None
        assert apply_no_focus(widget) is False

    def test_apply_no_focus_on_deleted_tool_button_does_not_crash(self, qapp):
        """CI 37156092458: setFocusPolicy on a deleted wrapper must not abort."""
        button = QToolButton()
        _sip_delete(button)
        assert qt_alive(button) is False
        assert apply_no_focus(button) is False
        assert apply_no_focus(None) is False

    def test_apply_no_focus_on_live_button(self, qapp):
        host = QMainWindow()
        try:
            bar = QToolBar(host)
            action = QAction('Undo', host)
            bar.addAction(action)
            button = toolbar_widget_for_action(bar, action)
            assert button is not None
            assert apply_no_focus(button) is True
            assert button.focusPolicy() == Qt.FocusPolicy.NoFocus
        finally:
            _close_host(host)


def test_toolbar_teardown_keeps_the_app_style(qapp):
    """B1: tearing down a toolbar must not free QApplication.style()."""
    before = QApplication.style()
    assert before is not None
    assert qt_alive(before) is True
    host = QMainWindow()
    bar = QToolBar(host)
    host.addToolBar(bar)
    action = QAction('Undo', host)
    bar.addAction(action)
    _close_host(host)
    QApplication.processEvents()
    after = QApplication.style()
    assert qt_alive(after) is True
    assert after is before


class TestToolbarWidgetForAction:
    def test_resolves_the_button_created_by_add_action(self, qapp):
        host = QMainWindow()
        try:
            bar = QToolBar(host)
            action = QAction('Redo', host)
            bar.addAction(action)
            assert apply_history_action_no_focus(bar, action) is True
            button = toolbar_widget_for_action(bar, action)
            assert button is not None
            assert qt_alive(button) is True
            assert button.focusPolicy() == Qt.FocusPolicy.NoFocus
        finally:
            _close_host(host)

    def test_clear_drops_the_old_button(self, qapp):
        host = QMainWindow()
        try:
            bar = QToolBar(host)
            action = QAction('Undo', host)
            bar.addAction(action)
            first = toolbar_widget_for_action(bar, action)
            assert first is not None
            bar.clear()
            # The action is off the bar. widgetForAction must not be
            # treated as a live history button. The old QToolButton
            # may still look alive until DeferredDelete runs — that
            # is why callers resolve fresh after addAction, not from
            # a stored wrapper.
            assert toolbar_widget_for_action(bar, action) is None
            assert apply_history_action_no_focus(bar, action) is False
            bar.addAction(action)
            second = toolbar_widget_for_action(bar, action)
            assert second is not None
            assert qt_alive(second) is True
            assert apply_history_action_no_focus(bar, action) is True
            assert second.focusPolicy() == Qt.FocusPolicy.NoFocus
        finally:
            _close_host(host)

    def test_clear_keeps_the_old_wrapper_and_nofocus_goes_on_the_new_button(
            self, qapp):
        """#3101 deletes the button the Qt way, not via sip.delete.

        ``QToolBar.clear()`` frees the C++ ``QToolButton``. The Python
        wrapper already in hand stays in hand. ``sip.delete`` would
        mark it deleted so a later call raises ``RuntimeError``; that
        is not the crash. The protection is: do not call methods on
        ``old``. Resolve fresh after ``addAction`` and apply NoFocus
        there.

        #3136: ``fresh is not old`` is not a proof of replacement.
        After ``clear()`` the C++ button is gone and the new
        ``QToolButton`` can reuse that address, so sip can hand back
        the same wrapper. Stamp a Qt property on the live button;
        the rebuilt button must not carry it.
        """
        host = QMainWindow()
        try:
            bar = QToolBar(host)
            action = QAction('Undo', host)
            bar.addAction(action)
            old = bar.widgetForAction(action)
            assert old is not None
            old.setProperty('kf_pre_clear', 'old')
            bar.clear()
            QApplication.processEvents()
            # Keep ``old``. Do not call setFocusPolicy on it.
            assert old is not None
            assert toolbar_widget_for_action(bar, action) is None
            bar.addAction(action)
            assert apply_history_action_no_focus(bar, action) is True
            fresh = toolbar_widget_for_action(bar, action)
            assert fresh is not None
            assert fresh.property('kf_pre_clear') != 'old'
            assert fresh.focusPolicy() == Qt.FocusPolicy.NoFocus
        finally:
            _close_host(host)

    def test_deleted_wrapper_from_widget_for_action_is_ignored(self, qapp):
        host = QMainWindow()
        try:
            bar = QToolBar(host)
            action = QAction('Undo', host)
            dead = QWidget()
            _sip_delete(dead)
            bar.widgetForAction = lambda _action: dead
            assert toolbar_widget_for_action(bar, action) is None
            assert apply_history_action_no_focus(bar, action) is False
        finally:
            _close_host(host)

    def test_missing_toolbar_or_action(self):
        assert toolbar_widget_for_action(None, None) is None


class TestGroupMenuCache:
    def test_dead_cached_submenu_is_replaced(self, qapp):
        host = QMainWindow()
        try:
            parent = QMenu('Drawing', host)
            dead = QMenu(parent)
            _sip_delete(dead)
            host._drawing_group_menus = {'layout': dead}
            rebuilt = _group_menu(host, parent, 'layout')
            assert qt_alive(rebuilt) is True
            assert rebuilt is not dead
            assert host._drawing_group_menus['layout'] is rebuilt
            assert rebuilt.title()
        finally:
            _close_host(host)

    def test_live_cached_submenu_is_reused(self, qapp):
        host = QMainWindow()
        try:
            parent = QMenu('Drawing', host)
            first = _group_menu(host, parent, 'annotate')
            second = _group_menu(host, parent, 'annotate')
            assert first is second
            assert qt_alive(second) is True
        finally:
            _close_host(host)


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'history-toolbar.ini'

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    with without_gl():
        win = KenformaMainWindow()
    try:
        yield win
    finally:
        closing(win, destroy=True)


class TestApplyHistoryButtonFocus:
    def test_rebuild_then_apply_does_not_crash(self, window):
        """The #3101 shape: clear, refill, then touch the history buttons."""
        populate_toolbar(window, CONTEXT_DRAWING)
        _apply_history_button_focus(window)
        populate_toolbar(window)
        _apply_history_button_focus(window)
        populate_toolbar(window, CONTEXT_DRAWING)
        _apply_history_button_focus(window)
        actions = history_toolbar_actions(window)
        assert len(actions) == 2
        tb = window._toolbar
        for action in actions:
            button = toolbar_widget_for_action(tb, action)
            assert button is not None
            assert button.focusPolicy() == Qt.FocusPolicy.NoFocus

    def test_drawing_menu_rebuild_then_history_focus(self, window):
        window._file_path = Path('probe.kendraw')
        window._update_drawing_target()
        _apply_history_button_focus(window)
        populate_toolbar(window, CONTEXT_DRAWING)
        _apply_history_button_focus(window)
        undo = toolbar_widget_for_action(
            window._toolbar, window._undo_toolbar_action)
        redo = toolbar_widget_for_action(
            window._toolbar, window._redo_toolbar_action)
        assert undo is not None and redo is not None
        assert undo.focusPolicy() == Qt.FocusPolicy.NoFocus
        assert redo.focusPolicy() == Qt.FocusPolicy.NoFocus

    def test_deleted_widget_for_action_does_not_crash(self, window):
        dead = QWidget()
        _sip_delete(dead)
        window._toolbar.widgetForAction = lambda _action: dead
        _apply_history_button_focus(window)

    def test_is_history_toolbar_widget_ignores_a_deleted_button(self, window):
        dead = QWidget()
        _sip_delete(dead)
        window._toolbar.widgetForAction = lambda _action: dead
        assert is_history_toolbar_widget(window, dead) is False
        assert window._is_history_toolbar_widget(dead) is False

    def test_is_history_toolbar_widget_matches_the_live_button(self, window):
        button = toolbar_widget_for_action(
            window._toolbar, window._undo_toolbar_action)
        assert button is not None
        assert is_history_toolbar_widget(window, button) is True
        assert window._is_history_toolbar_widget(button) is True
        assert is_history_toolbar_widget(window, window._editor) is False

    def test_add_action_path_sets_no_focus_before_the_second_pass(
            self, window, monkeypatch):
        """#2918 UX 4 is applied while the new button is still live."""
        monkeypatch.setattr(
            'kenforma.ui.drawing_context._apply_history_button_focus',
            lambda _window: None)
        populate_toolbar(window, CONTEXT_DRAWING)
        populate_toolbar(window)
        for action in history_toolbar_actions(window):
            button = toolbar_widget_for_action(window._toolbar, action)
            assert button is not None
            assert button.focusPolicy() == Qt.FocusPolicy.NoFocus


class TestOwnedMenuLifetime:
    def test_add_owned_menu_is_a_live_qmenu(self, qapp):
        host = QMainWindow()
        try:
            bar = host.menuBar()
            menu = add_owned_menu(bar, '&Edit', host)
            assert qt_alive(menu) is True
            assert isinstance(menu, QMenu)
            action = QAction('Undo', host)
            assert add_live_action(menu, action) is action
            assert action in menu.actions()
        finally:
            _close_host(host)

    def test_add_live_action_skips_a_sip_deleted_menu(self, qapp):
        host = QMainWindow()
        try:
            dead = QMenu(host)
            _sip_delete(dead)
            action = QAction('Export STEP', host)
            assert add_live_action(dead, action) is None
            assert qt_alive(action) is True
        finally:
            _close_host(host)

    def test_second_window_setup_menu_does_not_crash(
            self, qapp, tmp_path, monkeypatch):
        """#3109 / 37094686485: _setup_menu after another window died.

        Hardware full crashed at ``edit_menu.addAction(Undo)`` inside
        the primary_chrome window fixture, and #3109 at Export STEP.
        Do not quarantine that fixture. Two windows in one process,
        Qt-style teardown of the first, then a full ``_setup_menu``.
        Unmarked so hardware quick's ``-n 8`` step collects it.
        """
        def _bind(path):
            def _settings(self):
                return QSettings(str(path), QSettings.Format.IniFormat)
            return _settings

        monkeypatch.setattr(
            KenformaMainWindow, '_settings', _bind(tmp_path / 'first.ini'))
        with without_gl():
            first = KenformaMainWindow()
        closing(first, destroy=True)
        QApplication.processEvents()
        monkeypatch.setattr(
            KenformaMainWindow, '_settings', _bind(tmp_path / 'second.ini'))
        with without_gl():
            second = KenformaMainWindow()
        try:
            titles = [
                menu_label(action)
                for action in second.menuBar().actions()
                if action.menu() is not None
            ]
            assert 'Edit' in titles
            assert 'Export' in titles
            edit = next(
                action.menu()
                for action in second.menuBar().actions()
                if action.menu() is not None and menu_label(action) == 'Edit'
            )
            export = next(
                action.menu()
                for action in second.menuBar().actions()
                if action.menu() is not None and menu_label(action) == 'Export'
            )
            assert qt_alive(edit) is True
            assert qt_alive(export) is True
            assert any(menu_label(a) == 'Undo' for a in edit.actions())
            assert any('STEP' in menu_label(a) for a in export.actions())
            _apply_history_button_focus(second)
        finally:
            closing(second, destroy=True)
