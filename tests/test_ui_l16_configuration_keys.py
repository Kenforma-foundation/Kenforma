"""
Batch L16 #5 — Configurations dock F2 / Delete, menu tooltips, caption.

Follow-up to #3936. F2 and Delete are WidgetShortcut on the tree.
``live_context_menu`` paints tooltips. The copied-from caption is
weight 600, wraps to heightForWidth, and elides an unbreakable
identifier. Kernel copy is unchanged.
"""

from __future__ import annotations

import os

import pytest

from kenforma.part.configuration import (
    CONFIGURATION_ACTIVE_LOCKED,
    CONFIGURATION_DEFAULT_LOCKED,
    DEFAULT_CONFIGURATION_NAME,
)
from kenforma.runner import KenformaRunner
from kenforma.ui.configuration_emit import (
    RENAME_DEFAULT,
    apply_remove,
)
from kenforma.ui.picking import Refusal

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')


_BODY = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='boss_profile')
def boss_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(boss_profile, depth=10.0 * mm, name='Boss')
part.fillet(part.named_face('Boss.top'), radius=1.0 * mm, name='Fillet1')
"""

_HOST = _BODY + """\
part.add_configuration('Thin')
part.set_override('Thin', 'Boss', 'depth', 2 * mm)
part.configure('Thin', suppress=['Fillet1'])
part.set_active_configuration('Thin')
"""

_HOST_RENAMED = _BODY + """\
part.add_configuration('Slim')
part.set_override('Slim', 'Boss', 'depth', 2 * mm)
part.configure('Slim', suppress=['Fillet1'])
part.set_active_configuration('Slim')
"""

_HOST_DEFAULT_ACTIVE = _HOST + "part.set_active_configuration('Default')\n"

_HOST_REMOVED = _BODY + "part.set_active_configuration('Default')\n"

_COPIED = _BODY + """\
part.add_configuration('Thin')
part.add_configuration('Wide', copy_from='Thin')
"""

_FOUR_LONG = (
    'SecondLongDependentConfigurationAlpha',
    'SecondLongDependentConfigurationBravo',
    'SecondLongDependentConfigurationCharlie',
    'SecondLongDependentConfigurationDelta',
)

_COPIED_FOUR = _BODY + (
    "part.add_configuration('Thin')\n"
    + ''.join(
        f"part.add_configuration('{name}', copy_from='Thin')\n"
        for name in _FOUR_LONG
    )
)


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


from ._qt import require_qt                                  # noqa: E402

require_qt()

from PyQt6.QtCore import QEvent, Qt                          # noqa: E402
from PyQt6.QtGui import QFont, QKeySequence, QPalette, QShortcut  # noqa: E402
from PyQt6.QtTest import QTest                               # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.part import Material, Part                     # noqa: E402
from kenforma.ui.configuration_panel import (                # noqa: E402
    DELETE_LABEL,
    RENAME_LABEL,
    STATUS_DELETE,
    ConfigurationPanel,
)
from kenforma.ui.theme import (                              # noqa: E402
    PALETTE_A,
    PALETTE_B,
    current_theme,
    set_current_theme,
)
from kenforma.units import UnitSystem, degree, mm            # noqa: E402

SHOT_PREFIX = '/tmp/l16_05_config_keys'


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = ConfigurationPanel()
    yield p
    p.close()
    p.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


def _cube():
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='config_block',
        material=Material.aluminum(),
    )
    zero = 0.0 * mm
    side = 10.0 * mm

    @part.sketch(part.XY_plane, name='pad_profile')
    def pad_profile(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
    part.add_configuration('Thin')
    return part


def _bind_source_run(panel, held):
    def apply_edit(edit):
        held['apply_calls'].append(edit)
        held['undo'].append(held['text'])
        held['text'] = edit.text
        held['writes'] = held.get('writes', 0) + 1
        part = _run(edit.text)
        held['part'] = part
        panel.load(part)
        return True

    panel.bind_source(lambda: held['text'])
    panel.bind_apply(apply_edit)
    return apply_edit


def _show(panel, width=280, height=360) -> None:
    panel.setFixedWidth(width)
    panel.resize(width, height)
    panel.show()
    panel.raise_()
    QApplication.processEvents()
    panel._sync_action_layout(force=True)
    QApplication.processEvents()


def _undo_source(panel, held) -> bool:
    stack = held.get('undo') or []
    if not stack:
        return False
    prev = stack.pop()
    part = _run(prev)
    held['text'] = prev
    held['part'] = part
    panel.load(part)
    return True


def _focus_tree(panel) -> None:
    host = panel.window()
    if host is not None:
        host.show()
        host.raise_()
        host.activateWindow()
        QApplication.setActiveWindow(host)
    panel.show()
    panel.raise_()
    panel._tree.setFocus(Qt.FocusReason.ShortcutFocusReason)
    QApplication.processEvents()
    focused = QApplication.focusWidget()
    assert focused is panel._tree or focused is panel._tree.viewport()


def _press_tree_key(panel, key) -> None:
    _focus_tree(panel)
    QTest.keyClick(panel._tree, key)
    QApplication.processEvents()


def _tree_shortcuts(panel):
    return panel._tree.findChildren(QShortcut)


def _is_delete_key(shortcut) -> bool:
    key = shortcut.key()
    return key == QKeySequence(Qt.Key.Key_Delete) or key == QKeySequence(
        Qt.Key.Key_Backspace)


def test_f2_on_thin_renames_like_menu_path(panel):
    held = {
        'text': _HOST,
        'apply_calls': [],
        'undo': [],
        'writes': 0,
        'part': _run(_HOST),
    }
    _bind_source_run(panel, held)
    panel.load(held['part'])
    _show(panel)
    assert panel.select_row('Thin') is True
    _press_tree_key(panel, Qt.Key.Key_F2)
    assert panel._name_edit.isVisible() is True
    assert panel._name_edit.text() == 'Thin'
    assert panel._name_edit.selectedText() == 'Thin'
    QTest.keyClicks(panel._name_edit, 'Slim')
    QTest.keyClick(panel._name_edit, Qt.Key.Key_Return)
    QApplication.processEvents()
    assert held['writes'] == 1
    assert len(held['apply_calls']) == 1
    assert held['text'] == _HOST_RENAMED
    assert 'Slim' in panel.row_names()
    assert 'Thin' not in panel.row_names()


def test_delete_on_non_active_one_write_and_undo(panel):
    held = {
        'text': _HOST_DEFAULT_ACTIVE,
        'apply_calls': [],
        'undo': [],
        'writes': 0,
        'part': _run(_HOST_DEFAULT_ACTIVE),
    }
    _bind_source_run(panel, held)
    panel.load(held['part'])
    _show(panel)
    seen = []
    panel.status_message.connect(seen.append)
    before = held['text']
    assert panel.select_row('Thin') is True
    _press_tree_key(panel, Qt.Key.Key_Delete)
    assert held['writes'] == 1
    assert held['text'] == _HOST_REMOVED
    assert 'Thin' not in panel.row_names()
    assert seen[-1] == STATUS_DELETE.format(name='Thin')
    assert seen[-1] == (
        'Deleted configuration Thin. Undo (Ctrl+Z) restores it.'
    )
    assert _undo_source(panel, held) is True
    assert held['text'] == before == _HOST_DEFAULT_ACTIVE
    assert held['text'].encode() == before.encode()
    assert 'Thin' in panel.row_names()


def test_delete_and_f2_disabled_show_status_tips(panel):
    held = {
        'text': _HOST,
        'apply_calls': [],
        'undo': [],
        'writes': 0,
        'part': _run(_HOST),
    }
    _bind_source_run(panel, held)
    panel.load(held['part'])
    _show(panel)
    seen = []
    panel.status_message.connect(seen.append)
    before = held['text']

    assert panel.select_row(DEFAULT_CONFIGURATION_NAME) is True
    _press_tree_key(panel, Qt.Key.Key_Delete)
    assert held['writes'] == 0
    assert held['text'] == before
    assert seen[-1] == CONFIGURATION_DEFAULT_LOCKED
    assert seen[-1] == "The 'Default' configuration cannot be removed."

    _press_tree_key(panel, Qt.Key.Key_F2)
    assert panel._renaming is False
    assert panel._name_edit.isHidden()
    assert held['text'] == before
    assert seen[-1] == RENAME_DEFAULT
    assert seen[-1] == (
        "The 'Default' configuration cannot be renamed. Add… a copy instead."
    )

    assert panel.select_row('Thin') is True
    _press_tree_key(panel, Qt.Key.Key_Delete)
    assert held['writes'] == 0
    assert held['text'] == before
    assert seen[-1] == CONFIGURATION_ACTIVE_LOCKED.format(name='Thin')
    assert seen[-1] == (
        "Cannot remove the active configuration 'Thin'; "
        'activate another first.'
    )
    default_live = panel.live_context_menu(
        panel.row_item(DEFAULT_CONFIGURATION_NAME))
    by_text = {act.text(): act for act in default_live.actions()}
    assert by_text[DELETE_LABEL].statusTip() == CONFIGURATION_DEFAULT_LOCKED
    assert by_text[RENAME_LABEL].statusTip() == RENAME_DEFAULT
    thin_live = panel.live_context_menu(panel.row_item('Thin'))
    by_text = {act.text(): act for act in thin_live.actions()}
    assert by_text[DELETE_LABEL].statusTip() == (
        CONFIGURATION_ACTIVE_LOCKED.format(name='Thin'))


def test_live_context_menu_tooltips_visible(panel):
    part = _cube()
    panel.load(part)
    thin = panel.row_item('Thin')
    assert thin is not None
    menu = panel.live_context_menu(thin)
    assert menu.toolTipsVisible() is True


def test_caption_weight_wrap_elide_four_dependents(panel):
    held = {
        'text': _COPIED_FOUR,
        'apply_calls': [],
        'undo': [],
        'writes': 0,
        'part': _run(_COPIED_FOUR),
    }
    _bind_source_run(panel, held)
    panel.load(held['part'])
    _show(panel, width=220, height=420)
    assert panel._caption.font().weight() == 600
    font = QFont(panel._caption.font())
    font.setPointSize(14)
    panel._caption.setFont(font)
    QApplication.processEvents()
    refused = apply_remove(_COPIED_FOUR, 'Thin')
    assert isinstance(refused, Refusal)
    full = str(refused)
    assert panel.delete_configuration('Thin') is False
    assert held['writes'] == 0
    QApplication.processEvents()
    panel._fit_caption()
    QApplication.processEvents()
    caption = panel._caption
    assert caption.font().weight() == 600
    assert caption.font().weight() == QFont.Weight.DemiBold
    assert caption.width() == 220
    assert caption.height() == caption.heightForWidth(220)
    shown = caption.text()
    tip = caption.toolTip()
    assert tip == full
    for name in _FOUR_LONG:
        assert name in shown or name in tip
    assert '…' in shown or '...' in shown
    two = {
        'text': _COPIED,
        'apply_calls': [],
        'undo': [],
        'writes': 0,
        'part': _run(_COPIED),
    }
    _bind_source_run(panel, two)
    panel.load(two['part'])
    _show(panel, width=220, height=360)
    small = QFont(panel._caption.font())
    small.setPixelSize(13)
    small.setWeight(QFont.Weight.DemiBold)
    panel._caption.setFont(small)
    QApplication.processEvents()
    two_refused = apply_remove(_COPIED, 'Thin')
    assert isinstance(two_refused, Refusal)
    assert panel.delete_configuration('Thin') is False
    QApplication.processEvents()
    panel._fit_caption()
    QApplication.processEvents()
    assert 'Wide' in panel._caption.text()
    assert panel._caption.toolTip() == str(two_refused)


def test_caption_height_shrinks_after_long_refusal(panel):
    held = {
        'text': _COPIED_FOUR,
        'apply_calls': [],
        'undo': [],
        'writes': 0,
        'part': _run(_COPIED_FOUR),
    }
    _bind_source_run(panel, held)
    panel.load(held['part'])
    _show(panel, width=220, height=360)
    caption = panel._caption
    short = str(apply_remove(_COPIED, 'Thin'))
    long_text = str(apply_remove(_COPIED_FOUR, 'Thin'))
    panel._show_caption(short)
    QApplication.processEvents()
    short_h = caption.minimumHeight()
    short_panel_h = panel.minimumSizeHint().height()
    assert short_h > 0
    assert short_panel_h > 0
    assert panel.delete_configuration('Thin') is False
    QApplication.processEvents()
    long_h = caption.minimumHeight()
    long_panel_h = panel.minimumSizeHint().height()
    assert caption.toolTip() == long_text
    assert long_h > short_h
    assert long_panel_h > short_panel_h
    panel._show_caption(short)
    QApplication.processEvents()
    assert caption.minimumHeight() == short_h
    assert panel.minimumSizeHint().height() == short_panel_h
    panel._show_caption(long_text)
    QApplication.processEvents()
    assert caption.minimumHeight() == long_h
    panel.setFixedWidth(400)
    panel.resize(400, 360)
    QApplication.processEvents()
    widened_h = caption.minimumHeight()
    assert widened_h < long_h
    panel._hide_caption()
    panel._show_caption(long_text)
    QApplication.processEvents()
    assert caption.minimumHeight() == widened_h
    panel.setFixedWidth(220)
    panel.resize(220, 360)
    QApplication.processEvents()
    assert caption.minimumHeight() == long_h
    panel.setFixedWidth(400)
    panel.resize(400, 360)
    QApplication.processEvents()
    assert caption.minimumHeight() == widened_h


def _shot(widget, name: str) -> str:
    widget.show()
    widget.raise_()
    QApplication.processEvents()
    path = f'{SHOT_PREFIX}_{name}.png'
    grabbed = widget.grab()
    assert not grabbed.isNull(), name
    assert grabbed.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 100
    return path


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('theme', [PALETTE_A, PALETTE_B])
def test_caption_and_f2_shots_no_leak(qapp, theme):
    app = qapp
    app.setPalette(app.style().standardPalette())
    app.processEvents()
    previous_sheet = app.styleSheet()
    previous_palette = QPalette(app.palette())
    previous_theme = current_theme()
    extra = None
    shots = []
    try:
        set_current_theme(theme, settings=None)
        extra = ConfigurationPanel()
        held = {
            'text': _COPIED_FOUR,
            'apply_calls': [],
            'undo': [],
            'writes': 0,
            'part': _run(_COPIED_FOUR),
        }
        _bind_source_run(extra, held)
        extra.load(held['part'])
        extra.show()
        extra.resize(220, 420)
        extra.setFixedWidth(220)
        QApplication.processEvents()
        font = QFont(extra._caption.font())
        font.setPointSize(14)
        extra._caption.setFont(font)
        extra.delete_configuration('Thin')
        extra._fit_caption()
        QApplication.processEvents()
        tag = 'a' if theme is PALETTE_A else 'b'
        shots.append(_shot(extra, f'caption-four-{tag}'))
        extra.load(_cube())
        extra.begin_rename('Thin')
        QApplication.processEvents()
        shots.append(_shot(extra, f'rename-f2-{tag}'))
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        app.processEvents()
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme
    finally:
        if extra is not None:
            extra.close()
            extra.deleteLater()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
    assert len(shots) == 2


def _open_real_window(tmp_path, monkeypatch, source):
    """KenformaMainWindow, unstubbed load_part, real runner. No buffer stub."""
    from tests._qt import require_editor_qt
    require_editor_qt(allow_module_level=False)
    from PyQt6.QtCore import QSettings
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.viewport import KenformaViewport
    from tests._ui_window import without_gl

    settings_file = tmp_path / 'l16-config-keys-real-window.ini'

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    with without_gl():
        window = KenformaMainWindow()
    window._refresh_overlay_lines = lambda: None
    window._refresh_sketch_on_plane_actions = lambda: None
    window._render_drawing_preview = lambda *a, **k: None
    viewport = window._viewport
    viewport.load_part = KenformaViewport.load_part.__get__(
        viewport, KenformaViewport)
    viewport.note_dof_stroke = lambda: None
    viewport.note_dof_constraint = lambda: None
    window._auto_run_cb.setChecked(False)
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    window._editor.setText(source)
    window._last_part = result.part
    window._dirty = False
    window._update_title()
    panel = window._configuration_panel
    panel.load(result.part)
    dock = getattr(window, '_configuration_dock', None)
    if dock is not None:
        dock.setVisible(True)
        dock.raise_()
        dock.show()
    window.show()
    window.raise_()
    window.activateWindow()
    QApplication.setActiveWindow(window)
    QApplication.processEvents()
    return window, panel, result.part, window._editor.text()


def _park_editor_at_end(editor) -> None:
    line = max(int(editor.lines()) - 1, 0)
    editor.setCursorPosition(line, editor.lineLength(line))
    editor.setFocus(Qt.FocusReason.OtherFocusReason)
    QApplication.processEvents()


@pytest.mark.xdist_group('app_chrome')
def test_real_window_f2_enter_and_delete_undo(qapp, tmp_path, monkeypatch):
    from kenforma.ui.viewport import KenformaViewport
    from tests._ui_window import closing

    window, panel, _part, before = _open_real_window(
        tmp_path, monkeypatch, _HOST)
    try:
        assert window._viewport.load_part.__func__ is KenformaViewport.load_part
        assert panel.select_row('Thin') is True
        assert panel.row_names() == (DEFAULT_CONFIGURATION_NAME, 'Thin')
        _press_tree_key(panel, Qt.Key.Key_F2)
        assert panel._name_edit.isVisible() is True
        assert panel._name_edit.text() == 'Thin'
        assert panel._name_edit.selectedText() == 'Thin'
        QTest.keyClicks(panel._name_edit, 'Slim')
        QTest.keyClick(panel._name_edit, Qt.Key.Key_Return)
        QApplication.processEvents()
        text = window._editor.text()
        assert text == _HOST_RENAMED
        assert text.count("add_configuration('Slim')") == 1
        assert text.count("add_configuration('Thin')") == 0
        assert panel.row_names() == (DEFAULT_CONFIGURATION_NAME, 'Slim')
        _focus_tree(panel)
        QTest.keyClick(panel._tree, Qt.Key.Key_Z,
                       Qt.KeyboardModifier.ControlModifier)
        QApplication.processEvents()
        assert window._editor.text() == before
        assert window._editor.text().encode() == before.encode()
        assert panel.row_names() == (DEFAULT_CONFIGURATION_NAME, 'Thin')
    finally:
        closing(window, destroy=True)

    window, panel, _part, before = _open_real_window(
        tmp_path, monkeypatch, _HOST_DEFAULT_ACTIVE)
    try:
        assert panel.select_row('Thin') is True
        assert panel.row_names() == (DEFAULT_CONFIGURATION_NAME, 'Thin')
        _press_tree_key(panel, Qt.Key.Key_Delete)
        QApplication.processEvents()
        assert window._editor.text() == _HOST_REMOVED
        assert panel.row_names() == (DEFAULT_CONFIGURATION_NAME,)
        assert window._statusbar._msg_label.text() == (
            'Deleted configuration Thin. Undo (Ctrl+Z) restores it.')
        _focus_tree(panel)
        QTest.keyClick(panel._tree, Qt.Key.Key_Z,
                       Qt.KeyboardModifier.ControlModifier)
        QApplication.processEvents()
        assert window._editor.text() == before
        assert window._editor.text().encode() == before.encode()
        assert panel.row_names() == (DEFAULT_CONFIGURATION_NAME, 'Thin')
    finally:
        closing(window, destroy=True)


@pytest.mark.xdist_group('app_chrome')
def test_editor_focus_delete_does_not_remove_configuration(
        qapp, tmp_path, monkeypatch):
    from tests._ui_window import closing

    window, panel, _part, before = _open_real_window(
        tmp_path, monkeypatch, _HOST_DEFAULT_ACTIVE)
    try:
        rows = panel.row_names()
        assert panel.select_row('Thin') is True
        _park_editor_at_end(window._editor)
        QTest.keyClick(window, Qt.Key.Key_Delete)
        QApplication.processEvents()
        QTest.keyClick(window._editor, Qt.Key.Key_Delete)
        QApplication.processEvents()
        assert window._editor.text() == before
        assert window._editor.text().encode() == before.encode()
        assert panel.row_names() == rows
        assert 'Thin' in panel.row_names()
        shortcuts = _tree_shortcuts(panel)
        assert any(
            sc.context() == Qt.ShortcutContext.WidgetShortcut
            for sc in shortcuts)
        assert any(_is_delete_key(sc) for sc in shortcuts)
    finally:
        closing(window, destroy=True)


@pytest.mark.xdist_group('app_chrome')
def test_mutation_evidence_shortcut_tooltip_weight(
        qapp, tmp_path, monkeypatch, panel):
    from tests._ui_window import closing

    counts = {'context': 0, 'tooltips': 0, 'weight': 0}

    window, live, _part, before = _open_real_window(
        tmp_path, monkeypatch, _HOST_DEFAULT_ACTIVE)
    try:
        rows = live.row_names()
        assert live.select_row('Thin') is True
        delete_shortcuts = [
            sc for sc in _tree_shortcuts(live) if _is_delete_key(sc)]
        assert delete_shortcuts
        originals = [sc.context() for sc in delete_shortcuts]
        for sc in delete_shortcuts:
            sc.setContext(Qt.ShortcutContext.ApplicationShortcut)
        try:
            _park_editor_at_end(window._editor)
            QTest.keyClick(window, Qt.Key.Key_Delete)
            QApplication.processEvents()
            try:
                assert window._editor.text() == before
                assert live.row_names() == rows
            except AssertionError:
                counts['context'] += 1
            else:
                raise AssertionError(
                    'editor-focus pin must fail under ApplicationShortcut')
        finally:
            for sc, ctx in zip(delete_shortcuts, originals):
                sc.setContext(ctx)
        if window._editor.text() != before:
            window._undo()
        assert window._editor.text() == before
        assert live.select_row('Thin') is True
        _park_editor_at_end(window._editor)
        QTest.keyClick(window, Qt.Key.Key_Delete)
        QApplication.processEvents()
        QTest.keyClick(window._editor, Qt.Key.Key_Delete)
        QApplication.processEvents()
        assert window._editor.text() == before
        assert live.row_names() == rows
    finally:
        closing(window, destroy=True)

    part = _cube()
    panel.load(part)
    thin = panel.row_item('Thin')
    original_live = ConfigurationPanel.live_context_menu

    def dropped(self, item=None):
        menu = original_live(self, item)
        menu.setToolTipsVisible(False)
        return menu

    ConfigurationPanel.live_context_menu = dropped
    try:
        try:
            assert panel.live_context_menu(thin).toolTipsVisible() is True
        except AssertionError:
            counts['tooltips'] += 1
        else:
            raise AssertionError(
                'toolTipsVisible pin must fail when the call is dropped')
    finally:
        ConfigurationPanel.live_context_menu = original_live
    assert panel.live_context_menu(thin).toolTipsVisible() is True

    font = QFont(panel._caption.font())
    saved_weight = font.weight()
    font.setWeight(QFont.Weight.Normal)
    panel._caption.setFont(font)
    try:
        try:
            assert panel._caption.font().weight() == 600
        except AssertionError:
            counts['weight'] += 1
        else:
            raise AssertionError('weight pin must fail at 400')
    finally:
        font.setWeight(saved_weight)
        panel._caption.setFont(font)
    assert panel._caption.font().weight() == 600
    assert panel._caption.font().weight() == QFont.Weight.DemiBold

    assert counts == {'context': 1, 'tooltips': 1, 'weight': 1}


def test_shortcuts_are_widget_shortcut_on_tree(panel):
    shortcuts = _tree_shortcuts(panel)
    keys = {sc.key().toString() for sc in shortcuts}
    assert 'F2' in keys
    assert any(_is_delete_key(sc) for sc in shortcuts)
    assert all(
        sc.context() == Qt.ShortcutContext.WidgetShortcut
        for sc in shortcuts)
    assert all(sc.parent() is panel._tree for sc in shortcuts)
