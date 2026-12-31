"""
tests/test_shortcut_sheet.py
============================
The Ctrl+? sheet is a short list of real keyboard shortcuts, written
for the person using the app.

The row-count and wording checks do not need Qt. The chord check
builds a ``KenformaMainWindow`` offscreen and resolves every listed
chord to a ``QAction`` shortcut, a ``QShortcut``, or a gesture the
window already binds (Hold M, the numpad views, the ViewCube, and
Ctrl+1…9 on Open Recent).
"""

from __future__ import annotations

import re

import pytest

from kenforma.ui.primary_chrome import (
    CHORD_PALETTE,
    CHORD_PALETTE_VIEW,
    CHORD_TOGGLE_VIEWPORT,
    HELP_CHORDS,
)
from kenforma.ui.shortcut_sheet import (
    SHORTCUT_SHEET_GROUPS,
    SHORTCUT_SHEET_HTML,
    SHORTCUT_SHEET_ROW_LIMIT,
    shortcut_sheet_rows,
)

#: Developer notes that used to fill this sheet. A row that matches
#: any of these is not something an end user should read.
_INTERNAL_NOTE = (
    re.compile(r'#\d+'),
    re.compile(r'redo', re.IGNORECASE),
    re.compile(r'Wave', re.IGNORECASE),
    re.compile(r'seat', re.IGNORECASE),
    re.compile(r'leftover', re.IGNORECASE),
)

_HEADINGS = (
    'File',
    'View / Navigate',
    'Sketch',
    'Model',
    'Drawing',
    'Help',
)


def _rows():
    return shortcut_sheet_rows(SHORTCUT_SHEET_HTML)


