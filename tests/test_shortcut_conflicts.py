"""
tests/test_shortcut_conflicts.py
===============================
Live shortcut uniqueness, and the sheet rows that name those bindings.

Two different commands on one chord in one focus context is a failure.
Qt then fires neither, or the editor's ShortcutOverride swallows the
window chord. The same command on two chords is allowed: Ctrl+Y and
Ctrl+Shift+Z are both redo. ``F`` and ``Home`` are context branches,
in that order.

The editor half reads ``standardCommands()`` on the window's editor
and checks both ``key()`` and ``alternateKey()``. It does not copy
the audit table.

Qt6 required, so this carries the ``display`` marker.
"""

from __future__ import annotations

from collections import defaultdict

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QEvent, QKeyCombination, Qt        # noqa: E402
from PyQt6.QtGui import (                                   # noqa: E402
    QKeyEvent, QKeySequence, QShortcut,
)
from PyQt6.QtTest import QTest                              # noqa: E402
from PyQt6.QtWidgets import (                               # noqa: E402
    QAbstractItemView, QApplication,
)

from kenforma.ui.mainwindow import KenformaMainWindow       # noqa: E402
from kenforma.ui.mate_chrome import SHEET_HOLD              # noqa: E402
from kenforma.ui.primary_chrome import (                    # noqa: E402
    CHORD_CONTEXT_MENU, CHORD_HOME, CHORD_NUMPAD_VIEWS, CHORD_PMI,
    CHORD_RECENT, CHORD_REDO, CHORD_REDO_ALT, CHORD_VIEWCUBE,
)
from kenforma.ui.safe_camera import VIEWCUBE_V1             # noqa: E402
from kenforma.ui.shortcut_registry import (                 # noqa: E402
    CONTEXT_BRANCHES, HOME_SHEET_ACTION, REDO_CHORDS,
    RESERVED_SUPPRESS_CHORD, SKETCH_LETTER_COMMANDS,
    SKETCH_ROW_ACTION, SKETCH_ROW_CHORD, sheet_rows,
)
from kenforma.ui.shortcut_sheet import SHORTCUT_SHEET_HTML  # noqa: E402
from kenforma.ui.viewport_keys import (                     # noqa: E402
    NUMPAD_VIEWS, ViewportKeyFilter, is_context_menu_key, is_plain_m,
    numpad_view_name,
)
from ._ui_window import closing, focus_for_keys, without_gl  # noqa: E402

pytestmark = pytest.mark.display

_GESTURES = frozenset({
    SHEET_HOLD, CHORD_NUMPAD_VIEWS, CHORD_VIEWCUBE, CHORD_RECENT,
    CHORD_CONTEXT_MENU,
})
_WINDOW_CONTEXTS = frozenset({
    Qt.ShortcutContext.WindowShortcut,
    Qt.ShortcutContext.ApplicationShortcut,
})


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    """A main window with no 3D viewport, same as the shortcut suite."""
    with without_gl():
        built = KenformaMainWindow()
    yield built
    focus = QApplication.focusWidget() or built
    for key in (
        Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt,
    ):
        QTest.keyRelease(focus, key)
    QApplication.processEvents()
    closing(built, destroy=True)


def _reachable_actions(window):
    """Actions a user can reach. Not ``findChildren(QAction)``.

    That lookup is the sip crash in ``docs/flake-register.md``. The
    walk matches ``tests/test_ui_shortcuts.py``.
    """
    seen_menus = set()
    seen_actions = set()
    found = []

    def walk(actions):
        for action in actions:
            if action.isSeparator():
                continue
            if id(action) not in seen_actions:
                seen_actions.add(id(action))
                found.append(action)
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
    return found


def _canon(text: str) -> str:
    text = (text or '').strip()
    if not text or text in _GESTURES or '…' in text:
        return text
    rendered = QKeySequence(text).toString()
    return rendered or text


