"""Drawing-context chrome, offscreen.

Walks the live menu bar, toolbar, and palette after a ``.kendraw`` is
the open document. Part context is restored at the end and must still
carry Mark as nX… (unit C reworks that menu; this unit does not).

BEFORE counts are the §2.2 audit at ``05dd2781``. AFTER counts are what
this window shows with unit B's ``kenforma.drawing.commands`` imported
(rebased on main ``719d8704``, which includes #2553) and are pinned here.
"""

from __future__ import annotations

import shutil
import warnings
from pathlib import Path

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QEvent, Qt                       # noqa: E402
from PyQt6.QtGui import QGuiApplication, QKeyEvent, QWindow  # noqa: E402
from PyQt6.QtTest import QTest                            # noqa: E402
from PyQt6.QtWidgets import QApplication                  # noqa: E402

from kenforma.ui.command_palette import (                 # noqa: E402
    _trigger_identity, bind_catalog, harvest_menu_commands,
)
from kenforma.ui.context_menu import (                    # noqa: E402
    EDGE_IN_PART, EMPTY, FACE_IN_PART, Target, entries_for,
)
from kenforma.ui.drawing_buckets import (                 # noqa: E402
    CONTEXT_DRAWING, DRAWING_PALETTE_COUNT, PROP_COMMAND_ID, PROP_CONTEXTS,
)
from kenforma.ui.drawing_context import read_contexts     # noqa: E402
from kenforma.ui.drawing_preview import DrawingPreviewPanel  # noqa: E402
from kenforma.ui.drawing_preview_controller import (      # noqa: E402
    SHEET_TARGET_DIMENSION, SHEET_TARGET_SHEET, SHEET_TARGET_VIEW,
    sheet_menu_entries,
)
from kenforma.ui.mainwindow import KenformaMainWindow     # noqa: E402
from kenforma.ui.menu_walk import menu_label, walk_menu   # noqa: E402
from kenforma.ui.primary_chrome import (                  # noqa: E402
    PALETTE_MODE_DRAWING, empty_query_commands,
)
from kenforma.ui.viewport import TAB_3D, TAB_DRAWING      # noqa: E402
from ._ui_window import closing, without_gl               # noqa: E402

pytestmark = pytest.mark.display

#: §2.2 at 05dd2781. Pinned by assertion; this window cannot remeasure it.
BEFORE_05DD2781 = {
    'menu_bar_leaves': 173,
    'drawing_menu': 86,
    'toolbar_buttons': 11,
    'palette_all': 177,
    'largest_context_menu': 102,
    'blank_ctrl_k': 8,
    'sheet_ring': 3,
}

#: Measured on the drawing-context window. Drawing's top level is the
#: eleven everyday verbs, four submenus, and one More commands row.
#: Rebuild report and Check Drawing are overflow rows under Check &
#: Export, not new top-level rows, so ``drawing_menu`` stays 16. Each
#: is still a menu-bar leaf, so ``menu_bar_leaves`` counts them. R2013
#: DXF and Kenforma DWG (KF1) add two Check & Export leaves over the
#: 59-count pin.
#: Diagnostic rows are leaves under a disabled Advanced caption, and
#: that caption is a leaf in each submenu that has one. Group tabs do
#: not count toward the 12.
AFTER = {
    # Auxiliary view, Break view and Crop view add three Layout leaves.
    'menu_bar_leaves': 66,
    'drawing_menu': 16,
    'toolbar_buttons': 7,
    'palette_all': DRAWING_PALETTE_COUNT,
    'largest_context_menu': 8,
    'blank_ctrl_k': 8,
    'layout_verbs': 7,
    'annotate_verbs': 7,
    'check_verbs': 6,
}

_SENTINEL_ATTRS = (
    '_hole_action',
    '_fillet_action',
    '_extrude_action',
    '_mate_action',
    '_sketch_on_plane_action',
    '_feature_dag_action',
    '_interference_action',
    '_explode_action',
    '_mate_distance_action',
)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _widget_alive(widget) -> bool:
    if widget is None:
        return False
    try:
        widget.isVisible()
    except RuntimeError:
        return False
    return True


def _show_left_pane(window) -> None:
    """Put the editor pane back if this test hid it.

    The pane lives on a window ``closing`` does not destroy. A later
    test builds its own window, but a hidden pane is still the chrome
    Qt last saw on the one this test left behind.
    """
    pane = getattr(window, '_left_pane', None)
    if pane is None:
        return
    try:
        if pane.isHidden():
            pane.setVisible(True)
    except RuntimeError:
        return


def _close_plain_top_level(widget) -> None:
    """Close a top-level that is not a ``KenformaMainWindow``."""
    try:
        widget.close()
        widget.deleteLater()
    except RuntimeError:
        return


def _kept(obj, known) -> bool:
    """True when ``obj`` is a wrapper captured before the test."""
    for item in known:
        if obj is item:
            return True
    return False


def _parentless(obj) -> bool:
    """True when no other window owns this top-level.

    A menu is a top-level widget whose ``parent()`` is the window that
    opened it. A popup ``QWindow`` names that owner with
    ``transientParent()``. Either one goes away with the owner, so
    closing it here pulls it out from under that window.
    """
    try:
        if obj.parent() is not None:
            return False
    except RuntimeError:
        return False
    transient_parent = getattr(obj, 'transientParent', None)
    if transient_parent is None:
        return True
    try:
        return transient_parent() is None
    except RuntimeError:
        return False


def _snapshot_top_levels():
    """Return the top-level wrappers open right now.

    Callers keep both lists. A later ``topLevelWidgets()`` returns
    these same objects, so ``is`` still means the window was already
    open. An ``id()`` set drops the wrappers; the next fetch builds
    new ones, and a reused id can hide a window this test opened.
    """
    return (
        list(QApplication.topLevelWidgets()),
        list(QGuiApplication.topLevelWindows()),
    )


def _top_levels_opened_since(before_widgets, before_windows):
    """Parentless top-levels that were not open before the test.

    ``before_widgets`` and ``before_windows`` are the lists from
    ``_snapshot_top_levels`` and have to stay alive. ``is`` still means
    this window was already open.
    """
    opened = []
    handles = []
    for widget in QApplication.topLevelWidgets():
        if not _widget_alive(widget):
            continue
        try:
            handle = widget.windowHandle()
        except RuntimeError:
            handle = None
        if handle is not None:
            handles.append(handle)
        if _kept(widget, before_widgets) or not _parentless(widget):
            continue
        opened.append(widget)
    for qwindow in QGuiApplication.topLevelWindows():
        if not _widget_alive(qwindow):
            continue
        if _kept(qwindow, before_windows) or _kept(qwindow, handles):
            continue
        if not _parentless(qwindow):
            continue
        opened.append(qwindow)
    return opened


def _warn_left_open(opened, window) -> None:
    """Name each top-level the fixture is closing besides its own window.

    The warning is the record of what the test left open. It does not
    fail the test.
    """
    labels = []
    for obj in opened:
        if obj is window or not _widget_alive(obj):
            continue
        try:
            object_name = obj.objectName()
        except RuntimeError:
            continue
        labels.append(f'{type(obj).__name__} objectName={object_name!r}')
    if not labels:
        return
    warnings.warn(
        'drawing-context fixture closed top-level windows the test left '
        'open: ' + ', '.join(labels),
        UserWarning,
        stacklevel=2,
    )


