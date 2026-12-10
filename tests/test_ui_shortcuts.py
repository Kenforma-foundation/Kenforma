"""
tests/test_ui_shortcuts.py
==========================
Every keyboard shortcut in the main window, and the sequence Andrew
actually types.

Why this file exists
--------------------
Two QActions carrying the same key sequence are ambiguous to Qt, and
Qt's answer to an ambiguous shortcut is to fire **neither**: it prints
``QAction::event: Ambiguous shortcut overload: F5`` to stderr and does
nothing. Six commands were bound twice — once on the toolbar, once in a
menu — so Ctrl+N, Ctrl+O, Ctrl+S, Ctrl+W, Ctrl+Shift+G and F5 were all
dead from the keyboard while the toolbar button and the menu entry both
still worked. That is why it survived: every test and every click-based
check exercised a path that was fine.

F5 was the expensive one. The mate gesture starts with a run, so
point-and-click mating could not be reached at all.

So the guard here is a property of the whole window rather than a check
on the six: walk every ``QAction`` the window owns and assert no key
sequence appears twice. A seventh command added to both places fails
this immediately.

The second half types Andrew's acceptance sequence — open, F5, Ctrl+M,
pick, pick, Coincident — through ``QTest`` key events rather than by
calling the slots, because calling the slot is exactly what passed
while the keyboard was broken.

Qt6 required, so this carries the ``display`` marker. No OpenCASCADE:
``bolt_stack`` is a pure feature-tree assembly and the mate preview
solves it in Python.
"""

from __future__ import annotations

import shutil
from collections import defaultdict
from pathlib import Path

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import Qt                                  # noqa: E402
from PyQt6.QtGui import QAction, QKeySequence                # noqa: E402
from PyQt6.QtTest import QTest                               # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.ui.mate_controller import KIND_COINCIDENT      # noqa: E402
from kenforma.ui.picking import FacePick                     # noqa: E402
from ._ui_window import (
    assert_active_for_keys, closing, present_active, without_gl,
)

pytestmark = pytest.mark.display

EXAMPLES = Path(__file__).parent.parent / 'examples'

#: The parts bolt_stack inserts, relatively, so a copy of it runs.
BOLT_STACK_FILES = ('bolt_stack.kenforma', 'mount_plate.kenforma',
                    'bolt.kenforma')

#: Named faces mount_plate really has. Written out rather than looked up
#: because a mate to a face the part does not have is refused, and a
#: fixture that quietly stopped naming real faces would make the
#: acceptance test below pass by refusing everything.
PLATE_TOP_FACE = 'PlateBody.top'
PLATE_BOTTOM_FACE = 'PlateBody.bottom'


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    """A main window with **no 3D viewport in it**.

    This file is about ``QAction`` objects and about which keys reach
    which slot; the 3D view is not part of either. It is left out
    because a ``QOpenGLWidget`` is the one child whose lifetime is not
    Python's — it owns a native surface that closing the window does not
    free — and because leaving it out is what stopped this file killing
    xdist workers. See ``tests/_ui_window.without_gl`` and the note at
    the top of this file.
    """
    with without_gl():
        w = KenformaMainWindow()
    yield w
    closing(w, destroy=True)