def _action_family(window, action) -> str:
    if action is getattr(window, '_undo_key_action', None):
        return 'undo'
    if action is getattr(window, '_redo_key_action', None):
        return 'redo'
    text = action.text().replace('&', '').strip().casefold()
    if text == 'undo':
        return 'undo'
    if text == 'redo':
        return 'redo'
    return f'action:{id(action)}'


def _editor_family(description: str) -> str:
    low = description.casefold()
    if low.startswith('undo'):
        return 'undo'
    if low.startswith('redo'):
        return 'redo'
    return f'editor:{low}'


def _shortcut_family(window, shortcut) -> str:
    if shortcut is getattr(window, '_fit_shortcut', None):
        return 'fit'
    if shortcut is getattr(window, '_home_shortcut', None):
        return 'home'
    if shortcut is getattr(window, '_palette_s_shortcut', None):
        return 'palette-s'
    if shortcut is getattr(window, '_insert_face_shortcut', None):
        return 'insert-face'
    return f'shortcut:{id(shortcut)}'


def _editor_chords(editor):
    """``(chord, family)`` from the live command set, key and alternate."""
    found = []
    for command in editor.standardCommands().commands():
        description = str(command.description())
        family = _editor_family(description)
        for key in (command.key(), command.alternateKey()):
            if not key:
                continue
            text = QKeySequence(key).toString()
            if text:
                found.append((text, family))
    return found


def _window_chords(window):
    found = []
    for action in _reachable_actions(window):
        if action.shortcutContext() not in _WINDOW_CONTEXTS:
            continue
        family = _action_family(window, action)
        for sequence in action.shortcuts():
            text = sequence.toString()
            if text:
                found.append((_canon(text), family))
    return found


def _viewport_shortcuts(window):
    found = []
    seen = set()
    viewport = window._viewport
    named = (
        window._palette_s_shortcut,
        window._home_shortcut,
        window._fit_shortcut,
        window._insert_face_shortcut,
    )
    for shortcut in (*named, *window.findChildren(QShortcut)):
        if shortcut is None or id(shortcut) in seen:
            continue
        seen.add(id(shortcut))
        if shortcut not in named and shortcut.parent() is not viewport:
            continue
        text = shortcut.key().toString()
        if text:
            found.append((shortcut, _canon(text)))
    return found


def _dock_chords(window):
    """Chords that exist only while that dock has the key.

    Each entry is ``(context, chord, family)``.
    """
    rows = []
    panel = getattr(window, '_named_face_panel', None)
    tree = getattr(panel, '_tree', None) if panel is not None else None
    if tree is not None:
        edit = QAbstractItemView.EditTrigger.EditKeyPressed
        if tree.editTriggers() & edit:
            rows.append(('named-faces', 'F2', 'edit-alias'))

    palette = getattr(window, '_command_palette', None)
    if palette is not None:
        for key, chord, family in (
            (Qt.Key.Key_Escape, 'Esc', 'palette-close'),
            (Qt.Key.Key_Up, 'Up', 'palette-up'),
            (Qt.Key.Key_Down, 'Down', 'palette-down'),
        ):
            event = QKeyEvent(
                QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier,
            )
            palette.keyPressEvent(event)
            if event.isAccepted():
                rows.append(('palette', chord, family))

    feature_tree = getattr(window._viewport, '_feature_tree_widget', None)
    if feature_tree is not None:
        rows.append(('feature-tree', 'F2', 'rename-feature'))

    view = window._assembly_view()
    asm = getattr(view, '_tree', None) if view is not None else None
    if view is not None and asm is not None:
        for key, chord, family in (
            (Qt.Key.Key_Asterisk, '*', 'assembly-expand'),
            (Qt.Key.Key_Minus, '-', 'assembly-collapse'),
        ):
            event = QKeyEvent(
                QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier,
            )
            if view.eventFilter(asm, event):
                rows.append(('assembly', chord, family))
    return rows