def release_drawing_context_windows(window, opened, active_before) -> None:
    """Close every top-level this test opened and put Qt back.

    ``closing`` hides a main window. It does not clear the active
    window. After a test that builds a second ``KenformaMainWindow``,
    or that runs a document (the leave test does both), the next
    ``show()`` can come up visible and not active. A later test that
    expects ``show()`` to take the active window then misses window
    shortcuts. ``test_drawing_shares_ctrl_e_with_the_code_editor``
    passes alone and fails immediately after
    ``test_leaving_a_drawing_restores_the_part_menu`` for that reason
    when the chord is left to whatever ``show()`` activated.

    ``opened`` is every parentless top-level the test created, not only
    main windows. A plain ``QWidget`` or a bare ``QWindow`` is closed
    here too, so one test does not leave it active for the next. A
    menu stays with its owner.

    A visible window that was already active before this test gets
    activation back. Otherwise the active window is cleared, which
    is what lets the next test's ``show()`` take it.
    """
    for extra in opened:
        if extra is window or not _widget_alive(extra):
            continue
        if isinstance(extra, KenformaMainWindow):
            _show_left_pane(extra)
            closing(extra)
        else:
            _close_plain_top_level(extra)
    if _widget_alive(window):
        _show_left_pane(window)
        closing(window)
    focus = QApplication.focusWidget()
    if focus is not None:
        try:
            focus.clearFocus()
        except RuntimeError:
            pass
    restored = False
    if _widget_alive(active_before):
        try:
            if active_before.isVisible():
                QApplication.setActiveWindow(active_before)
                restored = True
        except RuntimeError:
            restored = False
    if not restored:
        QApplication.setActiveWindow(None)
    QApplication.processEvents()


def _deliver_ctrl_e(window, widget) -> None:
    """Press Ctrl+E on ``widget``. Do not ask the window manager.

    Qt matches this window shortcut only while ``window`` is the
    active one. Which child has focus does not matter. A locked
    display never becomes the active window, and a previous test can
    leave another top-level active. ``setActiveWindow`` is the
    in-process call the platform handler would make after a real
    activation. It does not ask the window manager, so a locked
    session still runs the chord. ``QTest.keyClick`` posts the key
    at ``widget``.

    Nothing here skips. A skip when no window is active would never
    run on the locked laptop, and the gate would count that as green.

    Returns whether the editor pane was hidden immediately before
    ``keyClick`` and immediately after it. Nothing processes events
    between those two reads, so a timer or an activation change cannot
    move the pane in that gap and make a press that did nothing look
    like it worked. Activation itself happens before the first read.
    """
    QApplication.setActiveWindow(window)
    # Recorded on the widget the key is aimed at. The shortcut is
    # window-level, so this is not what makes the chord match.
    widget.setFocus(Qt.FocusReason.OtherFocusReason)
    pane = getattr(window, '_left_pane', None)
    # No event processing between this read, the key, and the read
    # after it. Only the chord can have moved the pane.
    before = pane.isHidden() if pane is not None else None
    QTest.keyClick(
        widget, Qt.Key.Key_E, Qt.KeyboardModifier.ControlModifier, 0)
    after = pane.isHidden() if pane is not None else None
    # keyClick leaves Ctrl latched. Release it on the same widget so
    # the next test does not see it held.
    QTest.keyRelease(widget, Qt.Key.Key_Control, delay=0)
    QApplication.processEvents()
    return before, after


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'drawing-context.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    active_before = QApplication.activeWindow()
    # Keep the wrappers. A later topLevelWidgets() returns these same
    # objects, so `is` still sees a window that was already open.
    before_w, before_win = _snapshot_top_levels()
    with without_gl():
        win = KenformaMainWindow()
    yield win
    opened = _top_levels_opened_since(before_w, before_win)
    _warn_left_open(opened, win)
    release_drawing_context_windows(win, opened, active_before)


def _drawing_menu(win):
    for action in win.menuBar().actions():
        menu = action.menu()
        if menu is not None and menu_label(action) == 'Drawing':
            return action, menu
    raise AssertionError('Drawing menu missing')


def _reachable(bar):
    leaves = []

    def walk(actions, ancestors_visible):
        for action in actions:
            if action.isSeparator():
                continue
            menu = action.menu()
            visible = ancestors_visible and action.isVisible()
            if menu is not None:
                walk(menu.actions(), visible)
            elif visible:
                leaves.append(action)

    walk(bar.actions(), True)
    return leaves


def _shown_tip(widget) -> str:
    """Tooltip text after Qt has treated it as rich text."""
    from PyQt6.QtGui import QTextDocument

    doc = QTextDocument()
    doc.setHtml(widget.toolTip() or '')
    return doc.toPlainText()


def _toolbar_actions(win):
    return [action for action in win._toolbar.actions() if not action.isSeparator()]


@pytest.mark.xdist_group('real_display_focus')
def test_part_drawing_menu_still_has_mark_as_nx(window):
    _action, menu = _drawing_menu(window)
    labels = [menu_label(action) for action in menu.actions()]
    assert any(label.startswith('Mark as nX') for label in labels)
    assert window._ui_context() != 'drawing'


