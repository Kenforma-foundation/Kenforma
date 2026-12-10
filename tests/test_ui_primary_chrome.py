"""
tests/test_ui_primary_chrome.py
================================
Icon+stem toolbar and Ctrl+K / viewport S palette as the running
app paints them.

Offscreen Qt. Decisions live in ``tests/test_primary_chrome.py``; this
file is the wiring — that the toolbar shows ≤12 stems with icons,
that Ctrl+K opens the palette onto long-tail tools, that S is not a
window-wide steal from the editor, that Save stays Ctrl+S, and that
Solid / Sketch / Mate stay words on the viewport chip.

No OpenGL: the 3D view is not what this slice is about.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QEvent, Qt                          # noqa: E402
from PyQt6.QtGui import QKeyEvent, QKeySequence              # noqa: E402
from PyQt6.QtWidgets import QApplication, QToolButton        # noqa: E402

from kenforma.ui.mainwindow import (                         # noqa: E402
    SHORTCUT_SHEET_HTML, KenformaMainWindow,
)
from kenforma.ui.mate_chrome import (                        # noqa: E402
    INDICATOR_SOLID, MODE_SKETCH, MODE_SOLID,
)
from kenforma.ui.primary_chrome import (                     # noqa: E402
    ALL_COMMANDS_KEY,
    ALL_COMMANDS_TITLE,
    ALWAYS_TIER_ROWS,
    EMPTY_QUERY_LIMIT,
    MARK_AS_PREFIX,
    PALETTE_EMPTY,
    PALETTE_MODE_DRAWING,
    PALETTE_HINT,
    PALETTE_PLACEHOLDER,
    PRIMARY_TOOLBAR_LIMIT,
    STEM_REDO,
    STEM_UNDO,
    history_stems,
    SHEET_ALWAYS_TIER,
    SHEET_PALETTE,
    SHEET_SAVE,
    SHEET_SEARCH,
    STEM_DRAW,
    STEM_MATE,
    STEM_RUN,
    STEM_SEARCH,
    STEM_SKETCH,
    primary_stems,
)
from kenforma.ui.radial_menu_model import RadialItem         # noqa: E402
from ._ui_window import closing, without_gl                  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    """Settings go to a temp ini so palette recents do not touch the machine."""
    settings_file = tmp_path / 'palette-settings.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    with without_gl():
        w = KenformaMainWindow()
    yield w
    closing(w)


def _toolbar_commands(window):
    return [a for a in window._toolbar.actions() if not a.isSeparator()]


def _run_palette_key(window, query: str, key: str) -> None:
    window._open_command_palette()
    pal = window._command_palette
    pal._query.setText(query)
    idx = next(i for i, row in enumerate(pal._visible) if row.spec.key == key)
    pal._list.setCurrentRow(idx)
    pal._activate_current()


class TestIconStemToolbar:

    def test_at_most_twelve_commands(self, window):
        commands = _toolbar_commands(window)
        verbs = [a for a in commands if a.iconText() not in history_stems()]
        assert len(verbs) <= PRIMARY_TOOLBAR_LIMIT
        assert len(verbs) >= 8

    def test_every_button_has_an_icon_and_a_one_word_stem(self, window):
        stems = set(primary_stems()) | set(history_stems())
        for action in _toolbar_commands(window):
            assert not action.icon().isNull(), action.text()
            stem = action.iconText()
            assert stem in stems
            assert ' ' not in stem

    def test_history_group_sits_beside_run_in_part_and_sketch(self, window):
        """Always visible after Run. Hidden in one mode fails."""
        def _pin_run_history_sketch(actions):
            run = next(i for i, a in enumerate(actions) if a is window._run_action)
            assert actions[run + 1].isSeparator()
            assert actions[run + 2] is window._undo_toolbar_action
            assert actions[run + 3] is window._redo_toolbar_action
            assert actions[run + 4].isSeparator()
            assert actions[run + 5].iconText() == STEM_SKETCH

        actions = window._toolbar.actions()
        _pin_run_history_sketch(actions)
        stems = [a.iconText() for a in _toolbar_commands(window)]
        assert stems[stems.index(STEM_RUN) + 1] == STEM_UNDO
        assert stems[stems.index(STEM_RUN) + 2] == STEM_REDO

        window._sketch_on_standard('xy')
        assert window._viewport.sketch_draw_mode is True
        actions = window._toolbar.actions()
        _pin_run_history_sketch(actions)
        stems = [a.iconText() for a in _toolbar_commands(window)]
        assert stems[stems.index(STEM_RUN) + 1] == STEM_UNDO
        assert stems[stems.index(STEM_RUN) + 2] == STEM_REDO

    def test_sketch_mate_draw_search_are_primary(self, window):
        stems = {a.iconText() for a in _toolbar_commands(window)}
        assert {STEM_SKETCH, STEM_MATE, STEM_DRAW, STEM_SEARCH} <= stems

    def test_the_toolbar_style_is_icon_plus_text(self, window):
        style = window._toolbar.toolButtonStyle()
        assert style == Qt.ToolButtonStyle.ToolButtonTextUnderIcon

    def test_search_is_the_same_object_as_the_menu(self, window):
        assert window._search_action in window._toolbar.actions()
        assert window._search_action.shortcut().toString() == SHEET_PALETTE

    def test_search_tooltip_separates_save(self, window):
        tip = window._search_action.toolTip()
        assert tip == PALETTE_HINT
        assert 'Save stays' in tip
        assert SHEET_SAVE in tip

    def test_save_stays_ctrl_s(self, window):
        assert window._save_action.shortcut().toString() == SHEET_SAVE
        assert window._search_action.shortcut().toString() != SHEET_SAVE


class TestCommandPalette:

    def test_ctrl_k_opens_the_palette(self, window):
        assert not window._command_palette.isVisible()
        window._search_action.trigger()
        assert window._command_palette.isVisible()
        assert window._command_palette.windowTitle()
        window._command_palette.hide()

    def test_ctrl_k_toggles_it_closed(self, window):
        window._open_command_palette()
        assert window._command_palette.isVisible()
        window._toggle_command_palette()
        assert not window._command_palette.isVisible()

    def test_empty_state_is_the_decision_5_string(self, window):
        window._open_command_palette()
        window._command_palette._query.setText('xyzzy-not-a-command')
        assert window._command_palette._empty.isVisible()
        assert window._command_palette._empty.text() == PALETTE_EMPTY
        window._command_palette.hide()

    def test_placeholder_names_ctrl_k_and_save(self, window):
        painted = window._command_palette._query.placeholderText()
        assert painted == PALETTE_PLACEHOLDER
        assert SHEET_PALETTE in painted
        assert 'Save stays' in painted
        assert SHEET_SAVE in painted
        assert painted == 'Command palette (Ctrl+K; Save stays Ctrl+S)'

    def test_typing_hole_finds_the_live_action(self, window):
        window._open_command_palette()
        window._command_palette._query.setText('hole')
        titles = window._command_palette.visible_titles()
        assert titles
        assert any('Hole' in t for t in titles)
        window._command_palette.hide()

    def test_activating_a_row_fires_the_window_action(self, window):
        """Auto-run is a checkbox, not a modal — safe offscreen."""
        assert not window._auto_run_cb.isChecked()
        window._open_command_palette()
        window._command_palette._query.setText('debounce')
        titles = window._command_palette.visible_titles()
        assert titles and titles[0] == 'Auto-run'
        window._command_palette._list.setCurrentRow(0)
        window._command_palette._activate_current()
        assert window._auto_run_cb.isChecked()
        assert not window._command_palette.isVisible()
        window._auto_run_cb.setChecked(False)

    def test_harvest_covers_a_drawing_mark(self, window):
        """Long-tail Y14 rows stay in the palette, not a ribbon."""
        window._open_command_palette()
        window._command_palette._query.setText('datum')
        titles = window._command_palette.visible_titles()
        assert any('datum' in t.lower() for t in titles)
        window._command_palette.hide()

    def test_home_is_findable_in_the_palette(self, window):
        window._open_command_palette()
        window._command_palette._query.setText('home')
        titles = window._command_palette.visible_titles()
        assert titles
        assert any('Home' in t for t in titles)
        window._command_palette.hide()

    def test_s_is_not_a_window_wide_action(self, window):
        """The editor must still type the letter. S is viewport-only."""
        bound = []
        for action in window.actions():
            bound.extend(s.toString() for s in action.shortcuts())
        bar = window.menuBar()
        if bar is not None:
            for action in bar.actions():
                bound.extend(s.toString() for s in action.shortcuts())
                menu = action.menu()
                if menu is not None:
                    for child in menu.actions():
                        bound.extend(s.toString() for s in child.shortcuts())
        assert SHEET_SEARCH not in bound
        assert window._palette_s_shortcut.context() == (
            Qt.ShortcutContext.WidgetWithChildrenShortcut)
        assert window._palette_s_shortcut.parent() is window._viewport

    def test_empty_query_is_eight_commands_plus_all(self, window):
        window._open_command_palette()
        pal = window._command_palette
        titles = pal.visible_titles()
        assert titles[-1] == ALL_COMMANDS_TITLE
        commands = titles[:-1]
        assert len(commands) <= EMPTY_QUERY_LIMIT
        assert len(commands) == EMPTY_QUERY_LIMIT
        assert all(not title.startswith(MARK_AS_PREFIX) for title in commands)
        assert len(pal._bound) > EMPTY_QUERY_LIMIT
        assert pal._visible[-1].spec.key == ALL_COMMANDS_KEY
        pal.hide()

    def test_all_commands_shows_the_full_catalog(self, window):
        window._open_command_palette()
        pal = window._command_palette
        last = len(pal.visible_titles()) - 1
        assert pal.visible_titles()[last] == ALL_COMMANDS_TITLE
        pal._list.setCurrentRow(last)
        pal._activate_current()
        assert pal.isVisible()
        assert [row.spec.key for row in pal._visible] == [
            row.spec.key for row in pal._bound]
        shown = pal.visible_titles()
        assert len(shown) > EMPTY_QUERY_LIMIT
        assert ALL_COMMANDS_TITLE not in shown
        assert any(title.startswith(MARK_AS_PREFIX) for title in shown)
        pal.hide()

    def test_running_commands_fills_recents_most_recent_first(self, window):
        _run_palette_key(window, 'home', 'home')
        _run_palette_key(window, 'debounce', 'auto_run')
        _run_palette_key(window, 'home', 'home')
        assert window._palette_recent_keys() == ['home', 'auto_run']
        window._open_command_palette()
        pal = window._command_palette
        assert [row.spec.key for row in pal._visible[:2]] == [
            'home', 'auto_run']
        assert pal.visible_titles()[-1] == ALL_COMMANDS_TITLE
        keys = [row.spec.key for row in pal._visible
                if row.spec.key != ALL_COMMANDS_KEY]
        assert keys.count('home') == 1
        assert keys.count('auto_run') == 1
        pal.hide()

    def test_typing_searches_the_full_catalog(self, window):
        window._open_command_palette()
        pal = window._command_palette
        pal._query.setText('Mark as')
        titles = pal.visible_titles()
        assert len(titles) > EMPTY_QUERY_LIMIT
        assert any(title.startswith(MARK_AS_PREFIX) for title in titles)
        assert ALL_COMMANDS_TITLE not in titles
        pal._query.clear()
        restored = pal.visible_titles()
        assert restored[-1] == ALL_COMMANDS_TITLE
        assert len(restored) == EMPTY_QUERY_LIMIT + 1
        pal.hide()

    def test_blank_field_follows_sketch_and_drawing(self, window):
        assert window._palette_mode() == MODE_SOLID
        window._viewport._sketch_draw_mode = True
        assert window._palette_mode() == MODE_SKETCH
        window._open_command_palette()
        assert window._command_palette._visible[0].spec.key == 'sketch'
        window._command_palette.hide()
        window._viewport._sketch_draw_mode = False
        from pathlib import Path
        window._file_path = Path('sheet.kendraw')
        assert window._palette_mode() == PALETTE_MODE_DRAWING
        window._open_command_palette()
        assert window._command_palette._visible[0].spec.key == 'draw'
        titles = window._command_palette.visible_titles()
        assert all(not title.startswith(MARK_AS_PREFIX)
                   for title in titles[:-1])
        window._command_palette.hide()

    def test_one_recent_survives_a_qsettings_string(self, window):
        from kenforma.ui.primary_chrome import RECENT_COMMANDS_SETTING
        window._settings().setValue(RECENT_COMMANDS_SETTING, 'fit')
        assert window._palette_recent_keys() == ['fit']
        window._open_command_palette()
        assert window._command_palette._visible[0].spec.key == 'fit'
        window._command_palette.hide()

    def test_down_arrow_reaches_all_commands_and_still_moves(self, window):
        window._open_command_palette()
        pal = window._command_palette
        assert pal._list.currentRow() == 0
        down = QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Down,
            Qt.KeyboardModifier.NoModifier)
        pal.keyPressEvent(down)
        assert pal._list.currentRow() == 1
        pal._list.setCurrentRow(pal._list.count() - 1)
        assert pal._visible[-1].spec.key == ALL_COMMANDS_KEY
        pal._activate_current()
        assert pal.isVisible()
        pal._list.setCurrentRow(0)
        pal.keyPressEvent(down)
        assert pal._list.currentRow() == 1
        up = QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Up,
            Qt.KeyboardModifier.NoModifier)
        pal.keyPressEvent(up)
        assert pal._list.currentRow() == 0
        escape = QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier)
        pal.keyPressEvent(escape)
        assert not pal.isVisible()

    def test_ctrl_k_is_one_action(self, window):
        sequence = QKeySequence(SHEET_PALETTE).toString()
        carriers = [
            a for a in (window._search_action, window._new_action)
            if a.shortcut().toString() == sequence
        ]
        assert carriers == [window._search_action]
        assert window._search_action.shortcut().toString() == sequence


class TestModeChromeStaysLinguistic:

    def test_the_viewport_chip_reads_solid(self, window):
        chip = window._viewport._mode_chip
        assert chip.text() == INDICATOR_SOLID
        assert isinstance(chip, type(window._viewport._mode_chip))
        # A QLabel with a word — not an icon-only tool button.
        from PyQt6.QtWidgets import QLabel
        assert isinstance(chip, QLabel)

    def test_the_context_toolbar_keeps_its_labels(self, window):
        """U2 label-first for the right-click strip is not this bet."""
        from PyQt6.QtWidgets import QMenu

        menu = QMenu(window)
        window._add_context_toolbar(menu, [
            RadialItem(key='copy_id', label='Copy id'),
        ])
        buttons = menu.findChildren(QToolButton)
        assert buttons
        assert any(b.text() == 'Copy id' for b in buttons)


class TestShortcutSheetPinsThePalette:

    def test_the_sheet_names_ctrl_k_and_viewport_s(self):
        from kenforma.ui.shortcut_sheet import shortcut_sheet_rows

        sheet = SHORTCUT_SHEET_HTML
        pairs = shortcut_sheet_rows(sheet)
        rows = dict(pairs)
        assert SHEET_PALETTE in rows
        assert 'palette' in rows[SHEET_PALETTE].lower()
        assert SHEET_SEARCH in rows
        # S is CONTEXT_BRANCHES: palette over the 3D view, and snap
        # while a sketch is sitting. dict() keeps the last row.
        assert any(
            chord == SHEET_SEARCH and '3d view' in action.lower()
            for chord, action in pairs)
        assert any(
            chord == SHEET_SEARCH and 'toggle snap' in action.lower()
            for chord, action in pairs)
        assert SHEET_SAVE in rows
        assert 'save' in rows[SHEET_SAVE].lower()
        assert PALETTE_HINT.split('.')[0]  # non-empty
        assert SHEET_ALWAYS_TIER not in sheet
        assert 'Save stays Ctrl+S' in dict(ALWAYS_TIER_ROWS)[SHEET_SEARCH]