class TestTheSheetIsShortAndPlain:

    def test_there_are_at_most_forty_rows(self):
        rows = _rows()
        assert rows
        assert len(rows) <= SHORTCUT_SHEET_ROW_LIMIT
        assert len(rows) == sum(len(group) for _, group in SHORTCUT_SHEET_GROUPS)

    def test_no_row_carries_an_internal_note(self):
        bad = []
        for chord, action in _rows():
            text = f'{chord} {action}'
            for pattern in _INTERNAL_NOTE:
                if pattern.search(text):
                    bad.append((pattern.pattern, text))
        assert bad == []

    def test_groups_are_the_user_facing_ones(self):
        headings = [heading for heading, _rows in SHORTCUT_SHEET_GROUPS]
        assert headings == [
            'File', 'View / Navigate', 'Sketch', 'Model', 'Drawing', 'Help',
        ]
        found = re.findall(r'<h3>(.*?)</h3>', SHORTCUT_SHEET_HTML)
        assert found == list(_HEADINGS)

    def test_commit_and_push_is_not_listed_under_ctrl_shift_p(self):
        for chord, action in _rows():
            assert chord != 'Ctrl+Shift+P'
            lowered = action.lower()
            assert 'commit' not in lowered or chord == 'Ctrl+Shift+G'
            assert 'push' not in lowered

    def test_context_menu_row_is_shift_f10_slash_menu(self):
        from kenforma.ui.primary_chrome import (
            CHORD_CONTEXT_MENU, CONTEXT_MENU_SHEET_ACTION,
        )

        assert CHORD_CONTEXT_MENU == 'Shift+F10 / Menu'
        assert CONTEXT_MENU_SHEET_ACTION == (
            'Open the context menu for the selection')
        assert dict(_rows())[CHORD_CONTEXT_MENU] == CONTEXT_MENU_SHEET_ACTION

    def test_ctrl_backslash_describes_the_viewport_toggle(self):
        rows = dict(_rows())
        assert 'Ctrl+\\' in rows
        action = rows['Ctrl+\\'].lower()
        assert '3d view' in action
        assert 'show or hide' in action

    def test_ctrl_shift_g_is_the_commit_chord(self):
        rows = dict(_rows())
        assert 'commit' in rows['Ctrl+Shift+G'].lower()
        assert 'message' in rows['Ctrl+Shift+G'].lower()

    def test_rows_are_the_primary_chrome_registry(self):
        """The sheet is HELP_CHORDS, not a second list."""
        assert _rows() == tuple((row.chord, row.action) for row in HELP_CHORDS)
        flat = tuple(row for _heading, rows in SHORTCUT_SHEET_GROUPS for row in rows)
        assert flat == _rows()

    def test_sheet_text_has_no_pr_numbers_or_redo_caveat(self):
        visible = re.sub(
            r'<style>.*?</style>', '', SHORTCUT_SHEET_HTML, flags=re.DOTALL)
        assert re.search(r'#\d{3,}', visible) is None
        assert 'not a redo' not in visible.lower()

    def test_ctrl_backslash_is_one_character_in_html(self):
        """The registry chord is one backslash, painted as &#92;."""
        assert CHORD_TOGGLE_VIEWPORT == 'Ctrl+\\'
        assert CHORD_TOGGLE_VIEWPORT.count('\\') == 1
        assert 'Ctrl+&#92;' in SHORTCUT_SHEET_HTML
        assert '<td>Ctrl+\\</td>' not in SHORTCUT_SHEET_HTML
        assert dict(_rows())[CHORD_TOGGLE_VIEWPORT]

    def test_palette_rows_say_command_palette(self):
        # S is also the sketch-snap chord. dict() would keep only the last.
        for chord in (CHORD_PALETTE, CHORD_PALETTE_VIEW):
            actions = [action for key, action in _rows() if key == chord]
            assert any('Command palette' in action for action in actions)
            assert all('Command search' not in action for action in actions)
            assert all('command search' not in action.lower() for action in actions)

    def test_viewport_toggle_binding_uses_the_registry_chord(self):
        from pathlib import Path

        source = Path(__file__).resolve().parents[1].joinpath(
            'kenforma', 'ui', 'mainwindow.py').read_text(encoding='utf-8')
        assert 'CHORD_TOGGLE_VIEWPORT' in source
        assert "_toggle_viewport, 'Ctrl+\\\\'" not in source
        assert '_toggle_viewport, "Ctrl+\\\\"' not in source

    def test_no_chord_appears_twice(self):
        """A chord is listed once.

        F, Ctrl+K, and S are the exception: each letter is a context
        branch, and the sheet says what that context does.
        """
        from collections import Counter

        chords = [chord for chord, _action in _rows()]
        repeated = {
            chord: count for chord, count in Counter(chords).items()
            if count != 1
        }
        assert repeated == {'F': 2, 'Ctrl+K': 2, 'S': 2}
        by_chord: dict[str, list[str]] = {}
        for chord, action in _rows():
            by_chord.setdefault(chord, []).append(action)
        assert by_chord['F'] == [
            'Fit the model in the 3D view',
            'Fit the sheet',
        ]
        assert by_chord['Ctrl+K'] == [
            'Open the Command palette',
            'Open the Command palette',
        ]
        assert by_chord['S'] == [
            'Open the Command palette while the 3D view is focused',
            'Toggle snap, while sketching',
        ]

    def test_restored_gestures_are_on_the_sheet(self):
        from kenforma.ui.primary_chrome import CHORD_RECENT

        rows = dict(_rows())
        assert 'Hold M' in rows
        assert rows['Hold M'] == (
            'Hold-to-mate while the pointer is over the 3D view, or the '
            '3D view has focus; release leaves. Otherwise click the 3D view'
        )
        assert 'Numpad 1 / 3 / 7 / 0' in rows
        assert rows['Numpad 1 / 3 / 7 / 0'] == (
            'Front, Right, Top, or Isometric unless a text field has focus'
        )
        assert 'ViewCube' in rows
        assert rows['ViewCube'] == (
            'Click Front, Top, Right, or any face, edge, or corner'
        )
        assert CHORD_RECENT == 'Ctrl+1 … Ctrl+9'
        assert rows['Ctrl+1 … Ctrl+9'] == 'Open recent file 1–9'
        assert len(_rows()) <= SHORTCUT_SHEET_ROW_LIMIT


def _repo_text(*parts: str) -> str:
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    return root.joinpath(*parts).read_text(encoding='utf-8')


