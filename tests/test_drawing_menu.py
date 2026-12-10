"""Drawing menu on top of the #2565 buckets.

The baseline is that menu's 43 rows (five headings plus 38 verbs),
not the part menu's 86 rows. The palette's all-commands count is
separate (DRAWING_PALETTE_COUNT). With a drawing open the top is
eleven everyday commands in four groups, then four submenus. Tables
is not one of them. Diagnostic rows stay on the menu under a disabled
Advanced caption, and their shortcuts still fire. One More commands
row at the end of the top level opens the palette. Palette-tier rows
stay off the menu. A greyed verb stays out of Ctrl+K. Every drawing
verb, and every primary, overflow, or palette bucket row, is either
on that menu or found by Ctrl+K and run when picked.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QSettings                          # noqa: E402
from PyQt6.QtGui import QColor                              # noqa: E402
from PyQt6.QtTest import QTest                              # noqa: E402
from PyQt6.QtWidgets import (                               # noqa: E402
    QApplication, QColorDialog, QFileDialog, QMenu, QMessageBox,
)

from kenforma.ui.command_palette import (                   # noqa: E402
    BoundCommand, CommandPalette, bind_catalog, harvest_menu_commands,
)
from kenforma.ui.drawing_buckets import (                   # noqa: E402
    ADVANCED_SECTION, BUCKETS, GROUP_LABELS, MORE_COMMANDS_STEM,
    TIER_HIDE, TIER_OVERFLOW, TIER_PALETTE, TIER_PRIMARY,
    drawing_menu_groups, load_drawing_verbs, merged_strip_verbs,
)
from kenforma.ui.drawing_context import (                   # noqa: E402
    EXPERT_IDS, _rebuild_drawing_menu, refresh_verb_availability,
)
from kenforma.ui.mainwindow import KenformaMainWindow       # noqa: E402
from kenforma.ui.menu_walk import menu_label, strip_mnemonics, walk_menu  # noqa: E402
from kenforma.ui.primary_chrome import CommandSpec, filter_commands  # noqa: E402
from ._ui_window import closing, without_gl                 # noqa: E402

_FIXTURES = Path(__file__).resolve().parent / 'fixtures'
_SHORTCUTS = _FIXTURES / 'shortcut_snapshot.json'
_DRAWING_SHORTCUTS = _FIXTURES / 'drawing_shortcut_snapshot.json'
_BASELINE = _FIXTURES / 'drawing_menu_baseline.json'

#: Chords that must fire in a drawing. The third flag is whether the
#: row is on the Drawing menu.
_DRAWING_CHORDS = (
    ('Ctrl+\\', '_toggle_viewport', True),
    ('Ctrl+Shift+F', '_named_faces_action', True),
    ('Ctrl+Shift+T', '_pmi_action', True),
    ('Ctrl+Shift+D', '_suggest_action', True),
)

_TOP_LEVEL = [
    'standard_layout', 'base_view', 'section_view', 'detail_view', '---',
    '_suggest_action', 'dimension', 'gdt', 'datum_symbol', '---',
    'parts_list', 'balloon', '---',
    '_export_pdf_action', '---',
    'menu:Layout', 'menu:Annotate', 'menu:Sheet', 'menu:Check & Export',
    '---', '_search_action',
]

_LAYOUT_ROWS = [
    'drawing_preview:move', 'drawing_preview:fit', 'drawing_preview:1to1',
    'viewport:tabs', '---', 'assembly_view', 'auxiliary_view', 'break_view',
    'crop_view', '---',
    'drawing:advanced-caption', '_toggle_viewport', '_named_faces_action',
]
_ANNOTATE_ROWS = [
    'surface_finish', 'hole_callout', '---', 'weld', 'detail_callout',
    '---', 'drawing:advanced-caption', '_suggest_view_action',
]
_SHEET_ROWS = [
    'note', 'add_sheet', 'sheet', 'title_block', 'revise', 'release',
    'revision_block', '---', 'units',
]
_CHECK_ROWS = [
    '_export_svg_action', 'check', 'export_dxf', 'export_dxf_r2013',
    'export_dwg', '---',
    'rebuild_report', 'check_drawing', 'export_dwg_converter', '---',
    'drawing:advanced-caption', '_pmi_action', 'stale_part_refs',
]

#: Ctrl+K-only rows a drawing user still has to be able to find.
_PALETTE_QUERIES = (
    ('Insert all', 'insert_all'),
    ('Copy all', 'copy_all'),
    ('Declare dimension', 'declare_dimension'),
)


def _drawing_menu(win):
    for action in win.menuBar().actions():
        menu = action.menu()
        if menu is not None and menu_label(action) == 'Drawing':
            return menu
    raise AssertionError('Drawing menu missing')


def _shortcut_pairs(win):
    pairs = []
    seen = set()
    for action, _group in walk_menu(win.menuBar().actions(), ''):
        if id(action) in seen:
            continue
        seen.add(id(action))
        chord = action.shortcut().toString() if action.shortcut() else ''
        if chord:
            pairs.append([chord, menu_label(action)])
    return pairs


def _open(qapp, tmp_path, monkeypatch):
    del qapp
    settings_file = tmp_path / 'drawing-menu.ini'

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    with without_gl():
        return KenformaMainWindow()


def test_part_menu_keeps_mark_as_rows_and_shortcuts(qapp, tmp_path, monkeypatch):
    win = _open(qapp, tmp_path, monkeypatch)
    try:
        menu = _drawing_menu(win)
        labels = [menu_label(action) for action in menu.actions()]
        assert any(label.startswith('Mark as nX') for label in labels)
        assert all(action.menu() is None for action in menu.actions())
        expected = json.loads(_SHORTCUTS.read_text(encoding='utf-8'))
        assert _shortcut_pairs(win) == expected
        suggest = win._suggest_action
        assert suggest.shortcut().toString() == 'Ctrl+Shift+D'
    finally:
        closing(win)


def _ids(menu):
    found = {}

    def walk(actions):
        for action in actions:
            if action.isSeparator():
                continue
            command_id = str(action.property('kenforma_command_id') or '')
            if command_id:
                found[command_id] = action
            submenu = action.menu()
            if submenu is not None:
                walk(submenu.actions())

    walk(menu.actions())
    return found


def _shown(text: str) -> str:
    """User-visible label. ``&`` marks a mnemonic, ``&&`` is a literal &."""
    return strip_mnemonics(text)


def _top_marks(menu):
    marks = []
    for action in menu.actions():
        if action.isSeparator():
            marks.append(_shown(action.text()) or '---')
            continue
        if action.menu() is not None:
            marks.append(f'menu:{_shown(action.text())}')
            continue
        command_id = str(action.property('kenforma_command_id') or '')
        marks.append(command_id or _shown(action.text()))
    return marks


def _submenu(menu, title: str):
    for action in menu.actions():
        if action.menu() is not None and _shown(action.text()) == title:
            return action.menu()
    raise AssertionError(title)


def _carrier_live(action) -> bool:
    """A drawing chord counts when its row is on screen and can run."""
    try:
        return bool(action.isVisible()) and bool(action.isEnabled())
    except RuntimeError:
        return False


def _drawing_shortcut_pairs(win):
    """Chords whose carriers are visible and enabled in a drawing.

    Hide-tier part chords stay on the window but are neither visible
    nor enabled here, so they are not drawing shortcuts.
    """
    pairs = []
    seen_actions = set()
    seen_pairs = set()

    def _take(action):
        if id(action) in seen_actions:
            return
        seen_actions.add(id(action))
        if not _carrier_live(action):
            return
        try:
            chord = action.shortcut().toString() if action.shortcut() else ''
        except RuntimeError:
            return
        if not chord:
            return
        label = menu_label(action)
        if not label:
            return
        pair = (chord, label)
        if pair in seen_pairs:
            return
        pairs.append([chord, label])
        seen_pairs.add(pair)

    for action, _group in walk_menu(win.menuBar().actions(), ''):
        _take(action)
    for action in win.actions():
        _take(action)
    return pairs


def _enter(win):
    win._file_path = Path('probe.kendraw')
    win._update_drawing_target()
    assert win._ui_context() == 'drawing'
    return _drawing_menu(win)


def _title_matches(plain: str, title: str) -> bool:
    """Menu text, or the longer catalog name that starts with it.

    The PMI row's menu text is ``PMI`` and the palette title is
    ``PMI inspector``.
    """
    left = (plain or '').strip().casefold()
    right = (title or '').strip().casefold()
    return left == right or right.startswith(left + ' ')


def _bound_specs(win):
    bound = bind_catalog(
        win, harvest_menu_commands(win, context='drawing'),
        context='drawing',
    )
    return [row.spec for row in bound]


def test_drawing_menu_everyday_top_and_group_submenus(qapp, tmp_path, monkeypatch):
    win = _open(qapp, tmp_path, monkeypatch)
    try:
        menu = _enter(win)
        assert _top_marks(menu) == _TOP_LEVEL
        top = [action for action in menu.actions() if not action.isSeparator()]
        commands = [action for action in top if action.menu() is None]
        submenus = [action for action in top if action.menu() is not None]
        assert len(commands) == 12
        assert len(commands) <= 12
        everyday = [
            action for action in commands
            if str(action.property('kenforma_command_id') or '')
            != '_search_action'
        ]
        assert len(everyday) == 11
        groups = drawing_menu_groups(merged_strip_verbs())
        assert [_shown(action.text()) for action in submenus] == [
            GROUP_LABELS[bucket] for bucket in groups
        ]
        assert [action.text() for action in submenus] == [
            '&Layout', '&Annotate', 'S&heet', '&Check && Export',
        ]
        assert len(submenus) == 4
        assert len(submenus) <= 5
        assert 'menu:Tables' not in _top_marks(menu)
        palette_ids = {
            row.command_id for row in BUCKETS if row.drawing_tier == TIER_PALETTE
        }
        hide_ids = {
            row.command_id for row in BUCKETS if row.drawing_tier == TIER_HIDE
        }
        expected_rows = {
            'Layout': _LAYOUT_ROWS,
            'Annotate': _ANNOTATE_ROWS,
            'Sheet': _SHEET_ROWS,
            'Check & Export': _CHECK_ROWS,
        }
        for action in submenus:
            assert action.menu() is not None
            child_menu = action.menu()
            assert _top_marks(child_menu) == expected_rows[_shown(action.text())]
            assert all(
                child is not win._search_action
                for child in child_menu.actions()
            )
            for child in child_menu.actions():
                assert child.menu() is None
                if child.isSeparator():
                    continue
                command_id = str(child.property('kenforma_command_id') or '')
                assert command_id not in palette_ids
                assert command_id not in hide_ids
        present = _ids(menu)
        for command_id in EXPERT_IDS:
            assert command_id in present
            assert present[command_id].isVisible()
            assert present[command_id].isEnabled()
        for command_id in palette_ids:
            assert command_id not in present
        note = present['note']
        assert menu_label(note) == 'General notes…'
        assert 'parts_list' not in _top_marks(_submenu(menu, 'Sheet'))
    finally:
        closing(win)


def test_baseline_actions_stay_and_are_in_ctrl_k(qapp, tmp_path, monkeypatch):
    """Every #2565 verb is still a command. Tables is no longer a heading.

    The five diagnostic rows stay in their submenus. Verb rows are found
    by Ctrl+K on their mnemonic-free text. Headings are the submenu
    titles; #2565 never put those disabled rows in the palette, and they
    stay out. The top-level order is pinned above.
    """
    win = _open(qapp, tmp_path, monkeypatch)
    try:
        menu = _enter(win)
        assert _top_marks(menu) == _TOP_LEVEL
        present = _ids(menu)
        baseline = json.loads(_BASELINE.read_text(encoding='utf-8'))
        assert len(baseline) == 43
        assert 'heading:tables' not in present
        specs = _bound_specs(win)
        for row in baseline:
            command_id = row['command_id']
            if command_id == 'heading:tables':
                continue
            assert command_id in present, command_id
            action = present[command_id]
            rendered = menu_label(action)
            assert rendered == row['plain'], (
                command_id, action.text(), rendered,
            )
            if row['text'] != row['plain']:
                assert action.text() == row['text'], (
                    command_id, action.text(), row['text'],
                )
            else:
                assert rendered == row['text']
            chord = action.shortcut().toString() if action.shortcut() else ''
            assert chord == row['shortcut']
            if command_id.startswith('heading:'):
                continue
            plain = row['plain']
            hits = filter_commands(plain, specs)
            matched = any(_title_matches(plain, cmd.title) for cmd in hits)
            if action.isVisible() and not action.isEnabled():
                assert not matched, plain
                continue
            assert matched, (
                plain, [cmd.title for cmd in hits[:8]],
            )
    finally:
        closing(win)


def test_expert_rows_stay_under_advanced_and_in_ctrl_k(
        qapp, tmp_path, monkeypatch):
    win = _open(qapp, tmp_path, monkeypatch)
    try:
        menu = _enter(win)
        specs = _bound_specs(win)
        present = _ids(menu)
        for command_id in EXPERT_IDS:
            assert command_id in present
            action = present[command_id]
            assert action.isVisible() is True
            assert action.isEnabled() is True
            plain = menu_label(action)
            hits = filter_commands(plain, specs)
            assert any(_title_matches(plain, cmd.title) for cmd in hits), plain
        from PyQt6.QtGui import QFont
        caption = present['drawing:advanced-caption']
        assert caption.text() == ADVANCED_SECTION
        assert caption.isEnabled() is False
        assert caption.font().pixelSize() == 11
        assert caption.font().weight() == QFont.Weight.DemiBold
        assert all(cmd.title != ADVANCED_SECTION for cmd in specs)
        for title in ('Layout', 'Annotate', 'Check & Export'):
            marks = _top_marks(_submenu(menu, title))
            assert 'drawing:advanced-caption' in marks
            assert '_search_action' not in marks
        sheet = _top_marks(_submenu(menu, 'Sheet'))
        assert 'drawing:advanced-caption' not in sheet
        assert '_search_action' not in sheet
        assert _top_marks(menu)[-1] == '_search_action'
        assert not hasattr(win, '_drawing_expert_checkbox') or (
            win._drawing_expert_checkbox is None
        )
    finally:
        closing(win)


def test_drawing_chords_fire(qapp, tmp_path, monkeypatch):
    win = _open(qapp, tmp_path, monkeypatch)
    try:
        _enter(win)
        expected = json.loads(_DRAWING_SHORTCUTS.read_text(encoding='utf-8'))
        assert _drawing_shortcut_pairs(win) == expected
        assert _DRAWING_SHORTCUTS.read_bytes() != _SHORTCUTS.read_bytes()
        live = {pair[0] for pair in expected}
        assert {
            'F6', 'Ctrl+M', 'Ctrl+Shift+E', 'Ctrl+Shift+J', 'Ctrl+Shift+I',
            'Ctrl+Shift+3', 'Ctrl+Shift+4', 'Ctrl+Shift+H',
        }.isdisjoint(live)
        menu_ids = _ids(_drawing_menu(win))
        for chord, command_id, on_menu in _DRAWING_CHORDS:
            action = win._drawing_verb_actions[command_id]
            assert action.shortcut().toString() == chord
            assert action.isVisible() and action.isEnabled()
            assert (command_id in menu_ids) is on_menu
            fired = []
            action.triggered.connect(lambda *args: fired.append(True))
            _tap_shortcut(win, action)
            assert fired, chord
    finally:
        closing(win)


#: Part and assembly chords that do not apply while a drawing is open.
_DROPPED_IN_DRAWING = (
    ('F6', '_run_solve'),
    ('Ctrl+M', '_mate_action'),
    ('Ctrl+Shift+E', '_feature_dag_action'),
    ('Ctrl+Shift+J', '_jarvis_action'),
    ('Ctrl+Shift+I', '_interference_action'),
    ('Ctrl+Shift+3', '_presentation_action'),
    ('Ctrl+Shift+4', '_mate_distance_action'),
    ('Ctrl+Shift+H', '_hole_action'),
)


def test_dropped_chords_stay_off_the_sheet_and_palette(
        qapp, tmp_path, monkeypatch):
    """Those commands do not apply in a drawing.

    The Ctrl+? sheet and Ctrl+K must not show a binding the drawing
    does not have. Each command stays hide-tier for part and assembly.
    """
    from kenforma.ui.drawing_buckets import BY_ID, CONTEXT_DRAWING
    from kenforma.ui.drawing_context import shortcut_sheet_html
    from kenforma.ui.shortcut_sheet import shortcut_sheet_rows

    dropped = {chord for chord, _command_id in _DROPPED_IN_DRAWING}
    win = _open(qapp, tmp_path, monkeypatch)
    try:
        before = {
            chord for chord, _action in shortcut_sheet_rows(
                shortcut_sheet_html(win))
        }
        assert dropped <= before
        _enter(win)
        shown = {
            chord for chord, _action in shortcut_sheet_rows(
                shortcut_sheet_html(win))
        }
        assert dropped.isdisjoint(shown)
        assert 'Ctrl+K' in shown and 'F5' in shown
        win._open_command_palette()
        bound_chords = {
            row.spec.shortcut
            for row in win._command_palette._bound
            if row.spec.shortcut
        }
        assert dropped.isdisjoint(bound_chords)
        win._command_palette._show_all = True
        win._command_palette._on_query('')
        labels = [
            win._command_palette._list.item(index).text()
            for index in range(win._command_palette._list.count())
        ]
        for chord in dropped:
            assert all(chord not in label for label in labels), chord
        for chord, command_id in _DROPPED_IN_DRAWING:
            row = BY_ID[command_id]
            assert row.drawing_tier == TIER_HIDE, chord
            assert CONTEXT_DRAWING not in row.contexts, command_id
        root = Path(__file__).resolve().parents[1]
        source = (root / 'kenforma/ui/mainwindow.py').read_text(encoding='utf-8')
        assert 'shortcut_sheet_html(self)' in source
    finally:
        if getattr(win, '_command_palette', None) is not None:
            win._command_palette.hide()
        closing(win)


def test_every_drawing_verb_renders_its_label(qapp, tmp_path, monkeypatch):
    """Rendered menu text is the verb label.

    ``GD&T`` and ``Sheet size & scale`` keep the ampersand. Note's menu
    row is General notes…; the verb label stays Note.
    """
    win = _open(qapp, tmp_path, monkeypatch)
    try:
        menu = _enter(win)
        present = _ids(menu)
        for verb in load_drawing_verbs():
            assert verb.id in present, verb.id
            action = present[verb.id]
            if verb.id == 'note':
                assert verb.label == 'Note'
                assert menu_label(action) == 'General notes…'
                continue
            if verb.id == 'revision_block':
                assert verb.label == 'Revision table'
                assert menu_label(action) == 'Revision history'
                continue
            if verb.id == 'revise':
                assert verb.label == 'Revise'
                assert menu_label(action) == 'Revise…'
                continue
            assert menu_label(action) == verb.label, (
                verb.id, action.text(), menu_label(action),
            )
        assert menu_label(present['gdt']) == 'GD&T'
        assert present['gdt'].text() == 'GD&&T'
        assert menu_label(present['sheet']) == 'Sheet size & scale'
        assert present['sheet'].text() == 'Sheet size && scale'
    finally:
        closing(win)


def test_ctrl_k_keywords_find_the_drawing_command(qapp, tmp_path, monkeypatch):
    """'gd&t' ranks GD&T first only while a face or dimension is selected.

    An empty sheet greys GD&T out, and a refused verb stays out of
    Ctrl+K. Selecting a face enables the command; the title is the
    literal ``GD&T``. ``revision`` finds Revise…; ``revision block``
    finds Revision history.
    """
    win = _open(qapp, tmp_path, monkeypatch)
    try:
        _enter(win)
        gdt = win._drawing_verb_actions['gdt']
        assert menu_label(win._drawing_verb_actions['gdt']) == 'GD&T'
        assert gdt.text() == 'GD&&T'
        assert gdt.isEnabled() is False
        specs = _bound_specs(win)
        refused = filter_commands('gd&t', specs)
        assert all(cmd.title != 'GD&T' for cmd in refused)
        win._drawing_hit = type('FaceHit', (), {'face_id': 'Block.top'})()
        refresh_verb_availability(win)
        assert gdt.isEnabled() is True
        specs = _bound_specs(win)
        hits = filter_commands('gd&t', specs)
        assert hits, hits
        assert hits[0].title == 'GD&T'
        assert any(cmd.title == 'PMI inspector' for cmd in hits[1:])
        for query, title in (
            ('bom', 'Parts list'),
            ('bill of materials', 'Parts list'),
            ('section view', 'Section'),
            ('detail view', 'Detail'),
            ('revision', 'Revise…'),
            ('revision block', 'Revision history'),
        ):
            found = filter_commands(query, specs)
            assert found, query
            assert found[0].title == title, (query, [cmd.title for cmd in found[:5]])
    finally:
        closing(win)


def _tap_shortcut(win, action) -> None:
    sequence = action.shortcut()
    assert sequence.count() == 1, sequence.toString()
    combo = sequence[0]
    win.show()
    win.activateWindow()
    QTest.qWait(50)
    QTest.keyClick(win, combo.key(), combo.keyboardModifiers())
    QApplication.processEvents()


def test_ctrl_k_runs_an_advanced_row(qapp, tmp_path, monkeypatch):
    win = _open(qapp, tmp_path, monkeypatch)
    palette = None
    try:
        _enter(win)
        action = win._pmi_action
        assert '_pmi_action' in _ids(_drawing_menu(win))
        assert action.isVisible() and action.isEnabled()
        bound = bind_catalog(
            win, harvest_menu_commands(win, context='drawing'),
            context='drawing',
        )
        row = next(item for item in bound if item.source is action)
        before = action.isChecked()
        palette = CommandPalette(win)
        palette._visible = [row]
        palette._list.addItem(row.spec.title)
        palette._list.setCurrentRow(0)
        palette._activate_current()
        QApplication.processEvents()
        assert action.isChecked() is not before
    finally:
        if palette is not None:
            palette.close()
        closing(win)


def test_disabled_action_is_not_offered_or_logged(qapp, tmp_path, monkeypatch):
    win = _open(qapp, tmp_path, monkeypatch)
    palette = None
    try:
        _enter(win)
        dimension = win._drawing_verb_actions['dimension']
        assert dimension.isVisible()
        assert dimension.isEnabled() is False
        bound = bind_catalog(
            win, harvest_menu_commands(win, context='drawing'),
            context='drawing',
        )
        refused = []
        for verb in load_drawing_verbs():
            action = win._drawing_verb_actions[verb.id]
            if action.isEnabled():
                continue
            refused.append(verb.id)
            plain = menu_label(action)
            assert all(row.source is not action for row in bound), verb.id
            assert not any(
                row.spec.key == verb.id or _title_matches(plain, row.spec.title)
                for row in bound
            ), verb.id
        assert 'dimension' in refused
        for row in bound:
            source = row.source
            if source is None or not hasattr(source, 'isVisible'):
                continue
            if source.isVisible():
                assert source.isEnabled(), menu_label(source)
        ran = []
        spec = CommandSpec('dimension', 'Dimension', group='Drawing')
        palette = CommandPalette(win)
        palette._recent_keys = ['save']
        palette._visible = [BoundCommand(
            spec=spec, trigger=lambda: ran.append('ran'), source=dimension,
        )]
        palette._list.addItem('Dimension')
        palette._list.setCurrentRow(0)
        palette._activate_current()
        assert ran == []
        assert palette._recent_keys == ['save']
    finally:
        if palette is not None:
            palette.close()
        closing(win)


def test_rebuilding_the_menu_does_not_leak_submenus(qapp, tmp_path, monkeypatch):
    win = _open(qapp, tmp_path, monkeypatch)
    try:
        menu = _enter(win)
        first = len(menu.findChildren(QMenu))
        assert first == 4
        for _ in range(4):
            _rebuild_drawing_menu(win)
        assert len(menu.findChildren(QMenu)) == first
    finally:
        closing(win)


def test_more_commands_opens_the_palette(qapp, tmp_path, monkeypatch):
    win = _open(qapp, tmp_path, monkeypatch)
    try:
        menu = _enter(win)
        more = menu.actions()[-1]
        assert more is win._search_action
        edit = next(
            action.menu()
            for action in win.menuBar().actions()
            if action.menu() is not None and menu_label(action) == 'Edit'
        )
        assert any(action is win._search_action for action in edit.actions())
        assert more.text() == MORE_COMMANDS_STEM
        assert menu_label(more) == MORE_COMMANDS_STEM
        assert '\t' not in more.text()
        assert more.shortcut().toString() == 'Ctrl+K'
        carriers = []
        seen = set()
        for action, _group in walk_menu(win.menuBar().actions(), ''):
            if id(action) in seen:
                continue
            seen.add(id(action))
            chord = action.shortcut().toString() if action.shortcut() else ''
            if chord == 'Ctrl+K':
                carriers.append(action)
        for action in win.actions():
            if id(action) in seen:
                continue
            seen.add(id(action))
            try:
                chord = action.shortcut().toString() if action.shortcut() else ''
            except RuntimeError:
                continue
            if chord == 'Ctrl+K':
                carriers.append(action)
        assert carriers == [win._search_action]
        more.trigger()
        QApplication.processEvents()
        palette = win._command_palette
        assert palette.isVisible()
        palette.hide()
    finally:
        closing(win)


def test_drawing_menus_show_tooltips(qapp, tmp_path, monkeypatch):
    """#3101 pin: Drawing menu and its four submenus show tooltips.

    Unquarantined, and unmarked so it stays in hardware quick's
    ``-n 8`` pool (the step that segfaulted). ``toolTipsVisible()``
    is True on the Drawing menu and on Layout, Annotate, Sheet, and
    Check & Export. Disabled-reason tips show on Windows and Linux.
    The macOS native menu shows none.
    """
    win = _open(qapp, tmp_path, monkeypatch)
    try:
        menu = _enter(win)
        assert menu.toolTipsVisible() is True
        titles = []
        for action in menu.actions():
            child = action.menu()
            if child is None:
                continue
            assert child.toolTipsVisible() is True
            titles.append(menu_label(action))
        assert titles == ['Layout', 'Annotate', 'Sheet', 'Check & Export']
    finally:
        closing(win)


def test_part_only_drawing_disables_parts_list_and_balloon(
        qapp, tmp_path, monkeypatch):
    """A part drawing greys Parts list and Balloon, and says why."""
    win = _open(qapp, tmp_path, monkeypatch)
    try:
        _enter(win)
        win._editor.setText("part = d.load_part('block.kenforma')\n")
        drawing = type('Drawing', (), {})()
        result = type('Result', (), {'drawing': drawing})()
        win._view_drag_panel = type('Panel', (), {'result': result})()
        refresh_verb_availability(win)
        parts = win._drawing_verb_actions['parts_list']
        balloon = win._drawing_verb_actions['balloon']
        assert parts.isVisible() and parts.isEnabled() is False
        assert balloon.isVisible() and balloon.isEnabled() is False
        for action, reason in (
            (parts, 'not an assembly'),
            (balloon, 'needs an assembly view'),
        ):
            assert reason in action.statusTip()
            assert reason in (action.toolTip() or '')
        bound = bind_catalog(
            win, harvest_menu_commands(win, context='drawing'),
            context='drawing',
        )
        assert all(row.source is not parts for row in bound)
        assert all(row.source is not balloon for row in bound)
    finally:
        closing(win)


def test_palette_only_rows_stay_in_ctrl_k(qapp, tmp_path, monkeypatch):
    win = _open(qapp, tmp_path, monkeypatch)
    try:
        win._file_path = Path('probe.kendraw')
        win._update_drawing_target()
        menu = _drawing_menu(win)
        leaf_text = []
        for action in menu.actions():
            submenu = action.menu()
            if submenu is None:
                if not action.isSeparator():
                    leaf_text.append(menu_label(action))
                continue
            for child in submenu.actions():
                if child.isSeparator():
                    continue
                leaf_text.append(menu_label(child))
        for label in (
            'Insert all', 'Copy all', 'Declare dimension',
            'Declare tolerance', 'Mark as datum', 'Place PMI here',
        ):
            assert not any(text.startswith(label) for text in leaf_text), label

        bound = bind_catalog(
            win, harvest_menu_commands(win, context='drawing'),
            context='drawing',
        )
        specs = [row.spec for row in bound]
        for query, key in _PALETTE_QUERIES:
            hits = filter_commands(query, specs)
            assert any(cmd.key == key for cmd in hits), (query, hits)
        # Hide-tier modifiers stay off the drawing palette. Part context
        # still has them on the menu (covered above).
        assert not any(
            cmd.title.startswith('Mark as nX') for cmd in specs
        )
        assert win._suggest_action.shortcut().toString() == 'Ctrl+Shift+D'
    finally:
        closing(win)


_REACH_TIERS = (TIER_PRIMARY, TIER_OVERFLOW, TIER_PALETTE)

#: Catalog handlers Ctrl+K binds by name. The spy replaces them before
#: bind_catalog, so a pick records the id and does not open a dialog.
_SPIED_HANDLERS = {
    'open_hour_path_sample': ('open_hour_path_sample', 'open_hour_sample'),
    'open_sample_bracket': ('open_sample_bracket', 'open_bracket'),
    '_toggle_auto_run_from_palette': ('_auto_run_cb', 'auto_run'),
    '_export_step': ('_export_step', 'export_step'),
    '_place_datum_from_menu': ('_place_datum_from_menu', 'mark_datum'),
    '_place_tolerance_from_menu': (
        '_place_tolerance_from_menu', 'declare_tolerance',
    ),
    '_place_dimension_from_menu': (
        '_place_dimension_from_menu', 'declare_dimension',
    ),
    '_place_present_from_menu': ('_place_present_from_menu', 'place_pmi'),
}


def _reach_targets():
    """Drawing verbs plus every primary, overflow, and palette bucket row."""
    targets = []
    seen = set()
    for verb in load_drawing_verbs():
        if verb.id in seen:
            continue
        seen.add(verb.id)
        targets.append((verb.id, ''))
    for row in BUCKETS:
        if row.drawing_tier not in _REACH_TIERS or row.command_id in seen:
            continue
        seen.add(row.command_id)
        targets.append((row.command_id, row.palette_key))
    return targets


def _bound_row(bound, command_id, palette_key):
    by_key = {}
    by_id = {}
    for item in bound:
        by_key.setdefault(item.spec.key, item)
        source = item.source
        if source is None or not hasattr(source, 'property'):
            continue
        found = str(source.property('kenforma_command_id') or '')
        if found:
            by_id.setdefault(found, item)
    if palette_key and palette_key in by_key:
        return by_key[palette_key]
    if command_id in by_id:
        return by_id[command_id]
    return by_key.get(command_id)


def _stub_modal_dialogs(monkeypatch) -> None:
    """Keep a real slot from blocking when the palette fires it."""
    monkeypatch.setattr(QMessageBox, 'information', lambda *a, **k: None)
    monkeypatch.setattr(QMessageBox, 'warning', lambda *a, **k: None)
    monkeypatch.setattr(QMessageBox, 'critical', lambda *a, **k: None)
    monkeypatch.setattr(
        QFileDialog, 'getSaveFileName', lambda *a, **k: ('', ''),
    )
    monkeypatch.setattr(
        QFileDialog, 'getOpenFileName', lambda *a, **k: ('', ''),
    )
    monkeypatch.setattr(QColorDialog, 'getColor', lambda *a, **k: QColor())


def test_every_verb_and_bucket_row_is_on_the_menu_or_runs_from_ctrl_k(
        qapp, tmp_path, monkeypatch):
    """A new verb is reachable, or this fails.

    Rows on the Drawing menu count as reachable, including a greyed
    verb and an Advanced row. Anything else has to be found by Ctrl+K,
    and picking it has to call the handler.
    """
    from kenforma.ui import drawing_context as drawing_context_mod

    calls = set()

    def _spy_dispatch(window, key, **_kwargs):
        calls.add(str(key))

    _stub_modal_dialogs(monkeypatch)
    win = _open(qapp, tmp_path, monkeypatch)
    palette = None
    try:
        for method, idents in _SPIED_HANDLERS.items():
            recorded = tuple(idents)

            def _spy(*_args, _ids=recorded, **_kwargs):
                calls.update(_ids)

            monkeypatch.setattr(win, method, _spy, raising=False)
        menu = _enter(win)
        monkeypatch.setattr(
            drawing_context_mod, 'dispatch_verb', _spy_dispatch,
        )
        present = _ids(menu)
        targets = _reach_targets()
        verb_ids = {verb.id for verb in load_drawing_verbs()}
        bucket_ids = {
            row.command_id for row in BUCKETS
            if row.drawing_tier in _REACH_TIERS
        }
        covered = {command_id for command_id, _key in targets}
        assert verb_ids <= covered
        assert bucket_ids <= covered
        assert len(verb_ids) >= 20
        assert len(bucket_ids) >= 20
        bound = bind_catalog(
            win, harvest_menu_commands(win, context='drawing'),
            context='drawing',
        )
        specs = [row.spec for row in bound]
        palette = CommandPalette(win)
        on_menu = []
        ran = []
        missing = []
        silent = []
        for command_id, palette_key in targets:
            if command_id in present:
                on_menu.append(command_id)
                continue
            row = _bound_row(bound, command_id, palette_key)
            if row is None:
                missing.append(command_id)
                continue
            hits = filter_commands(row.spec.title, specs)
            if not any(cmd.key == row.spec.key for cmd in hits):
                missing.append(command_id)
                continue
            source = row.source
            if source is not None and hasattr(source, 'triggered'):
                source.triggered.connect(
                    lambda *_a, ident=command_id, key=palette_key: (
                        calls.add(ident), calls.add(key),
                    ),
                )
            before = set(calls)
            palette._list.clear()
            palette._visible = [row]
            palette._list.addItem(row.spec.title)
            palette._list.setCurrentRow(0)
            palette._activate_current()
            QApplication.processEvents()
            if command_id in calls or (palette_key and palette_key in calls):
                ran.append(command_id)
            else:
                silent.append((command_id, sorted(calls - before)))
        assert missing == [], missing
        assert silent == [], silent
        assert '_pmi_action' in on_menu
        assert 'stale_part_refs' in on_menu
        for command_id in (
            'suggest:insert_all', 'suggest:copy_all',
            '_place_dimension_from_menu', '_place_tolerance_from_menu',
            '_place_datum_from_menu', '_place_present_from_menu',
            '_export_step',
        ):
            assert command_id in ran, command_id
        assert 'datum_symbol' in on_menu
        assert 'datum_symbol' in _TOP_LEVEL
        assert len(on_menu) >= 12
        assert len(ran) >= 15
    finally:
        if palette is not None:
            palette.close()
        closing(win)


@pytest.fixture
def qapp():
    yield QApplication.instance() or QApplication([])