@pytest.mark.xdist_group('real_display_focus')
def test_no_part_only_action_visible_in_drawing(window):
    assert BEFORE_05DD2781 == {
        'menu_bar_leaves': 173,
        'drawing_menu': 86,
        'toolbar_buttons': 11,
        'palette_all': 177,
        'largest_context_menu': 102,
        'blank_ctrl_k': 8,
        'sheet_ring': 3,
    }
    window._file_path = Path('probe.kendraw')
    window._update_drawing_target()
    assert window._ui_context() == 'drawing'
    assert window._hour_path_action.text() == 'Hour path panel'

    bar = window.menuBar()
    untagged = [
        menu_label(action)
        for action, _group in walk_menu(bar.actions())
        if not action.property(PROP_COMMAND_ID)
    ]
    parents = [
        menu_label(action)
        for action in bar.actions()
        if action.menu() is not None and not action.property(PROP_COMMAND_ID)
    ]
    assert untagged == [], untagged
    assert parents == [], parents

    bad = []
    for action, _group in walk_menu(bar.actions()):
        if not (action.isVisible() or action.isEnabled()):
            continue
        contexts = read_contexts(action.property(PROP_CONTEXTS)) or frozenset()
        if CONTEXT_DRAWING not in contexts:
            bad.append(menu_label(action))
    assert bad == [], bad

    for attr in _SENTINEL_ATTRS:
        action = getattr(window, attr)
        assert not action.isVisible(), attr
        assert not action.isEnabled(), attr
    for action, group in walk_menu(bar.actions()):
        if group in ('Section', 'Box-select', 'Sketch on Plane'):
            assert not action.isVisible(), (group, menu_label(action))
            assert not action.isEnabled(), (group, menu_label(action))
        if menu_label(action).startswith('Mark as nX'):
            assert not action.isVisible()
            assert not action.isEnabled()

    keys = [action.iconText() for action in _toolbar_actions(window)]
    assert len(keys) == AFTER['toolbar_buttons']
    from kenforma.ui.primary_chrome import (
        STEM_NEW, STEM_OPEN, STEM_REDO, STEM_RUN, STEM_SAVE, STEM_SEARCH,
        STEM_UNDO,
    )
    assert keys == [
        STEM_NEW, STEM_OPEN, STEM_SAVE, STEM_RUN, STEM_UNDO, STEM_REDO,
        STEM_SEARCH,
    ]
    assert window._toolbar.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextUnderIcon

    bound = bind_catalog(
        window, harvest_menu_commands(window, context='drawing'),
        context='drawing',
    )
    titles = [row.spec.title for row in bound]
    assert len(titles) == AFTER['palette_all'], titles
    assert len({title.casefold() for title in titles}) == len(titles)
    triggers = [_trigger_identity(row.trigger, row.source) for row in bound]
    assert len(triggers) == len(set(triggers))
    assert '(no recent files)' not in titles
    assert any(title.endswith(' (part)') for title in titles)
    blank = empty_query_commands(
        [row.spec for row in bound], recent_keys=['hole'],
        mode=PALETTE_MODE_DRAWING,
    )
    assert [cmd.key for cmd in blank] == [
        'draw', 'insert_all', 'edit_sheet', 'fit_sheet',
        'export_pdf', 'export_svg', 'save', 'run',
    ]
    assert len(blank) == AFTER['blank_ctrl_k']
    assert 'hole' not in [cmd.key for cmd in blank]

    leaves = _reachable(bar)
    _top, drawing = _drawing_menu(window)
    drawing_rows = [action for action in drawing.actions() if not action.isSeparator()]
    state = window._menu_state()
    menus = [
        entries_for(Target(FACE_IN_PART, None, 'Plate.top'), state),
        entries_for(Target(EDGE_IN_PART, None, 'Plate.top.edge_0'), state),
        entries_for(Target(EMPTY), state),
        sheet_menu_entries(
            has_sheet=True, move_mode=False, movable_views=1,
            resizable_dimensions=1, target=SHEET_TARGET_SHEET),
        sheet_menu_entries(
            has_sheet=True, move_mode=False, movable_views=1,
            target=SHEET_TARGET_VIEW),
        sheet_menu_entries(
            has_sheet=True, move_mode=False, movable_views=0,
            resizable_dimensions=1, target=SHEET_TARGET_DIMENSION),
    ]
    largest = max(len(rows) for rows in menus)
    after = {
        'menu_bar_leaves': len(leaves),
        'drawing_menu': len(drawing_rows),
        'toolbar_buttons': len(_toolbar_actions(window)),
        'palette_all': len(titles),
        'largest_context_menu': largest,
        'blank_ctrl_k': len(blank),
    }
    assert after['menu_bar_leaves'] == AFTER['menu_bar_leaves'], after
    assert after['drawing_menu'] == AFTER['drawing_menu'], [
        menu_label(action) for action in drawing_rows
    ]
    direct = [action for action in drawing_rows if action.menu() is None]
    submenus = [action for action in drawing_rows if action.menu() is not None]
    assert len(direct) == 12
    assert len(direct) <= 12
    assert len(submenus) <= 5
    for action in submenus:
        for child in action.menu().actions():
            assert child.menu() is None
    assert after['largest_context_menu'] == AFTER['largest_context_menu']
    assert all(len(rows) <= 8 for rows in menus)
    assert not any(
        getattr(row, 'label', '').startswith('Mark as')
        for rows in menus for row in rows
    )


def _intended_menu_label(command_id: str) -> str:
    """Human words for one drawing-menu row.

    The table is the catalog label (``Bucket.label`` or the drawing
    verb's label). ``MENU_LABELS`` overrides that. ``&&`` in an override
    is one literal ampersand; a single ``&`` is a mnemonic and is dropped.
    """
    from kenforma.ui.drawing_buckets import (
        BY_ID, GROUP_LABELS, MENU_LABELS, MORE_COMMANDS_STEM,
        load_drawing_verbs,
    )
    from kenforma.ui.menu_walk import strip_mnemonics

    if command_id == '_search_action':
        return MORE_COMMANDS_STEM
    if command_id.startswith('heading:'):
        return GROUP_LABELS[command_id.split(':', 1)[1]]
    if command_id in MENU_LABELS:
        return strip_mnemonics(MENU_LABELS[command_id])
    row = BY_ID.get(command_id)
    if row is not None and row.label:
        return row.label
    for verb in load_drawing_verbs():
        if verb.id == command_id:
            return verb.label
    if command_id == '':
        return ''
    raise AssertionError(command_id)


@pytest.mark.xdist_group('real_display_focus')
def test_drawing_menu_escapes_literal_ampersands(window):
    """Rendered drawing-menu text matches the label table.

    Qt uses a single '&' as a mnemonic, which drew "Check _Export",
    "Sheet size _scale", and "GDT" for GD&T. ``&&`` is a literal
    ampersand. For every drawing menu and submenu action, the caption
    with mnemonics stripped equals the human label: ``&&`` becomes
    ``&``, and a single ``&x`` becomes ``x``.
    """
    from kenforma.ui.menu_walk import strip_mnemonics

    window._file_path = Path('probe.kendraw')
    window._update_drawing_target()
    _owner, menu = _drawing_menu(window)
    bad = []

    def walk(actions):
        for action in actions:
            raw = action.text() or ''
            rendered = strip_mnemonics(raw)
            command_id = '' if action.isSeparator() else str(
                action.property('kenforma_command_id') or '')
            # The Advanced caption is a disabled label, not a verb.
            if command_id == 'drawing:advanced-caption':
                child = action.menu()
                if child is not None:
                    walk(child.actions())
                continue
            if action.isSeparator():
                expected = ''
            else:
                expected = _intended_menu_label(command_id)
            if rendered != expected:
                bad.append((command_id or 'sep', raw, rendered, expected))
            child = action.menu()
            if child is not None:
                walk(child.actions())

    walk(menu.actions())
    assert bad == [], bad


@pytest.mark.xdist_group('real_display_focus')
def test_group_strip_hides_empty_groups_and_respects_twelve(window, qapp):
    panel = DrawingPreviewPanel()
    try:
        assert panel.visible_group_names() == [
            'layout', 'annotate', 'tables', 'sheet', 'check_export',
        ]
        assert [button.text() for button in panel._group_buttons.values()] == [
            'Layout', 'Annotate', 'Tables', 'Sheet', 'Check && Export',
        ]
        assert panel.visible_verb_labels() == [
            'Edit sheet', 'Fit sheet', '1:1', 'Sheet | 3D',
            'Base view', 'Section', 'Detail',
        ]
        assert len(panel.visible_verb_labels()) == AFTER['layout_verbs']
        assert 5 + len(panel.visible_verb_labels()) <= 12
        for button_text in panel.visible_verb_labels():
            assert button_text
        panel._select_group('annotate')
        assert panel.visible_verb_labels() == [
            'Suggest dimensions', 'Dimension', 'Note', 'GD&&T', 'Datum',
            'Surface finish', 'Balloon',
        ]
        assert len(panel.visible_verb_labels()) == AFTER['annotate_verbs']
        from kenforma.ui.drawing_buckets import merged_strip_verbs
        from kenforma.ui.menu_walk import strip_mnemonics
        verb_labels = {verb.id: verb.label for verb in merged_strip_verbs()}
        for name in panel.visible_group_names():
            panel._select_group(name)
            for verb_id, button in panel._extra_buttons.items():
                if button.isHidden() or verb_id not in verb_labels:
                    continue
                assert strip_mnemonics(button.text()) == verb_labels[verb_id], (
                    name, verb_id, button.text(),
                )
        assert strip_mnemonics(panel._extra_buttons['gdt'].text()) == 'GD&T'
        panel._select_group('sheet')
        assert strip_mnemonics(panel._extra_buttons['sheet'].text()) == (
            'Sheet size & scale'
        )
        by_id = {verb.id: verb for verb in merged_strip_verbs()}
        panel._more_verbs = (by_id['gdt'], by_id['sheet'])
        more_labels = [
            strip_mnemonics(action.text())
            for action in panel._more_menu().actions()
        ]
        assert more_labels == ['GD&T', 'Sheet size & scale']
        panel._select_group('check_export')
        assert len(panel.visible_verb_labels()) == AFTER['check_verbs']
        assert all(panel.visible_verb_labels())
    finally:
        panel.close()