def reachable_actions(window) -> list:
    """Every action a user can reach, from the window's own handles.

    Deliberately **not** ``findChildren(QAction)``, which is the call
    ``docs/flake-register.md`` §1 finding 10 is about: PyQt converts
    each child with sip, sip returns an already registered wrapper if
    one exists for that address, and the type check happens on the
    Python side afterwards. A dead window's action wrapper, at an
    address this window has reused for something else, therefore comes
    back from that call wearing a ``QAction`` — and asking it anything
    reads another object's memory. It is how this file became the
    suite's crash detector, and it once made a shortcut that exists
    read as missing (finding 10's "wrong answer" paragraph).

    Every address this walk reaches is a live action of *this* window,
    so its wrapper is this window's too and cannot be a leftover:

    * ``window.actions()`` — what the window itself holds;
    * ``window.menuBar().actions()``, recursing through ``menu()`` into
      every submenu;
    * ``window._toolbar.actions()`` — the one toolbar it builds.

    Each is a call on an object the live window hands over, not a
    lookup by type in a tree that may contain stale pointers. It is
    also closer to the question the tests ask: these are the actions a
    user can reach, which is what a shortcut sheet is about.

    Separators are skipped; a menu is visited once, so a shared submenu
    cannot loop; and each action appears once however many places it is
    reachable from. That last part matters — the shared objects this
    file is about are deliberately on *both* the toolbar and a menu,
    which is the property
    ``test_the_toolbar_holds_the_shared_objects_rather_than_copies``
    asserts, so a walk that reported them twice would break the
    identity tests it exists to serve.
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


def shortcut_map(window) -> dict:
    """Every key sequence in the window, to the actions carrying it."""
    found = defaultdict(list)
    for action in reachable_actions(window):
        for sequence in action.shortcuts():
            text = sequence.toString()
            if text:
                found[text].append(action.text())
    return dict(found)


# ── The window this file builds ───────────────────────────────────────────────

def test_the_window_has_no_3d_viewport_in_it(window):
    """The fixture's intent, asserted so it cannot rot quietly.

    ``without_gl`` flips the flag ``KenformaViewport`` already reads to
    decide whether it can build a GL widget, so this is the app's own
    sketch-only path. If a later change stops honouring the flag, the
    fixture would go on looking right and stop doing anything.
    """
    assert getattr(window._viewport, '_gl_widget', None) is None


def test_the_flag_is_put_back_afterwards():
    """A leaked False would give every *later* file a viewport-less
    window, and the tests that are *about* the viewport would then pass
    by testing nothing — the worst way for this helper to fail."""
    from kenforma.ui import gl_viewport

    before = gl_viewport._GL_AVAILABLE
    with without_gl():
        assert gl_viewport._GL_AVAILABLE is False
    assert gl_viewport._GL_AVAILABLE is before


def test_it_is_put_back_even_when_the_block_raises():
    from kenforma.ui import gl_viewport

    before = gl_viewport._GL_AVAILABLE
    with pytest.raises(RuntimeError):
        with without_gl():
            raise RuntimeError('a window that would not build')
    assert gl_viewport._GL_AVAILABLE is before


# ── The invariant ─────────────────────────────────────────────────────────────

def every_bound_sequence(window) -> list:
    """QAction chords plus the viewport QShortcuts.

    ``shortcut_map`` walks actions only. Home, Fit, Insert and the
    viewport ``S`` palette are QShortcuts, and a new chord has to miss
    those too.
    """
    found = []
    for action in reachable_actions(window):
        for sequence in action.shortcuts():
            text = sequence.toString()
            if text:
                found.append(text)
    for attr in ('_palette_s_shortcut', '_home_shortcut', '_fit_shortcut',
                 '_insert_face_shortcut'):
        shortcut = getattr(window, attr, None)
        if shortcut is None:
            continue
        text = shortcut.key().toString()
        if text:
            found.append(text)
    return found


def test_no_key_sequence_is_bound_to_two_actions(window):
    """One QAction per command. Qt fires neither of an ambiguous pair."""
    duplicates = {seq: names
                  for seq, names in shortcut_map(window).items()
                  if len(names) > 1}
    assert duplicates == {}, (
        'these key sequences are bound more than once, so Qt will fire '
        f'none of them: {duplicates}')


def test_commit_and_push_has_no_default_binding(window):
    """Ctrl+Shift+P is VS Code's command palette. Commit & Push stays
    on the Git menu and must not take that chord, or any other one.
    """
    from kenforma.ui.primary_chrome import command_by_key

    found = [a for a in reachable_actions(window)
             if 'Commit' in a.text() and 'Push' in a.text()]
    assert len(found) == 1
    assert found[0].shortcut().toString() == ''
    sequences = every_bound_sequence(window)
    assert 'Ctrl+Shift+P' not in sequences
    assert 'Ctrl+Shift+U' not in sequences
    assert command_by_key('commit_push').shortcut == ''


@pytest.mark.parametrize('sequence', [
    'F5',                                    # Run — the one that bit
    'F6',                                    # Run with Solve
    'Ctrl+W',                                # Close
    'Ctrl+M',                                # Mate mode
    'Ctrl+Shift+G',                          # Commit
    'Ctrl+Shift+F',                          # Named faces
    'Ctrl+Shift+E',                          # Feature DAG
    'Ctrl+Shift+J',                          # JARVIS
    'Ctrl+Shift+H',                          # Place hole
    'Ctrl+Shift+I',                          # Interference
    'Ctrl+Shift+T',                          # PMI
    'Ctrl+Shift+3',                          # Presentation PMI
    'Ctrl+Shift+4',                          # Mate-distance overlay
    'Ctrl+Shift+D',                          # Suggest dimensions
    'Ctrl+K',                                # Command palette
])
def test_the_shortcut_still_exists(window, sequence):
    """The other way to make an ambiguous pair unambiguous is to drop a
    shortcut, which fixes the warning by removing the feature. These
    say the keys are still there."""
    assert sequence in shortcut_map(window)


@pytest.mark.parametrize('standard', [
    QKeySequence.StandardKey.New,
    QKeySequence.StandardKey.Open,
    QKeySequence.StandardKey.Save,
    QKeySequence.StandardKey.Undo,
    QKeySequence.StandardKey.Redo,
])
def test_the_platform_standard_shortcuts_still_exist(window, standard):
    assert QKeySequence(standard).toString() in shortcut_map(window)


def test_undo_and_redo_are_carried_by_the_keyboard_actions(window):
    """Menu Undo has no key sequence: disabling it (empty Part stack)
    must not take Ctrl+Z away from the editor. The keyboard actions
    are the one carrier each of Undo / Redo."""
    undo = QKeySequence(QKeySequence.StandardKey.Undo).toString()
    redo = QKeySequence(QKeySequence.StandardKey.Redo).toString()
    assert shortcut_map(window)[undo] == [window._undo_key_action.text()]
    assert window._undo_action.shortcut().toString() == ''
    assert window._redo_action.shortcut().toString() == ''
    carriers = [a for a in reachable_actions(window)
                if undo in {s.toString() for s in a.shortcuts()}]
    assert carriers == [window._undo_key_action]
    redo_carriers = [a for a in reachable_actions(window)
                     if redo in {s.toString() for s in a.shortcuts()}]
    assert redo_carriers == [window._redo_key_action]


#: The six that were bound twice, and what each is bound to. The
#: standard keys are resolved inside the test rather than here: a
#: QKeySequence built at import time is built before any QApplication
#: exists, and PyQt6 aborts the interpreter for it during collection.
SHARED_ACTIONS = [
    ('_new_action',    QKeySequence.StandardKey.New),
    ('_open_action',   QKeySequence.StandardKey.Open),
    ('_save_action',   QKeySequence.StandardKey.Save),
    ('_close_action',  'Ctrl+W'),
    ('_run_action',    'F5'),
    ('_commit_action', 'Ctrl+Shift+G'),
]


@pytest.mark.parametrize('attr,binding', SHARED_ACTIONS,
                         ids=[a for a, _ in SHARED_ACTIONS])
def test_one_action_object_carries_each_shared_shortcut(window, attr,
                                                        binding):
    """Identity, not equality: two QActions that merely look alike are
    exactly the bug, and they compare unequal to nothing."""
    sequence = QKeySequence(binding).toString()
    shared = getattr(window, attr)
    assert shared.shortcut().toString() == sequence
    carriers = [a for a in reachable_actions(window)
                if a.shortcut().toString() == sequence]
    assert carriers == [shared]


#: File / run verbs that stay on the icon+stem primary toolbar.
#: Close and Commit moved to the Ctrl+K long tail (bet #3); they are
#: still one QAction each (see SHARED_ACTIONS) so the keyboard works.
TOOLBAR_SHARED_ACTIONS = [
    ('_new_action',    QKeySequence.StandardKey.New),
    ('_open_action',   QKeySequence.StandardKey.Open),
    ('_save_action',   QKeySequence.StandardKey.Save),
    ('_run_action',    'F5'),
]


def test_the_toolbar_holds_the_shared_objects_rather_than_copies(window):
    toolbar = list(window._toolbar.actions())
    for attr, _ in TOOLBAR_SHARED_ACTIONS:
        assert getattr(window, attr) in toolbar
    assert window._close_action not in toolbar
    assert window._commit_action not in toolbar
    assert window._search_action in toolbar


def test_run_has_no_alt_r_mnemonic(window):
    """#2993 item 4. Alt+R is Smart Dimension reference, not a Run mnemonic.

    F5 stays the Run chord. The toolbar and menu still share one action.
    """
    from kenforma.ui.menu_walk import strip_mnemonics
    from kenforma.ui.primary_chrome import CHORD_RUN

    assert window._run_action.text() == 'Run'
    assert '&' not in window._run_action.text()
    assert window._run_action.shortcut().toString() == CHORD_RUN
    titles = []
    for action in window.menuBar().actions():
        menu = action.menu()
        if menu is None:
            continue
        if (
            strip_mnemonics(action.text()) == 'Run'
            or strip_mnemonics(menu.title()) == 'Run'
        ):
            titles.append((action.text(), menu.title()))
    assert titles == [('Run', 'Run')]
    assert window._run_action in window._toolbar.actions()


# ── Andrew's acceptance sequence, typed ───────────────────────────────────────

@pytest.fixture
def bolt_stack(window, tmp_path):
    """bolt_stack copied beside the parts it inserts, and opened.

    A copy rather than the repo's own file: the mate preview writes a
    sibling ``.bolt_stack.preview.<pid>.kenforma`` next to whatever it
    runs, and a test has no business dropping one in ``examples/``.
    """
    for name in BOLT_STACK_FILES:
        shutil.copy(EXAMPLES / name, tmp_path / name)
    path = tmp_path / 'bolt_stack.kenforma'
    window._file_path = path
    window._editor.setText(path.read_text(encoding='utf-8'))
    window.show()
    QTest.qWait(100)          # let the window be exposed before keys arrive
    present_active(window)
    assert_active_for_keys(window)
    return window


def _press(widget, key, modifier=Qt.KeyboardModifier.NoModifier):
    """Send one key, and stop if this window no longer holds focus."""
    assert_active_for_keys(widget.window())
    QTest.keyClick(widget, key, modifier)


@pytest.mark.xdist_group('real_display_focus')
def test_f5_runs_the_file_from_the_keyboard(bolt_stack):
    """The bug, stated as a test. Calling _run_now passed throughout."""
    _press(bolt_stack, Qt.Key.Key_F5)
    QTest.qWait(1500)

    assert bolt_stack._mate_result is not None, 'F5 produced no run'
    assert bolt_stack._mate_result.success
    names = [i.name for i in bolt_stack._mate_result.assembly.instances]
    assert names[:2] == ['plate_bottom', 'plate_top']


@pytest.mark.xdist_group('real_display_focus')
def test_ctrl_m_enters_mate_mode_from_the_keyboard(bolt_stack):
    _press(bolt_stack, Qt.Key.Key_F5)
    QTest.qWait(1500)
    _press(bolt_stack, Qt.Key.Key_M, Qt.KeyboardModifier.ControlModifier)

    assert bolt_stack._mate.active is True
    assert bolt_stack._mate_action.isChecked() is True


@pytest.mark.xdist_group('real_display_focus')
def test_the_whole_gesture_writes_the_mate_into_the_editor(bolt_stack,
                                                           monkeypatch):
    """Open, F5, Ctrl+M, pick, pick, drag-to-snap, Coincident."""
    _press(bolt_stack, Qt.Key.Key_F5)
    QTest.qWait(1500)
    _press(bolt_stack, Qt.Key.Key_M, Qt.KeyboardModifier.ControlModifier)

    opened = []
    monkeypatch.setattr(bolt_stack, '_open_mate_palette',
                        lambda: opened.append(True))
    bolt_stack._on_face_selected(FacePick('plate_bottom', PLATE_TOP_FACE))
    bolt_stack._on_face_selected(FacePick('plate_top', PLATE_BOTTOM_FACE))
    assert opened == []
    assert bolt_stack._mate.session.state == 'ready'
    assert bolt_stack._mate.snapping

    before = bolt_stack._editor.text()
    entry = next(e for e in bolt_stack._mate.session.palette()
                 if e.key == KIND_COINCIDENT)
    bolt_stack._apply_mate(entry)
    bolt_stack._commit_mate_snap()
    QTest.qWait(500)

    after = bolt_stack._editor.text()
    assert after != before, 'accepting the mate wrote nothing'
    assert f"plate_bottom.face('{PLATE_TOP_FACE}')" in after
    assert f"plate_top.face('{PLATE_BOTTOM_FACE}')" in after
    assert "name='plate_bottom_plate_top'" in after


@pytest.mark.xdist_group('real_display_focus')
def test_the_preview_cleans_up_after_itself(bolt_stack, monkeypatch, tmp_path):
    """A crashed preview leaves a sibling file; a clean one must not."""
    _press(bolt_stack, Qt.Key.Key_F5)
    QTest.qWait(1500)
    _press(bolt_stack, Qt.Key.Key_M, Qt.KeyboardModifier.ControlModifier)
    monkeypatch.setattr(bolt_stack, '_open_mate_palette', lambda: None)
    bolt_stack._on_face_selected(FacePick('plate_bottom', PLATE_TOP_FACE))
    bolt_stack._on_face_selected(FacePick('plate_top', PLATE_BOTTOM_FACE))
    entry = next(e for e in bolt_stack._mate.session.palette()
                 if e.key == KIND_COINCIDENT)
    bolt_stack._apply_mate(entry)
    bolt_stack._commit_mate_snap()
    QTest.qWait(500)

    assert list(tmp_path.glob('.*preview*')) == []