class TestEverySheetRowIsARegisteredBinding:
    """A sheet row names a binding the window already has.

    Hold M and the numpad views are the viewport key filter. The
    ViewCube is the corner widget. Ctrl+1…9 are the Open Recent
    actions. Everything else is a QAction or QShortcut constant the
    window passes to ``setShortcut``.
    """

    def test_every_sheet_row_maps_to_a_registered_binding(self):
        import kenforma.ui.primary_chrome as chrome
        from kenforma.ui.mate_chrome import SHEET_HOLD
        from kenforma.ui.primary_chrome import (
            CHORD_CONTEXT_MENU,
            CHORD_NUMPAD_VIEWS,
            CHORD_RECENT,
            CHORD_VIEWCUBE,
        )

        from kenforma.ui.shortcut_registry import explicit_standard_chords

        main = '\n'.join(
            _repo_text('kenforma', 'ui', name)
            for name in (
                'mainwindow.py',
                '_mw_drawing_annotations.py',
                '_mw_sketch_tools.py',
                '_mw_analysis_docks.py',
            )
        )
        keys = _repo_text('kenforma', 'ui', 'viewport_keys.py')
        viewport = _repo_text('kenforma', 'ui', 'viewport.py')
        standard = {
            'Ctrl+N': 'StandardKey.New',
            'Ctrl+O': 'StandardKey.Open',
            'Ctrl+S': 'StandardKey.Save',
            'Ctrl+Z': 'StandardKey.Undo',
            'Ctrl+Y': 'StandardKey.Redo',
        }
        promised = {
            chord
            for rows in explicit_standard_chords().values()
            for chord in rows
        }
        missing = []
        for chord, _action in _rows():
            if chord == SHEET_HOLD:
                ok = (
                    'def is_plain_m' in keys
                    and 'def _hold_mate_mode' in main
                    and 'def _mate_hold_is_aimed' in main
                )
            elif chord == CHORD_NUMPAD_VIEWS:
                ok = (
                    'NUMPAD_VIEWS' in keys
                    and 'Key_1' in keys and 'Key_3' in keys
                    and 'Key_7' in keys and 'Key_0' in keys
                    and 'def _snap_numpad_view' in main
                )
            elif chord == CHORD_VIEWCUBE:
                ok = (
                    'def _setup_viewcube' in viewport
                    and 'ViewCubeWidget' in viewport
                )
            elif chord == CHORD_RECENT:
                ok = "setShortcut(f'Ctrl+{i+1}')" in main
            elif chord == CHORD_CONTEXT_MENU:
                ok = (
                    'Key_Menu' in keys
                    and 'Key_F10' in keys
                    and 'def _route_context_menu_key' in keys
                    and 'def _open_viewport_menu_from_keyboard' in main
                )
            elif chord in standard:
                ok = standard[chord] in main or (
                    chord in promised and 'explicit_standard_chords' in main
                )
            elif chord in promised:
                ok = 'explicit_standard_chords' in main
            else:
                names = [
                    name for name, value in vars(chrome).items()
                    if name.startswith('CHORD_') and value == chord
                ]
                ok = any(name in main for name in names)
            if not ok:
                missing.append(chord)
        assert missing == []


_NOT_ON_SHEET = (
    'not on the ctrl+? sheet',
    'no keyboard shortcut',
)


def _keyboard_section(text: str) -> str:
    start = text.index('## Keyboard shortcuts')
    rest = text[start:]
    nxt = rest.find('\n## ', len('## Keyboard shortcuts'))
    if nxt == -1:
        return rest
    return rest[:nxt]


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip('|').split('|')]


def _markdown_tables(section: str):
    lines = section.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        if (
            line.startswith('|')
            and index + 1 < len(lines)
            and set(lines[index + 1].replace('|', '').replace(':', '').strip())
            <= {'-'}
            and '-' in lines[index + 1]
        ):
            header = _cells(line)
            index += 2
            rows = []
            while index < len(lines) and lines[index].startswith('|'):
                rows.append(_cells(lines[index]))
                index += 1
            yield header, rows
            continue
        index += 1


def _marked_off_sheet(text: str) -> bool:
    lowered = text.lower()
    return any(mark in lowered for mark in _NOT_ON_SHEET)