def _add_sheet_tabs(viewport):
    """3D and Drawing tabs, identified by id rather than the label."""
    viewport._tabs.addTab('3D')
    viewport._tabs.setTabData(viewport._tabs.count() - 1, TAB_3D)
    viewport._tabs.addTab('Drawing')
    viewport._tabs.setTabData(viewport._tabs.count() - 1, TAB_DRAWING)


@pytest.mark.xdist_group('real_display_focus')
def test_f_fits_sheet_and_chip_reads_drawing(window):
    viewport = window._viewport
    _add_sheet_tabs(viewport)
    viewport._tabs.setTabText(viewport._tabs.count() - 1, 'Sheet')
    viewport._tabs.setVisible(True)
    viewport._tabs.setCurrentIndex(1)
    assert viewport.drawing_tab_active()
    assert viewport._mode_chip.text() == 'DRAWING'
    # isHidden, not isVisible: the viewport itself is not on screen
    # in this offscreen fixture, so a shown child still reports
    # isVisible() false.
    assert viewport._home_btn.isHidden()
    assert viewport._fit_btn.isHidden()
    assert viewport._box_filter_bar.isHidden()

    panel = viewport.drawing_preview
    if panel is None:
        panel = DrawingPreviewPanel()
        viewport._drawing_panel = panel
    calls = []
    panel.fit_to_window = lambda: calls.append('sheet')
    window._fit_to_view = lambda: calls.append('camera')
    window._go_home = lambda: calls.append('home-camera')
    window._activate_fit()
    window._activate_home()
    assert calls == ['sheet', 'sheet']

    viewport._tabs.setCurrentIndex(0)
    assert not viewport.drawing_tab_active()
    assert viewport._mode_chip.text() != 'DRAWING'
    assert not viewport._home_btn.isHidden()
    calls.clear()
    window._activate_fit()
    assert calls == ['camera']


@pytest.mark.xdist_group('real_display_focus')
def test_part_chords_inert_in_drawing(window):
    window._file_path = Path('probe.kendraw')
    window._update_drawing_target()
    viewport = window._viewport
    if viewport._tab_index(TAB_DRAWING) < 0:
        _add_sheet_tabs(viewport)
    viewport._tabs.setVisible(True)
    viewport._tabs.setCurrentIndex(viewport._tab_index(TAB_DRAWING))
    assert viewport.drawing_tab_active()

    assert not window._mate_action.isEnabled()
    assert not window._hole_action.isEnabled()

    filt = window._viewport_key_filter
    hold = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_M, Qt.KeyboardModifier.NoModifier)
    assert filt.eventFilter(viewport, hold) is False
    assert not window._mate.active

    snapped = []
    window._snap_numpad_view = lambda name: snapped.append(name)
    numpad = QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_1, Qt.KeyboardModifier.KeypadModifier)
    assert filt.eventFilter(viewport, numpad) is False
    assert snapped == []

    viewport._tabs.setCurrentIndex(viewport._tab_index(TAB_3D))
    assert filt.eventFilter(viewport, hold) is False
    assert filt.eventFilter(viewport, numpad) is True
    assert snapped == ['front']


_KENDRAW_SOURCE = (
    'from kenforma.drawing import Drawing, Sheet\n'
    "d = Drawing(sheet=Sheet.A(scale='1:1'))\n"
)
_PART_SOURCE = 'width = 1\n'

_ENABLED_AFTER_LEAVE = (
    '_mate_action',
    '_hole_action',
    '_extrude_action',
    '_fillet_action',
    '_sketch_on_plane_action',
    '_undo_action',
    '_redo_action',
    '_suggest_action',
    '_export_pdf_action',
    '_export_svg_action',
)


def _enabled_map(win):
    return {
        name: bool(getattr(win, name).isEnabled())
        for name in _ENABLED_AFTER_LEAVE
    }


@pytest.mark.xdist_group('real_display_focus')
def test_leaving_a_drawing_restores_the_part_menu(window, tmp_path):
    """Open a real drawing, run it, then open a part through _load_file.

    Ctrl+M has to fire again. The enabled flags have to match a window
    that only ever opened the part.
    """
    from kenforma.ui.mate_mode import NOT_AN_ASSEMBLY

    drawing = tmp_path / 'sheet.kendraw'
    drawing.write_text(_KENDRAW_SOURCE, encoding='utf-8')
    part = tmp_path / 'block.kenforma'
    part.write_text(_PART_SOURCE, encoding='utf-8')

    window._load_file(drawing)
    assert window._ui_context() == 'drawing'
    window._run_now()
    for attr in _SENTINEL_ATTRS:
        action = getattr(window, attr)
        assert (not action.isVisible()) or (not action.isEnabled()), attr
    assert window._hour_path_action.text() == 'Hour path panel'
    assert window._search_action.text() == 'More commands…'

    # A refresher during the drawing records the new part-context
    # enabled state and does not bring the action back.
    saved_part = window._last_part
    window._last_part = type('Part', (), {
        'can_undo': True, 'can_redo': False,
    })()
    window._refresh_sketch_on_plane_actions()
    window._refresh_undo_redo_actions()
    assert not window._sketch_on_plane_action.isEnabled()
    assert not window._mate_action.isEnabled()
    window._statusbar.show_message('')
    window._mate_action.trigger()
    assert not window._mate.active
    assert 'assembly' not in window._statusbar._msg_label.text().casefold()
    window._last_part = saved_part

    window._load_file(part)
    assert window._ui_context() == 'part'
    _action, menu = _drawing_menu(window)
    labels = [menu_label(action) for action in menu.actions()]
    assert any(label.startswith('Mark as nX') for label in labels)
    assert window._mate_action.isEnabled()
    assert window._extrude_action.isEnabled()
    assert window._hour_path_action.text() == '&Hour path'
    # Decision 5: the words the user reads. The Edit menu keeps its
    # mnemonic, so the stored caption is '&Command palette'.
    assert menu_label(window._search_action) == 'Command palette'
    assert window._search_action.text() == '&Command palette'
    top = [menu_label(action) for action in window.menuBar().actions() if action.isVisible()]
    assert 'View' in top and 'Features' in top
    assert 'Sketch' in [action.iconText() for action in _toolbar_actions(window)]

    assert window._mate_action.shortcut().toString() == 'Ctrl+M'
    window._mate_action.trigger()
    assert NOT_AN_ASSEMBLY in window._statusbar._msg_label.text()
    assert window._mate.active is False

    with without_gl():
        fresh = KenformaMainWindow()
    try:
        fresh._load_file(part)
        for win in (window, fresh):
            win._refresh_sketch_on_plane_actions()
            win._refresh_section_actions()
            win._refresh_undo_redo_actions()
        assert _enabled_map(window) == _enabled_map(fresh)
    finally:
        fresh._dirty = False
        closing(fresh)