def _contexts(window):
    """Focus context → list of ``(chord, family)``."""
    window_chords = _window_chords(window)
    editor = _editor_chords(window._editor)
    viewport = [
        (text, _shortcut_family(window, shortcut))
        for shortcut, text in _viewport_shortcuts(window)
    ]
    hold = ('M', 'hold-mate')
    numpad = []
    for key, name in NUMPAD_VIEWS.items():
        text = QKeySequence(QKeyCombination(
            Qt.KeyboardModifier.KeypadModifier, Qt.Key(int(key)),
        )).toString()
        numpad.append((text or f'Num+{name}', f'numpad-{name}'))

    contexts = {
        'window': list(window_chords),
        'editor': list(editor),
        'viewport': list(viewport) + [hold, *numpad],
        'editor-focus': list(window_chords) + list(editor),
        'viewport-focus': list(window_chords) + list(viewport) + [hold, *numpad],
    }
    for context, chord, family in _dock_chords(window):
        contexts[context] = list(window_chords) + [(chord, family)]
    return contexts


def _conflicts(bindings):
    groups = defaultdict(set)
    for chord, family in bindings:
        if chord:
            groups[chord].add(family)
    return sorted(
        (chord, tuple(sorted(families)))
        for chord, families in groups.items()
        if len(families) > 1
    )


def _arm_recent(window):
    window._recent_files = lambda: [
        f'/tmp/kf-u9-recent-{index}.kenforma' for index in range(9)
    ]
    window._rebuild_recent_menu()


def _live_sequences(window):
    sequences = []
    for action in _reachable_actions(window):
        sequences.extend(action.shortcuts())
    for shortcut, _text in _viewport_shortcuts(window):
        sequences.append(shortcut.key())
    return sequences


def _chord_matches(chord: str, sequences) -> bool:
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


def _sheet_actions_by_chord():
    grouped = defaultdict(list)
    for row in sheet_rows():
        grouped[row.chord].append(row.action)
    return grouped


def test_context_branches_are_f_then_home_then_s():
    assert CONTEXT_BRANCHES == ('F', 'Home', 'S')


def test_no_duplicate_inside_one_context(window):
    """One chord, two commands, one focus context."""
    bad = []
    for name, bindings in _contexts(window).items():
        for chord, families in _conflicts(bindings):
            bad.append(f'{name}: {chord} -> {families}')
    assert bad == []


def _assert_sheet_rows_match(window):
    """A painted chord resolves on the window, not by reading source."""
    _arm_recent(window)
    sequences = _live_sequences(window)
    grouped = _sheet_actions_by_chord()
    missing = []
    for chord, actions in grouped.items():
        distinct = set(actions)
        if len(distinct) > 1 and chord not in CONTEXT_BRANCHES:
            missing.append(f'{chord} lists {sorted(distinct)}')
            continue
        if chord in _GESTURES or chord == SKETCH_ROW_CHORD:
            continue
        if not _chord_matches(chord, sequences):
            missing.append(chord)
    filt = window._viewport_key_filter
    if not isinstance(filt, ViewportKeyFilter):
        missing.append(SHEET_HOLD)
    else:
        plain = QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_M,
            Qt.KeyboardModifier.NoModifier,
        )
        chorded = QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_M,
            Qt.KeyboardModifier.ControlModifier,
        )
        if not is_plain_m(plain) or is_plain_m(chorded):
            missing.append(SHEET_HOLD)
        if not callable(getattr(window, '_hold_mate_mode', None)):
            missing.append(SHEET_HOLD)
        numpad = QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_1,
            Qt.KeyboardModifier.KeypadModifier,
        )
        if numpad_view_name(numpad) != 'front':
            missing.append(CHORD_NUMPAD_VIEWS)
        if not callable(getattr(window, '_snap_numpad_view', None)):
            missing.append(CHORD_NUMPAD_VIEWS)
        menu = QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Menu,
            Qt.KeyboardModifier.NoModifier,
        )
        shift_f10 = QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_F10,
            Qt.KeyboardModifier.ShiftModifier,
        )
        if (
            not is_context_menu_key(menu)
            or not is_context_menu_key(shift_f10)
            or not callable(getattr(
                window, '_open_viewport_menu_from_keyboard', None))
        ):
            missing.append(CHORD_CONTEXT_MENU)
    cube = getattr(window._viewport, '_viewcube', None)
    if not VIEWCUBE_V1 or cube is None:
        missing.append(CHORD_VIEWCUBE)
    if not all(
        _chord_matches(f'Ctrl+{index}', sequences) for index in range(1, 10)
    ):
        missing.append(CHORD_RECENT)
    assert missing == []