def _canon_chord(token: str) -> str:
    token = token.strip()
    if token.startswith('Cmd/Ctrl+'):
        return 'Ctrl+' + token[len('Cmd/Ctrl+'):]
    return token


def _on_sheet(token: str, chords: set[str]) -> bool:
    canon = _canon_chord(token)
    if canon in chords:
        return True
    if re.fullmatch(r'Ctrl\+[1-9]', canon) and 'Ctrl+1 … Ctrl+9' in chords:
        return True
    return False


def _looks_like_binding(token: str, chords: set[str]) -> bool:
    if _on_sheet(token, chords):
        return True
    if token.startswith(('Ctrl', 'Cmd', 'Alt+', 'Numpad', 'Hold ')):
        return True
    if token in {'Home', 'ViewCube', 'S', 'F', 'I'}:
        return True
    return re.fullmatch(r'F\d+', token) is not None


def _install_shortcut_tokens(text: str):
    """``(token, row_text, marked)`` from every table in the shortcut section."""
    found = []
    for header, rows in _markdown_tables(_keyboard_section(text)):
        if not header:
            continue
        for row in rows:
            blob = ' | '.join(row)
            marked = _marked_off_sheet(blob)
            if header[0] == 'Shortcut':
                spans = re.findall(r'`([^`]+)`', row[0])
                tokens = spans or ([row[0]] if row[0] else [])
            else:
                tokens = re.findall(r'`([^`]+)`', blob)
            for token in tokens:
                token = token.strip()
                if token:
                    found.append((token, blob, marked))
    return found


class TestInstallShortcutTableMatchesTheSheet:
    """INSTALL.md's shortcut tables and the Ctrl+? sheet name the same
    bindings. A row that is not on the sheet says so."""

    @staticmethod
    def _install() -> str:
        return _repo_text('INSTALL.md')

    def test_every_install_binding_is_on_the_sheet_or_marked(self):
        chords = {chord for chord, _action in _rows()}
        missing = []
        for token, blob, marked in _install_shortcut_tokens(self._install()):
            if not _looks_like_binding(token, chords):
                continue
            if marked or _on_sheet(token, chords):
                continue
            missing.append((token, blob))
        assert missing == []

    def test_every_sheet_chord_is_in_the_install_shortcut_table(self):
        listed = set()
        for token, _blob, marked in _install_shortcut_tokens(self._install()):
            if marked:
                continue
            listed.add(_canon_chord(token))
        missing = [
            chord for chord, _action in _rows()
            if chord not in listed
        ]
        assert missing == []

    def test_file_table_uses_ctrl_throughout(self):
        """The macOS note says Ctrl is Command. The File table does not
        mix that with Cmd/Ctrl+."""
        install = self._install()
        start = install.find('### File')
        end = install.find('### Run')
        assert start != -1 and end > start
        block = install[start:end]
        assert 'Cmd/Ctrl+' not in block
        assert '`Ctrl+N`' in block
        assert '`Ctrl+O`' in block
        assert '`Ctrl+S`' in block
        assert '`Ctrl+Q`' in block

    def test_hold_m_install_row_states_the_focus_rule(self):
        from kenforma.ui.mate_chrome import FOCUS_HINT, SHEET_HOLD_ACTION

        install = self._install()
        assert SHEET_HOLD_ACTION in install
        assert FOCUS_HINT in SHEET_HOLD_ACTION
        assert 'has focus' in install[install.find('## Keyboard shortcuts'):]


def _registered_sequences(window):
    """QAction shortcuts a user can reach, plus QShortcut objects."""
    from PyQt6.QtGui import QShortcut

    seen_menus = set()
    seen_actions = set()
    sequences = []

    def walk(actions):
        for action in actions:
            if action.isSeparator():
                continue
            if id(action) not in seen_actions:
                seen_actions.add(id(action))
                for sequence in action.shortcuts():
                    if not sequence.isEmpty():
                        sequences.append(sequence)
            submenu = action.menu()
            if submenu is not None and id(submenu) not in seen_menus:
                seen_menus.add(id(submenu))
                walk(submenu.actions())

    walk(window.actions())
    bar = window.menuBar()
    if bar is not None:
        walk(bar.actions())
    toolbar = getattr(window, '_toolbar', None)
    if toolbar is not None:
        walk(toolbar.actions())

    seen_shortcuts = set()
    for shortcut in window.findChildren(QShortcut):
        if id(shortcut) in seen_shortcuts:
            continue
        seen_shortcuts.add(id(shortcut))
        sequence = shortcut.key()
        if not sequence.isEmpty():
            sequences.append(sequence)
    return sequences