@pytest.mark.xdist_group('real_display_focus')
def test_available_greys_the_verb_and_status_quotes_the_refusal(window, monkeypatch):
    """A verb ``available()`` refuses is grey, and the status line quotes it.

    The menu row reads ``General notes…``. The strip keeps the catalog
    word ``Note``.
    """
    from kenforma.ui import drawing_buckets
    from kenforma.ui.drawing_context import (
        dispatch_verb, refresh_verb_availability,
    )

    class Refusal:
        def __init__(self, message, hint=''):
            self.message = message
            self.hint = hint

        def __str__(self):
            return self.message

    reason = Refusal(
        'A note needs text the caller chose.',
        'Pass text. The verb does not invent a sentence.',
    )

    class Verb:
        id = 'note'
        label = 'Note'
        bucket = 'annotate'
        tier = 'primary'
        kind = 'edit'

        def available(self, drawing, target=None):
            return reason

        def emit(self, source, target=None, **options):
            raise AssertionError('a greyed verb must not emit')

    monkeypatch.setattr(drawing_buckets, 'load_drawing_verbs', lambda: [Verb()])
    window._file_path = Path('probe.kendraw')
    window._update_drawing_target()
    action = window._drawing_verb_actions['note']
    assert action.text() == 'General notes…'
    assert not action.isEnabled()
    assert _shown_tip(action) == (
        'A note needs text the caller chose. '
        'Pass text. The verb does not invent a sentence.'
    )

    panel = DrawingPreviewPanel()
    window._viewport._drawing_panel = panel
    panel._select_group('annotate')
    refresh_verb_availability(window)
    button = panel._extra_buttons['note']
    assert button.text() == 'Note'
    assert not button.isEnabled()
    assert 'A note needs text the caller chose.' in _shown_tip(button)

    dispatch_verb(window, 'note')
    shown = window._statusbar._msg_label.text()
    assert shown == (
        '✗ A note needs text the caller chose. '
        'Pass text. The verb does not invent a sentence.'
    )


@pytest.mark.xdist_group('real_display_focus')
def test_availability_follows_the_unsaved_editor_buffer(window, tmp_path):
    """A parts list typed and not saved greys from the buffer.

    The saved file has ``load_assembly`` and no parts list, so Parts
    list is enabled. The buffer adds the parts list, and Parts list
    then refuses. Note stays enabled. Balloon follows unit B and
    asks for an assembly view. This PR does not hold it grey.
    """
    from types import SimpleNamespace

    from kenforma.drawing.commands import drawing_verbs
    from kenforma.ui.drawing_context import refresh_verb_availability

    saved = 'assembly = d.load_assembly(__file__, "box.kenforma")\n'
    buffered = saved + 'd.annotate(PartsList(bom=assembly))\n'
    path = tmp_path / 'live.kendraw'
    path.write_text(saved, encoding='utf-8')

    verbs = {verb.id: verb for verb in drawing_verbs()}

    class _FileOnly:
        source_path = path

    assert verbs['parts_list'].available(_FileOnly()) is True
    assert str(verbs['balloon'].available(_FileOnly())) == (
        'Balloon needs an assembly view.'
    )

    window._file_path = path
    window._update_drawing_target()
    window._editor.setText(buffered)
    drawing = SimpleNamespace(source_path=path)
    panel = getattr(window._viewport, '_drawing_panel', None)
    if panel is None:
        panel = DrawingPreviewPanel()
        window._viewport._drawing_panel = panel
    panel._result = SimpleNamespace(drawing=drawing)
    refresh_verb_availability(window)

    assert drawing.kendraw_source == buffered
    assert path.read_text(encoding='utf-8') == saved
    parts = window._drawing_verb_actions['parts_list']
    balloon = window._drawing_verb_actions['balloon']
    note = window._drawing_verb_actions['note']
    assert not parts.isEnabled()
    assert _shown_tip(parts) == 'This drawing already has a parts list.'
    assert not balloon.isEnabled()
    assert _shown_tip(balloon) == (
        'Balloon needs an assembly view. '
        'A part face is not an instance in the assembly.'
    )
    assert note.isEnabled()
    assert 'parts list' not in note.toolTip().casefold()


@pytest.mark.xdist_group('real_display_focus')
def test_drawing_shares_ctrl_e_with_the_code_editor(window):
    """A drawing uses main's Ctrl+E. It does not bind a second one.

    The View menu is hidden while a ``.kendraw`` is open. Show Code
    Editor stays enabled, so the same window shortcut still hides and
    shows the editor. The key is posted at the editor, then at the
    viewport. Before each press the active window is not this one:
    first nothing is active (a locked display, including a QWindow
    that is not active), then a second top-level is focused.
    """
    from PyQt6.QtGui import QShortcut

    from kenforma.ui.primary_chrome import CHORD_CODE_EDITOR, HELP_CHORDS

    install = (
        Path(__file__).resolve().parents[1] / 'INSTALL.md'
    ).read_text(encoding='utf-8')
    assert install.count(
        '| `Ctrl+E` | Show or hide the code editor |') == 1
    sheet = [row for row in HELP_CHORDS if row.chord == CHORD_CODE_EDITOR]
    assert len(sheet) == 1
    assert sheet[0].action == 'Show or hide the code editor'
    assert sheet[0].group == 'View / Navigate'

    window.resize(1400, 900)
    window.show()
    QApplication.processEvents()
    window._file_path = Path('probe.kendraw')
    window._update_drawing_target()
    assert window._ui_context() == 'drawing'
    view_owner = next(
        action for action in window.menuBar().actions()
        if action.menu() is not None and menu_label(action) == 'View'
    )
    assert not view_owner.isVisible()
    action = window._code_editor_action
    assert action.isEnabled()
    assert action.shortcut().toString() == 'Ctrl+E'
    menu_chords = [
        item.shortcut().toString()
        for item, _group in walk_menu(window.menuBar().actions())
        if item.shortcut().toString()
    ]
    assert menu_chords.count('Ctrl+E') == 1
    shortcut_chords = [
        shortcut.key().toString()
        for shortcut in window.findChildren(QShortcut)
        if shortcut.key().toString()
    ]
    assert 'Ctrl+E' not in shortcut_chords

    assert not window._left_pane.isHidden()
    # show() may have activated the window. A locked session does
    # not, and offscreen often leaves the QWindow active anyway.
    # Another QWindow takes that activation so this press is the
    # locked-display case: no widget is active, and this QWindow
    # is not active either.
    other_window = QWindow()
    other_window.resize(80, 80)
    other_window.show()
    other_window.requestActivate()
    handle = window.windowHandle()
    # A window manager answers show() and requestActivate()
    # asynchronously and can activate a window again after one
    # processEvents(). Keep clearing until it settles, about a
    # second, then assert. The chord is not sent until then.
    for _ in range(50):
        QApplication.setActiveWindow(None)
        QTest.qWait(20)
        if QApplication.activeWindow() is None and (
                handle is None or not handle.isActive()):
            break
    assert QApplication.activeWindow() is None
    assert handle is None or not handle.isActive()
    # The settle wait runs timers. Re-check the pane here, immediately
    # before the chord, so a late hide cannot satisfy the assert that
    # follows the press.
    assert not window._left_pane.isHidden()
    assert _deliver_ctrl_e(window, window._editor) == (False, True)
    assert window._left_pane.isHidden()

    # A second top-level is the active window. The chord is still
    # posted at this window's viewport. The shortcut is window-level.
    from PyQt6.QtWidgets import QWidget

    other = QWidget()
    try:
        other.resize(160, 160)
        other.show()
        for _ in range(50):
            QApplication.setActiveWindow(other)
            other.setFocus(Qt.FocusReason.OtherFocusReason)
            QTest.qWait(20)
            if QApplication.activeWindow() is other:
                break
        assert QApplication.activeWindow() is other
        # Same settle hole on the way back: a timer can show the pane
        # during the wait, and a press that does nothing would still
        # leave it showing.
        assert window._left_pane.isHidden()
        target = (
            window._viewport
            if not window._viewport.isHidden() else window)
        assert _deliver_ctrl_e(window, target) == (True, False)
        assert not window._left_pane.isHidden()
        assert action.isChecked()
    finally:
        other.close()
        other.deleteLater()
        other_window.close()
        other_window.deleteLater()
        QApplication.processEvents()
    assert not (
        QApplication.keyboardModifiers()
        & Qt.KeyboardModifier.ControlModifier)