def test_every_sheet_row_matches_a_live_binding(window):
    _assert_sheet_rows_match(window)


def _stub_x11_redo(monkeypatch):
    """GNOME/X11: Redo's platform binding is only Ctrl+Shift+Z.

    ``QKeySequence(StandardKey.Redo)`` is patched too. The offscreen
    platform still builds that constructor as Ctrl+Y, which is why the
    box run stayed green on dca409cf. The laptop constructor follows
    ``keyBindings`` and is only Ctrl+Shift+Z.
    """
    import kenforma.ui.mainwindow as mainwindow
    from PyQt6.QtGui import QKeySequence

    original = QKeySequence.keyBindings

    def fake(standard):
        if standard == QKeySequence.StandardKey.Redo:
            return [QKeySequence('Ctrl+Shift+Z')]
        return original(standard)

    monkeypatch.setattr(QKeySequence, 'keyBindings', fake)
    real = mainwindow.QKeySequence

    def fake_sequence(*args, **kwargs):
        if len(args) == 1 and args[0] == real.StandardKey.Redo:
            return real('Ctrl+Shift+Z')
        return real(*args, **kwargs)

    fake_sequence.StandardKey = real.StandardKey
    fake_sequence.keyBindings = fake
    monkeypatch.setattr(mainwindow, 'QKeySequence', fake_sequence)


def test_redo_keeps_ctrl_y_when_platform_redo_is_ctrl_shift_z(qapp, monkeypatch):
    """The list the redo action consumes, not the platform keymap.

    On dca409cf the action was StandardKey.Redo plus Ctrl+Shift+Z. When
    that standard key's only binding is Ctrl+Shift+Z, Ctrl+Y is absent.
    """
    from PyQt6.QtGui import QKeySequence

    from kenforma.ui.shortcut_registry import (
        explicit_standard_chords, shortcut_sequences,
    )

    _stub_x11_redo(monkeypatch)
    platform = [
        seq.toString()
        for seq in QKeySequence.keyBindings(QKeySequence.StandardKey.Redo)
    ]
    assert platform == ['Ctrl+Shift+Z']
    promised = explicit_standard_chords()
    assert promised['Redo'] == ('Ctrl+Y', 'Ctrl+Shift+Z')
    assert promised['New'] == ('Ctrl+N',)
    assert promised['Open'] == ('Ctrl+O',)
    assert promised['Save'] == ('Ctrl+S',)
    assert promised['Undo'] == ('Ctrl+Z',)
    texts = [
        seq.toString()
        for seq in shortcut_sequences(
            promised['Redo'], QKeySequence.StandardKey.Redo,
        )
    ]
    assert texts[:2] == ['Ctrl+Y', 'Ctrl+Shift+Z']
    assert texts.count('Ctrl+Y') == 1
    assert texts.count('Ctrl+Shift+Z') == 1
    assert len(texts) == len(set(texts))


def test_sheet_rows_match_when_platform_redo_is_ctrl_shift_z(qapp, monkeypatch):
    """Same sheet check with the X11 redo keymap installed first."""
    _stub_x11_redo(monkeypatch)
    with without_gl():
        built = KenformaMainWindow()
    try:
        _assert_sheet_rows_match(built)
        texts = [
            seq.toString() for seq in built._redo_key_action.shortcuts()
        ]
        assert 'Ctrl+Y' in texts
        assert 'Ctrl+Shift+Z' in texts
        assert texts.count('Ctrl+Y') == 1
        assert texts.count('Ctrl+Shift+Z') == 1
        assert len({seq.toString() for seq in built._redo_key_action.shortcuts()}) == len(texts)
    finally:
        closing(built, destroy=True)


