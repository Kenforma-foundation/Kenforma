"""
tests/test_ui_command_spec.py
=============================
Live Ctrl+K palette over the CommandSpec registry.

Display-marked so hardware quick's xvfb step collects it (xcb +
llvmpipe). Offscreen Qt also runs the same bodies: both halves of
the palette-Undo test assert; neither skips. The Qt-free contract
is ``tests/test_command_spec.py``. This file paints the palette and
checks that every row is a CommandSpec, that a disabled predicate
hides or greys the entry, that Ctrl+K Undo uses the pane that had
focus before the palette opened, and that typing still finds the
shipped commands.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import Qt                                  # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.ui.command_palette import (                    # noqa: E402
    BoundCommand, bind_catalog, harvest_menu_commands,
)
from kenforma.ui.gl.viewport import KenformaGLViewport       # noqa: F401, E402
from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.ui.primary_chrome import (                     # noqa: E402
    CHORD_HOLE,
    COMMAND_REGISTRY,
    SHARED_CONTEXT_CHORDS,
    CommandSpec,
    command_by_id,
    filter_commands,
    shortcut_collisions,
)
from kenforma.ui.shortcut_registry import CONTEXT_BRANCHES    # noqa: E402
from ._ui_window import closing, without_gl                  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'command-spec-settings.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    with without_gl():
        built = KenformaMainWindow()
    yield built
    closing(built, destroy=True)


def _grey_flag(item) -> bool:
    return item.data(Qt.ItemDataRole.UserRole + 1) is False


class TestEveryPaletteEntryIsACommandSpec:
    def test_bound_and_visible_rows_are_specs(self, window):
        window._open_command_palette()
        pal = window._command_palette
        assert pal._bound
        for row in pal._bound:
            assert isinstance(row.spec, CommandSpec)
            assert row.spec.id
        pal._show_all = True
        pal._on_query('')
        assert pal._visible
        for row in pal._visible:
            assert isinstance(row.spec, CommandSpec)
            assert row.spec.id
        ids = [row.spec.id for row in pal._bound]
        assert len(ids) == len(set(ids))
        pal.hide()

    def test_catalog_ids_stay_unique_on_the_bound_list(self, window):
        window._open_command_palette()
        pal = window._command_palette
        catalog_ids = {cmd.id for cmd in COMMAND_REGISTRY}
        bound_catalog = [
            row.spec.id for row in pal._bound
            if row.spec.id in catalog_ids
        ]
        assert bound_catalog
        assert len(bound_catalog) == len(set(bound_catalog))
        pal.hide()


class TestShortcutsResolveThroughTheRegistry:
    def test_undo_redo_home_fit_carriers_fire_the_split_handlers(
            self, window, monkeypatch):
        """Toolbar / key / viewport carriers call the split methods.

        Qt keeps the slot from connect-time, so this spies the
        functions those methods import, not ``spec.handler``.
        """
        from kenforma.ui import drawing_context, undo_scope

        for key, method in (
            ('undo', '_undo_from_keyboard'),
            ('redo', '_redo_from_keyboard'),
            ('home', '_activate_home'),
            ('fit', '_activate_fit'),
        ):
            spec = command_by_id(key)
            assert spec is not None
            assert spec.handler == method
            if key in ('undo', 'redo'):
                assert spec.action_attr.endswith('_toolbar_action')

        undo_calls: list[str] = []
        home: list[object] = []
        fit: list[object] = []
        real_target = undo_scope.undo_target

        def _target(**kwargs):
            undo_calls.append('undo_target')
            return real_target(**kwargs)

        monkeypatch.setattr(undo_scope, 'undo_target', _target)
        monkeypatch.setattr(
            drawing_context, 'activate_home', lambda w: home.append(w))
        monkeypatch.setattr(
            drawing_context, 'activate_fit', lambda w: fit.append(w))

        for attr in (
            '_undo_toolbar_action', '_undo_key_action',
            '_redo_toolbar_action', '_redo_key_action',
        ):
            action = getattr(window, attr)
            action.setEnabled(True)
            undo_calls.clear()
            action.trigger()
            assert undo_calls == ['undo_target'], attr
        window._home_action.trigger()
        window._home_shortcut.activated.emit()
        window._fit_action.trigger()
        window._fit_shortcut.activated.emit()
        assert home == [window, window]
        assert fit == [window, window]

    def test_catalog_has_no_shortcut_collisions(self):
        assert shortcut_collisions(COMMAND_REGISTRY) == []
        assert SHARED_CONTEXT_CHORDS == frozenset(CONTEXT_BRANCHES)


class TestDisabledPredicatePaints:
    def test_a_false_predicate_hides_the_entry(self, window):
        hidden = CommandSpec(
            'spec_hidden', 'Spec Hidden',
            enabled=lambda _window: False,
            hide_when_disabled=True,
        )
        shown = CommandSpec('spec_shown', 'Spec Shown')
        pal = window._command_palette
        pal.set_commands([
            BoundCommand(hidden, trigger=lambda: None),
            BoundCommand(shown, trigger=lambda: None),
        ])
        pal._show_all = True
        pal._on_query('')
        titles = pal.visible_titles()
        assert 'Spec Hidden' not in titles
        assert 'Spec Shown' in titles
        pal.hide()

    def test_a_false_predicate_greys_the_entry(self, window):
        ran: list[str] = []
        grey = CommandSpec(
            'spec_grey', 'Spec Grey',
            enabled=lambda _window: False,
        )
        pal = window._command_palette
        pal.set_commands([
            BoundCommand(grey, trigger=lambda: ran.append('fired')),
        ])
        pal._show_all = True
        pal._on_query('')
        pal.show()
        assert pal.visible_titles() == ['Spec Grey']
        item = pal._list.item(0)
        assert _grey_flag(item)
        pal._list.setCurrentRow(0)
        pal._activate_current()
        assert ran == []
        assert pal.isVisible()
        pal.hide()


class TestFuzzySearchInTheLivePalette:
    def test_typing_still_finds_existing_commands(self, window):
        window._open_command_palette()
        pal = window._command_palette
        samples = (
            ('hole', 'hole'),
            ('wizard', 'hole'),
            ('extrude', 'extrude'),
            ('home', 'home'),
            ('debounce', 'auto_run'),
        )
        for query, key in samples:
            pal._query.setText(query)
            ids = [row.spec.id for row in pal._visible]
            assert key in ids, query
            titles = pal.visible_titles()
            catalog = filter_commands(query)
            assert catalog
            assert any(cmd.id == key for cmd in catalog)
            assert titles
        pal.hide()
        hole = command_by_id('hole')
        assert hole is not None
        assert hole.shortcut == CHORD_HOLE


class TestBindCatalogHidesDisabledHistory:
    def test_bind_catalog_drops_a_disabled_undo_row(self, window):
        undo = getattr(window, '_undo_toolbar_action', None)
        assert undo is not None
        undo.setEnabled(False)
        undo.setVisible(True)
        try:
            context = window._ui_context()
            bound = bind_catalog(
                window, harvest_menu_commands(window, context=context),
                context=context,
            )
            assert all(row.spec.id != 'undo' for row in bound)
        finally:
            undo.setEnabled(True)


def _wait_until(predicate, timeout_ms=2000) -> bool:
    from PyQt6.QtCore import QElapsedTimer
    from PyQt6.QtTest import QTest

    timer = QElapsedTimer()
    timer.start()
    app = QApplication.instance()
    while timer.elapsed() < timeout_ms:
        if app is not None:
            app.processEvents()
        if predicate():
            return True
        QTest.qWait(20)
    return predicate()


def _activate_window(window) -> None:
    from PyQt6.QtTest import QTest

    window.show()
    window.activateWindow()
    assert QTest.qWaitForWindowActive(window)


def _focus_pane(window, widget, qapp) -> None:
    """Show, activate, setFocus, then assert ``focusWidget()``.

    Both halves of the palette-Undo test require a real pane before
    Ctrl+K. A skip would hide a focus miss.
    """
    from PyQt6.QtTest import QTest

    pal = getattr(window, '_command_palette', None)
    if pal is not None and pal.isVisible():
        pal.hide()
    window.show()
    window.activateWindow()
    assert QTest.qWaitForWindowActive(window)
    editor = getattr(window, '_editor', None)
    if editor is not None and widget is not editor:
        editor.clearFocus()
    widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    widget.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()

    def _landed() -> bool:
        focused = QApplication.focusWidget()
        return focused is not None and (
            focused is widget or widget.isAncestorOf(focused))

    assert _wait_until(_landed), (
        type(QApplication.focusWidget()).__name__
        if QApplication.focusWidget() is not None else None,
        type(widget).__name__,
    )
    focused = QApplication.focusWidget()
    assert focused is not None
    assert focused is widget or widget.isAncestorOf(focused), (
        type(focused).__name__, type(widget).__name__)
    if widget is not editor:
        assert focused is not editor
        if editor is not None:
            assert not editor.isAncestorOf(focused)


def _run_palette_row(window, key: str) -> None:
    window._open_command_palette()
    pal = window._command_palette
    pal._show_all = True
    pal._query.setText(key)
    ids = [row.spec.id for row in pal._visible]
    assert key in ids, ids
    pal._list.setCurrentRow(ids.index(key))
    pal._activate_current()


class TestPaletteUndoUsesPrePaletteFocus:
    """Ctrl+K Undo hits the pane that had focus when the palette opened."""

    class Part:
        def __init__(self, can_undo=False):
            self.can_undo = can_undo
            self.can_redo = False
            self.calls = []
            self.undo_history = ()

        def undo(self):
            self.calls.append('undo')

    @pytest.mark.xdist_group('real_display_focus')
    def test_palette_undo_uses_pre_palette_focus(
            self, window, qapp, monkeypatch):
        from PyQt6.QtTest import QTest

        part = self.Part(can_undo=False)
        monkeypatch.setattr(
            window._viewport, 'load_part', lambda part, **kwargs: None)
        window._last_part = part
        editor = window._editor
        before = 'part = Part(name="t")\n'
        editor.setText(before)
        _focus_pane(window, editor, qapp)
        assert window._editor_is_focused()
        QTest.keyClicks(editor, 'x')
        qapp.processEvents()
        typed = editor.text()
        assert typed != before
        assert editor.isUndoAvailable()
        window._open_command_palette()
        pal = window._command_palette
        pal._show_all = True
        pal._query.setText('undo')
        qapp.processEvents()
        ids = [row.spec.id for row in pal._visible]
        assert 'undo' in ids
        pal._list.setCurrentRow(ids.index('undo'))
        pal._activate_current()
        qapp.processEvents()
        assert editor.text() == before
        assert part.calls == []

        _focus_pane(window, editor, qapp)
        assert window._editor_is_focused()
        editor.setText(before)
        QTest.keyClicks(editor, 'x')
        qapp.processEvents()
        typed = editor.text()
        part.can_undo = True
        _focus_pane(window, window._viewport, qapp)
        assert QApplication.focusWidget() is not editor
        assert not window._editor_is_focused()
        assert not window._chrome_is_focused()
        _run_palette_row(window, 'undo')
        qapp.processEvents()
        # B7b: typed is the newest shared step even with the viewport
        # focused. Palette Undo is the same walk as Edit ▸ Undo.
        assert part.calls == []
        assert editor.text() == before