@pytest.mark.xdist_group('real_display_focus')
def test_window_teardown_restores_activation_for_ctrl_e(window):
    """A second window and a hidden editor must not stick for the next test.

    The leave test opens another ``KenformaMainWindow``. Teardown
    closes that window, shows the editor pane again, and clears the
    active window. Ctrl+E is then posted at the new editor. Nothing
    is active beforehand, which is the locked-display case, and the
    pane hides. This check does that itself, so it does not depend
    on pytest order.
    """
    window._left_pane.setVisible(False)
    assert window._left_pane.isHidden()
    with without_gl():
        extra = KenformaMainWindow()
    # The leave test never shows the second window. Activation still
    # sticks on it, and the next show() then does not take focus.
    QApplication.setActiveWindow(extra)
    assert QApplication.activeWindow() is extra

    # None is the state when the leave test runs with nothing else
    # active, which is the order that misses Ctrl+E.
    release_drawing_context_windows(window, [extra], None)

    assert not extra.isVisible()
    assert not window._left_pane.isHidden()
    assert QApplication.activeWindow() is None

    with without_gl():
        nxt = KenformaMainWindow()
    try:
        nxt.resize(1400, 900)
        nxt.show()
        QApplication.processEvents()
        nxt._file_path = Path('probe.kendraw')
        nxt._update_drawing_target()
        QApplication.setActiveWindow(None)
        assert QApplication.activeWindow() is None
        assert _deliver_ctrl_e(nxt, nxt._editor) == (False, True)
        assert nxt._left_pane.isHidden()
    finally:
        nxt._dirty = False
        closing(nxt)


def test_fixture_keeps_preexisting_windows_and_closes_leaks(qapp):
    """A window from before the test stays up. One the test leaks is closed.

    The snapshot is ``_snapshot_top_levels``. Re-fetching
    ``topLevelWidgets()`` still returns those same objects, so ``is``
    matches a window that was already open. A menu and a transient
    child are owned, and this does not close them.
    """
    from PyQt6.QtWidgets import QMenu, QWidget

    preexisting = QWidget()
    preexisting.setObjectName('already-open')
    preexisting.resize(40, 40)
    preexisting.show()
    bare_before = QWindow()
    bare_before.setObjectName('already-qwindow')
    bare_before.resize(40, 40)
    bare_before.show()
    leaked = None
    leaked_window = None
    transient = None
    menu = None
    QApplication.processEvents()
    try:
        before_w, before_win = _snapshot_top_levels()

        leaked = QWidget()
        leaked.setObjectName('left-open')
        leaked.resize(40, 40)
        leaked.show()
        menu = QMenu(leaked)
        menu.setObjectName('owned-menu')
        menu.show()
        leaked_window = QWindow()
        leaked_window.setObjectName('left-open-qwindow')
        leaked_window.resize(40, 40)
        leaked_window.show()
        transient = QWindow()
        transient.setObjectName('transient-child')
        transient.setTransientParent(bare_before)
        transient.resize(40, 40)
        transient.show()
        QApplication.processEvents()

        # Stale-wrapper case: a fresh fetch must still be the wrappers
        # the snapshot kept. Dropping that list is what makes ``is`` miss.
        refetched = list(QApplication.topLevelWidgets())
        for kept in before_w:
            if _widget_alive(kept):
                assert any(kept is widget for widget in refetched)
        refetched_windows = list(QGuiApplication.topLevelWindows())
        for kept in before_win:
            if _widget_alive(kept):
                assert any(kept is qwindow for qwindow in refetched_windows)

        opened = _top_levels_opened_since(before_w, before_win)
        assert all(obj is not preexisting for obj in opened)
        assert all(obj is not bare_before for obj in opened)
        assert all(obj is not menu for obj in opened)
        assert all(obj is not transient for obj in opened)
        assert any(obj is leaked for obj in opened)
        assert any(obj is leaked_window for obj in opened)

        with pytest.warns(UserWarning, match="QWidget objectName='left-open'"):
            _warn_left_open(opened, None)
        for obj in opened:
            _close_plain_top_level(obj)
        QApplication.processEvents()

        assert preexisting.isVisible()
        assert bare_before.isVisible()
        assert transient.isVisible()
        assert not _widget_alive(leaked) or not leaked.isVisible()
        assert (
            not _widget_alive(leaked_window) or not leaked_window.isVisible())
    finally:
        for obj in (
                menu, leaked, leaked_window, transient,
                preexisting, bare_before):
            if obj is not None:
                _close_plain_top_level(obj)
        QApplication.processEvents()


def test_snapshot_matches_cpp_owned_widgets_by_identity(qapp):
    """C++-owned top-levels still match the snapshot by ``is``.

    Eight widgets are handed to C++ (``sip.transferto``) and the Python
    names are dropped, which is the case an ``id()`` snapshot gets
    wrong: the next ``topLevelWidgets()`` builds a new wrapper. The
    lists from ``_snapshot_top_levels`` have to keep those wrappers.
    """
    from PyQt6 import sip
    from PyQt6.QtWidgets import QWidget

    created = []
    for index in range(8):
        widget = QWidget()
        widget.setObjectName(f'cpp-owned-{index}')
        widget.resize(30, 30)
        widget.show()
        sip.transferto(widget, None)
        created.append(widget)
    QApplication.processEvents()
    del created
    before_w, before_win = _snapshot_top_levels()
    try:
        refetched = [
            widget for widget in QApplication.topLevelWidgets()
            if widget.objectName().startswith('cpp-owned-')
        ]
        assert len(refetched) == 8
        for widget in refetched:
            assert any(widget is item for item in before_w)
        opened = _top_levels_opened_since(before_w, before_win)
        for widget in refetched:
            assert all(obj is not widget for obj in opened)
    finally:
        for widget in before_w:
            if not isinstance(widget, QWidget):
                continue
            if (
                    _widget_alive(widget)
                    and widget.objectName().startswith('cpp-owned-')):
                _close_plain_top_level(widget)
        QApplication.processEvents()