def test_home_sheet_row_names_both_branches(window):
    home = [row for row in sheet_rows() if row.chord == CHORD_HOME]
    assert [row.action for row in home] == [HOME_SHEET_ACTION]
    assert HOME_SHEET_ACTION in SHORTCUT_SHEET_HTML
    texts = [
        text for shortcut, text in _viewport_shortcuts(window)
        if shortcut is window._home_shortcut
    ]
    assert texts == ['Home']
    fit = [row.action for row in sheet_rows() if row.chord == 'F']
    assert len(fit) == 2
    assert len(set(fit)) == 2


def test_ctrl_shift_b_is_the_suppress_action(window):
    """U5 bound the reserved chord. The sheet pin walks the window action."""
    families = set()
    for bindings in _contexts(window).values():
        for chord, family in bindings:
            if chord == _canon(RESERVED_SUPPRESS_CHORD):
                families.add(family)
    assert families == {f'action:{id(window._suppress_action)}'}
    assert RESERVED_SUPPRESS_CHORD == 'Ctrl+Shift+B'
    assert window._suppress_action.shortcut().toString() == 'Ctrl+Shift+B'


def test_ctrl_shift_t_is_the_pmi_action_not_line_copy(window):
    families = set()
    for bindings in _contexts(window).values():
        for chord, family in bindings:
            if chord == _canon(CHORD_PMI):
                families.add(family)
    assert families == {f'action:{id(window._pmi_action)}'}
    for command in window._editor.standardCommands().commands():
        texts = [
            QKeySequence(key).toString()
            for key in (command.key(), command.alternateKey())
            if key
        ]
        assert _canon(CHORD_PMI) not in texts


def test_hole_and_jarvis_are_the_live_actions(window):
    grouped = _sheet_actions_by_chord()
    hole = window._hole_action.shortcut().toString()
    jarvis = window._jarvis_action.shortcut().toString()
    assert hole == 'Ctrl+Shift+H'
    assert jarvis == 'Ctrl+Shift+J'
    assert hole in grouped
    assert jarvis in grouped
    assert hole != RESERVED_SUPPRESS_CHORD
    assert jarvis != RESERVED_SUPPRESS_CHORD


def test_both_redo_chords_are_one_command(window):
    texts = [
        sequence.toString()
        for sequence in window._redo_key_action.shortcuts()
    ]
    assert CHORD_REDO in texts
    assert CHORD_REDO_ALT in texts
    assert set(REDO_CHORDS) <= set(texts)
    grouped = _sheet_actions_by_chord()
    assert grouped[CHORD_REDO] == grouped[CHORD_REDO_ALT]
    editor = [
        family for chord, family in _editor_chords(window._editor)
        if chord == CHORD_REDO
    ]
    assert editor == ['redo']


def test_sketch_letters_are_each_checked(window):
    """Unbound is fine. A bound letter has to be that sketch tool."""
    import kenforma.ui.viewport_keys as keys

    planned = dict(SKETCH_LETTER_COMMANDS)
    table = getattr(keys, 'SKETCH_TOOL_LETTERS', None) or {}
    bound = {}
    for key, command in dict(table).items():
        letter = _sketch_letter(key)
        assert letter in planned, letter
        assert planned[letter] in str(command).casefold()
        bound[letter] = str(command).casefold()
    for shortcut, text in _viewport_shortcuts(window):
        if text not in planned:
            continue
        assert text in bound, text
        assert planned[text] in bound[text]
    painted = [row.chord for row in sheet_rows()]
    if bound:
        rows = [row for row in sheet_rows() if row.chord == SKETCH_ROW_CHORD]
        assert [row.action for row in rows] == [SKETCH_ROW_ACTION]
        for letter in planned:
            assert letter not in painted
    else:
        assert SKETCH_ROW_CHORD not in painted
        assert 'do not have their own keyboard shortcut' in SHORTCUT_SHEET_HTML