def _chord_matches(chord: str, sequences) -> bool:
    from PyQt6.QtGui import QKeySequence

    wanted = QKeySequence(chord)
    if wanted.isEmpty():
        return False
    exact = QKeySequence.SequenceMatch.ExactMatch
    for sequence in sequences:
        if wanted.matches(sequence) == exact:
            return True
        if wanted.toString() and wanted.toString() == sequence.toString():
            return True
    return False


@pytest.mark.display
def test_every_listed_chord_is_a_registered_shortcut():
    """Offscreen window: each sheet chord is a real binding.

    QAction and QShortcut rows match a live sequence. Hold M and the
    numpad views are the viewport key filter. The ViewCube is the
    corner widget. Ctrl+1…9 appear once Open Recent has files.
    """
    from ._qt import require_editor_qt

    require_editor_qt(allow_module_level=False)

    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.mate_chrome import SHEET_HOLD
    from PyQt6.QtCore import Qt

    from kenforma.ui.primary_chrome import (
        CHORD_CONTEXT_MENU,
        CHORD_NUMPAD_VIEWS,
        CHORD_RECENT,
        CHORD_SKETCH_SNAP,
        CHORD_SKETCH_TOOLS,
        CHORD_VIEWCUBE,
    )
    from kenforma.ui.safe_camera import VIEWCUBE_V1
    from kenforma.ui.viewport_keys import SKETCH_TOOL_LETTERS, ViewportKeyFilter
    from ._ui_window import closing, without_gl

    app = QApplication.instance() or QApplication([])
    assert app is not None
    with without_gl():
        window = KenformaMainWindow()
    try:
        window._recent_files = lambda: [
            f'/tmp/kf-recent-{index}.kenforma' for index in range(9)]
        window._rebuild_recent_menu()
        sequences = _registered_sequences(window)
        registered = sorted({seq.toString() for seq in sequences})
        gestures = {
            SHEET_HOLD, CHORD_NUMPAD_VIEWS, CHORD_VIEWCUBE, CHORD_RECENT,
            CHORD_SKETCH_TOOLS, CHORD_CONTEXT_MENU,
        }
        missing = [
            chord for chord, _action in _rows()
            if chord not in gestures and not _chord_matches(chord, sequences)
        ]
        filt = getattr(window, '_viewport_key_filter', None)
        if not isinstance(filt, ViewportKeyFilter):
            missing.extend([SHEET_HOLD, CHORD_NUMPAD_VIEWS])
        else:
            if not callable(getattr(window, '_hold_mate_mode', None)):
                missing.append(SHEET_HOLD)
            if not callable(getattr(window, '_snap_numpad_view', None)):
                missing.append(CHORD_NUMPAD_VIEWS)
        cube = getattr(getattr(window, '_viewport', None), '_viewcube', None)
        if not VIEWCUBE_V1 or cube is None:
            missing.append(CHORD_VIEWCUBE)
        if not all(
            _chord_matches(f'Ctrl+{index}', sequences) for index in range(1, 10)
        ):
            missing.append(CHORD_RECENT)
        if (
            SKETCH_TOOL_LETTERS.get(int(Qt.Key.Key_D)) != 'dimension'
            or not callable(getattr(window, '_start_smart_dimension', None))
        ):
            missing.append(CHORD_SKETCH_TOOLS)
        if not callable(getattr(window, '_toggle_sketch_snap', None)):
            missing.append(CHORD_SKETCH_SNAP)
        if not callable(getattr(
                window, '_open_viewport_menu_from_keyboard', None)):
            missing.append(CHORD_CONTEXT_MENU)
        assert missing == [], (
            f'sheet chords with no registered binding: {missing}; '
            f'registered: {registered}'
        )
    finally:
        closing(window)