@pytest.mark.xdist_group('real_display_focus')
def test_selection_refreshes_availability_without_a_run(window):
    """A face selection un-greys Datum and Balloon. Clearing greys them.

    The named-faces panel is the selection path: it emits the identifier
    and ``_highlight_selected_row`` stores it. The test does not assign
    ``_drawing_hit``. F5 is not part of it.
    """
    runs = []
    window._run_now = lambda: runs.append('run')
    window._file_path = Path('probe.kendraw')
    window._update_drawing_target()
    balloon = window._drawing_verb_actions['balloon']
    datum = window._drawing_verb_actions['datum_symbol']
    assert balloon.text() == 'Balloon'
    assert datum.text() == 'Datum'
    assert balloon.isEnabled() is False
    assert _shown_tip(balloon) == (
        'Balloon needs an assembly view. '
        'A part face is not an instance in the assembly.'
    )
    assert datum.isEnabled() is False
    assert 'face or a dimension' in _shown_tip(datum)

    window._highlight_selected_row('wing.top')
    assert window._selected_face_identifier == 'wing.top'
    assert datum.isEnabled() is True
    assert 'face or a dimension' not in _shown_tip(datum)
    assert balloon.isEnabled() is True
    assert 'assembly view' not in _shown_tip(balloon).casefold()
    assert runs == []

    window._highlight_selected_row('')
    assert window._selected_face_identifier == ''
    assert datum.isEnabled() is False
    assert 'face or a dimension' in _shown_tip(datum)
    assert balloon.isEnabled() is False
    assert _shown_tip(balloon) == (
        'Balloon needs an assembly view. '
        'A part face is not an instance in the assembly.'
    )
    assert runs == []


@pytest.mark.xdist_group('real_display_focus')
def test_revision_hint_stays_visible_in_the_tooltip(window, monkeypatch):
    """A ``<revision>`` hint is plain text, not a tag Qt swallows.

    The primary sentence is the caller-field label. The hint follows.
    """
    from kenforma.ui import drawing_buckets
    from kenforma.ui.drawing_context import refresh_verb_availability

    class _Field:
        name = 'description'
        label = 'Description'

    class _Refusal:
        message = 'The revision text comes from the caller.'
        hint = 'Pass description. The verb does not write <revision> on its own.'

    class _Verb:
        id = 'revise'
        label = 'Revise'
        caller_fields = (_Field(),)

        def available(self, drawing, target=None):
            return _Refusal()

    monkeypatch.setattr(drawing_buckets, 'load_drawing_verbs', lambda: [_Verb()])
    window._file_path = Path('probe.kendraw')
    window._update_drawing_target()
    action = window._drawing_verb_actions['revise']
    shown = _shown_tip(action)
    assert shown.startswith(
        'The revision text comes from the caller. Choose Description.')
    assert '<revision>' in shown
    assert shown.index('Choose Description.') < shown.index('Pass description')


@pytest.mark.xdist_group('real_display_focus')
def test_instance_face_and_size_use_choice_combos(window, monkeypatch):
    """Instance, face, and size are combo boxes filled from ``.choices``."""
    from PyQt6.QtWidgets import QInputDialog

    from kenforma.ui.drawing_context import _default_ask_values

    seen = []

    def get_item(parent, title, label, items, current=0, editable=True, *args):
        seen.append(('combo', label, tuple(items)))
        return items[0], True

    def get_text(parent, title, label, *args):
        seen.append(('text', label))
        return '1:2', True

    monkeypatch.setattr(QInputDialog, 'getItem', staticmethod(get_item))
    monkeypatch.setattr(QInputDialog, 'getText', staticmethod(get_text))

    class _Field:
        def __init__(self, name, label, choices=None):
            self.name = name
            self.label = label
            self.choices = choices

    def instances(drawing, chosen):
        return ('wing_0', 'hull')

    def faces(drawing, chosen):
        assert chosen.get('instance') == 'wing_0'
        return ('WingRoot', 'Panel.top')

    def sizes(drawing, chosen):
        return ('A', 'B', 'A4')

    fields = (
        _Field('instance', 'Instance', instances),
        _Field('face', 'Face', faces),
        _Field('size', 'Size', sizes),
        _Field('scale', 'Scale'),
    )

    class _Verb:
        label = 'Balloon'
        caller_fields = fields

    values = _default_ask_values(window, _Verb(), fields)
    assert seen == [
        ('combo', 'Instance', ('wing_0', 'hull')),
        ('combo', 'Face', ('WingRoot', 'Panel.top')),
        ('combo', 'Size', ('A', 'B', 'A4')),
        ('text', 'Scale'),
    ]
    assert values == {
        'instance': 'wing_0',
        'face': 'WingRoot',
        'size': 'A',
        'scale': '1:2',
    }


@pytest.mark.xdist_group('real_display_focus')
def test_break_direction_uses_a_choice_combo(window, monkeypatch):
    """Break direction is a combo, not a typed x/y letter."""
    from PyQt6.QtWidgets import QInputDialog

    from kenforma.drawing.commands import drawing_verbs
    from kenforma.ui.drawing_context import _default_ask_values

    seen = []

    def get_item(parent, title, label, items, current=0, editable=True, *args):
        seen.append(('combo', label, tuple(items)))
        return items[0], True

    def get_text(parent, title, label, *args):
        seen.append(('text', label))
        return '2', True

    monkeypatch.setattr(QInputDialog, 'getItem', staticmethod(get_item))
    monkeypatch.setattr(QInputDialog, 'getText', staticmethod(get_text))

    verb = next(row for row in drawing_verbs() if row.id == 'break_view')
    values = _default_ask_values(window, verb, verb.caller_fields)
    assert seen[0] == (
        'combo', 'Break', ('Vertical break', 'Horizontal break'))
    assert seen[1:] == [('text', 'Start (mm)'), ('text', 'End (mm)')]
    assert values == {
        'direction': 'Vertical break',
        'start': '2',
        'end': '2',
    }


@pytest.mark.xdist_group('real_display_focus')
def test_empty_availability_map_reenables_the_strip(window):
    panel = DrawingPreviewPanel()
    try:
        panel._select_group('annotate')
        button = panel._extra_buttons['dimension']
        button.setEnabled(False)
        button.setToolTip('refused')
        panel.set_availability({})
        assert button.isEnabled() is True
        assert button.toolTip() == ''
    finally:
        panel.close()


@pytest.mark.xdist_group('real_display_focus')
def test_preview_drawing_hit_refreshes_availability(window):
    """Assigning ``preview._drawing_hit`` greys like ``window._drawing_hit``.

    The panel attribute used to be plain, so the assignment stored the
    hit and left the strip alone. The test does not assign the window
    property and does not run the file.
    """
    from kenforma.ui.drawing_context import SheetFeatureHit

    runs = []
    window._run_now = lambda: runs.append('run')
    panel = DrawingPreviewPanel()
    try:
        window._viewport._drawing_panel = panel
        window._file_path = Path('probe.kendraw')
        window._update_drawing_target()
        datum = window._drawing_verb_actions['datum_symbol']
        assert window._drawing_hit is None
        assert datum.isEnabled() is False

        panel._drawing_hit = SheetFeatureHit('face', face_id='wing.top')
        assert panel._drawing_hit.face_id == 'wing.top'
        assert window._drawing_hit is None
        assert datum.isEnabled() is True
        assert runs == []

        panel._drawing_hit = None
        assert datum.isEnabled() is False
        assert window._drawing_hit is None
        assert runs == []
    finally:
        panel.close()