def _sketch_letter(key) -> str | None:
    if isinstance(key, str) and len(key) == 1:
        return key.upper()
    mapping = {
        int(Qt.Key.Key_L): 'L',
        int(Qt.Key.Key_R): 'R',
        int(Qt.Key.Key_C): 'C',
        int(Qt.Key.Key_A): 'A',
        int(Qt.Key.Key_D): 'D',
        int(Qt.Key.Key_T): 'T',
        int(Qt.Key.Key_E): 'E',
    }
    try:
        return mapping.get(int(key))
    except (TypeError, ValueError):
        return None


@pytest.mark.xdist_group('real_display_focus')
def test_ctrl_shift_t_toggles_pmi_with_the_editor_focused(window):
    """Editor focused: PMI toggles, and the line is not copied."""
    editor = window._editor
    editor.setText('alpha\nbeta')
    editor.setCursorPosition(0, 0)
    before = editor.text()
    dock = window._pmi_dock
    dock.setVisible(False)
    clip = QApplication.clipboard()
    clip.clear()
    focus_for_keys(window, editor)
    QApplication.processEvents()
    assert not dock.isVisible()
    QTest.keyClick(
        editor, Qt.Key.Key_T,
        Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
    )
    QApplication.processEvents()
    assert dock.isVisible()
    assert editor.text() == before
    assert clip.text() == ''
    QTest.keyClick(
        editor, Qt.Key.Key_T,
        Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
    )
    QApplication.processEvents()
    assert not dock.isVisible()
    assert editor.text() == before
    assert clip.text() == ''


@pytest.mark.xdist_group('real_display_focus')
def test_ctrl_backslash_toggles_the_view_with_the_editor_focused(window):
    """Ctrl+\\ flips the 3D view. The editor keeps its cursor and text."""
    editor = window._editor
    editor.setText('alpha beta')
    editor.setCursorPosition(0, 4)
    before_text = editor.text()
    before_cursor = editor.getCursorPosition()
    focus_for_keys(window, editor)
    QApplication.processEvents()
    hidden = window._viewport.isHidden()
    QTest.keyClick(
        editor, Qt.Key.Key_Backslash, Qt.KeyboardModifier.ControlModifier,
    )
    QApplication.processEvents()
    assert window._viewport.isHidden() is not hidden
    assert editor.text() == before_text
    assert editor.getCursorPosition() == before_cursor


@pytest.mark.xdist_group('real_display_focus')
def test_ctrl_question_opens_the_sheet_with_the_editor_focused(
    window, monkeypatch,
):
    """Ctrl+? opens the keyboard sheet. The editor buffer stays put.

    The event is Key_Question with Control, which is the sequence the
    window binds. A string compare against the editor's Ctrl+Shift+/
    word-part chord does not see this key.
    """
    from PyQt6.QtWidgets import QDialog, QTextEdit

    opened = []

    def fake_exec(self):
        opened.append(self)
        return 0

    monkeypatch.setattr(QDialog, 'exec', fake_exec)
    editor = window._editor
    editor.setText('alpha beta')
    editor.setCursorPosition(0, 4)
    before_text = editor.text()
    before_cursor = editor.getCursorPosition()
    focus_for_keys(window, editor)
    QTest.keyClick(
        editor, Qt.Key.Key_Question, Qt.KeyboardModifier.ControlModifier,
    )
    QApplication.processEvents()
    assert editor.text() == before_text
    assert editor.getCursorPosition() == before_cursor
    assert len(opened) == 1
    dialog = opened[0]
    assert dialog.windowTitle() == 'Keyboard Shortcuts — Kenforma'
    sheet = dialog.findChildren(QTextEdit)
    assert sheet
    assert 'Show this shortcut list' in sheet[0].toPlainText()


@pytest.mark.xdist_group('real_display_focus')
def test_ctrl_c_still_copies_a_selection(window):
    editor = window._editor
    editor.setText('alpha\nbeta')
    editor.setSelection(0, 0, 0, 5)
    focus_for_keys(window, editor)
    clip = QApplication.clipboard()
    clip.clear()
    QTest.keyClick(
        editor, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier,
    )
    QApplication.processEvents()
    assert clip.text() == 'alpha'