@pytest.mark.xdist_group('real_display_focus')
def test_context_menu_drops_the_click_when_it_closes(window, monkeypatch):
    """The sheet hit enables a verb while the ring is open, then drops it.

    ``available`` accepts only that click. After the menu closes the
    position is cleared and the verb is grey again. The file is not run.
    """
    from PyQt6.QtCore import QPointF

    from kenforma.ui import drawing_buckets
    from kenforma.ui.view_drag import ViewBox

    class _Refusal:
        message = 'This verb needs the sheet hit.'
        hint = ''

        def __str__(self):
            return self.message

    class _Verb:
        id = 'note'
        label = 'Note'
        bucket = 'annotate'
        tier = 'primary'
        kind = 'edit'

        def available(self, drawing, target=None):
            if target is None:
                return _Refusal()
            return True

        def emit(self, source, target=None, **options):
            raise AssertionError('the ring test does not emit')

    monkeypatch.setenv('KENFORMA_RADIAL_MENU', '0')
    monkeypatch.setattr(drawing_buckets, 'load_drawing_verbs', lambda: [_Verb()])
    runs = []
    window._run_now = lambda: runs.append('run')
    panel = DrawingPreviewPanel()
    try:
        window._viewport._drawing_panel = panel
        window._file_path = Path('probe.kendraw')
        window._update_drawing_target()
        view = panel._view
        view._item = object()
        view._item_size = (100.0, 100.0)
        view._sheet_size_mm = (100.0, 100.0)
        view._boxes = [ViewBox(0, 'front', 0.0, 0.0, 100.0, 100.0)]
        view._dimensions = []
        view._context_scene_pos = QPointF(50.0, 50.0)
        note = window._drawing_verb_actions['note']
        assert note.isEnabled() is False

        open_enabled = []

        def _open_ring(global_pos):
            open_enabled.append(note.isEnabled())

        panel._open_ring = _open_ring
        panel._on_menu_requested(None)
        assert open_enabled == [True]
        assert view._context_scene_pos is None
        assert note.isEnabled() is False
        assert _shown_tip(note) == 'This verb needs the sheet hit.'
        assert runs == []
    finally:
        panel.close()


_EXAMPLES = Path(__file__).resolve().parents[1] / 'examples'
_BOLT_STACK_FILES = (
    'bolt_stack.kenforma', 'mount_plate.kenforma', 'bolt.kenforma',
)

#: View-menu rows the drawing cut must not steal from an assembly.
#: ``hidden_on_drawing`` is the hide tier (Mate distances, Presentation
#: PMI). Named Faces is a layout overflow verb: the View menu goes away
#: with the drawing, and the row itself comes back on leave.
_VIEW_RESTORE = (
    ('Mate distances', 'Ctrl+Shift+4', '_mate_distance_action', True),
    ('Presentation PMI', 'Ctrl+Shift+3', '_presentation_action', True),
    ('Named Faces', 'Ctrl+Shift+F', '_named_faces_action', False),
)


def _top_menu(win, label):
    for action in win.menuBar().actions():
        menu = action.menu()
        if menu is not None and menu_label(action) == label:
            return action, menu
    raise AssertionError(f'{label} menu missing')


def _view_row(win, label):
    """The View-menu action with this mnemonic-free label."""
    owner, menu = _top_menu(win, 'View')
    walked = [
        action for action, _group in walk_menu(menu.actions())
        if menu_label(action) == label
    ]
    direct = [
        action for action in menu.actions()
        if not action.isSeparator() and menu_label(action) == label
    ]
    assert direct, (
        f'{label} is not a View menu row: '
        f'{[menu_label(a) for a in menu.actions()]}'
    )
    assert walked == direct
    assert len(direct) == 1
    return owner, direct[0]


def _overlay_shown(win, label) -> bool:
    if label == 'Mate distances':
        return bool(win._viewport.mate_distance_visible())
    if label == 'Presentation PMI':
        return bool(win._viewport.presentation_visible())
    if label == 'Named Faces':
        return bool(win._named_face_dock.isVisible())
    raise AssertionError(label)


def _tap_shortcut(win, action) -> None:
    """Press the chord bound on ``action``."""
    sequence = action.shortcut()
    assert sequence.count() == 1, sequence.toString()
    combo = sequence[0]
    win.show()
    win.activateWindow()
    QTest.qWait(50)
    QTest.keyClick(win, combo.key(), combo.keyboardModifiers())
    QApplication.processEvents()


def _assert_view_row_live(win, label, shortcut, attr):
    owner, action = _view_row(win, label)
    assert owner.isVisible(), 'View menu hidden'
    assert owner.isEnabled()
    assert action is getattr(win, attr)
    assert action.isVisible(), label
    assert action.isEnabled(), label
    assert action.shortcut().toString() == shortcut
    assert action.isCheckable()
    assert _overlay_shown(win, label) is action.isChecked()
    before = action.isChecked()
    _tap_shortcut(win, action)
    assert action.isChecked() is not before, f'{shortcut} did not toggle {label}'
    assert _overlay_shown(win, label) is action.isChecked()
    _tap_shortcut(win, action)
    assert action.isChecked() is before
    assert _overlay_shown(win, label) is before


def _copy_bolt_stack(tmp_path) -> Path:
    for name in _BOLT_STACK_FILES:
        shutil.copy(_EXAMPLES / name, tmp_path / name)
    return tmp_path / 'bolt_stack.kenforma'


@pytest.mark.xdist_group('real_display_focus')
def test_assembly_view_keeps_mate_distances(window, tmp_path):
    """Hide Mate distances only while a drawing is the open document.

    On the assembly tab the View menu still has Mate distances, enabled,
    and Ctrl+Shift+4 toggles the overlay. Leaving the drawing puts that
    row back, and Presentation PMI and Named Faces with it.
    """
    assembly = _copy_bolt_stack(tmp_path)
    window.show()
    window._load_file(assembly)
    assert window._ui_context() == 'assembly', (
        window._statusbar._msg_label.text()
    )
    tabs = window._viewport._tabs
    current = tabs.tabText(tabs.currentIndex())
    assert current == '3D' or current.startswith('Assembly:'), current
    assert window._viewport.drawing_tab_active() is False

    for label, shortcut, attr, _hidden in _VIEW_RESTORE:
        _assert_view_row_live(window, label, shortcut, attr)

    drawing = tmp_path / 'sheet.kendraw'
    drawing.write_text(_KENDRAW_SOURCE, encoding='utf-8')
    window._load_file(drawing)
    assert window._ui_context() == 'drawing'
    view_owner, _view = _top_menu(window, 'View')
    assert not view_owner.isVisible()
    for label, shortcut, attr, hidden in _VIEW_RESTORE:
        action = getattr(window, attr)
        assert action.shortcut().toString() == shortcut
        if not hidden:
            continue
        assert not action.isVisible(), label
        assert not action.isEnabled(), label
        checked = action.isChecked()
        _tap_shortcut(window, action)
        assert action.isChecked() is checked, (
            f'{shortcut} toggled {label} while a drawing was open'
        )

    window._load_file(assembly)
    assert window._ui_context() == 'assembly', (
        window._statusbar._msg_label.text()
    )
    tabs = window._viewport._tabs
    current = tabs.tabText(tabs.currentIndex())
    assert current == '3D' or current.startswith('Assembly:'), current
    assert window._viewport.drawing_tab_active() is False
    view_owner, _view = _top_menu(window, 'View')
    assert view_owner.isVisible()
    for label, shortcut, attr, _hidden in _VIEW_RESTORE:
        _assert_view_row_live(window, label, shortcut, attr)
