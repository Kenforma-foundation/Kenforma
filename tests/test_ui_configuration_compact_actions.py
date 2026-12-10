"""
tests/test_ui_configuration_compact_actions.py
==============================================
Offscreen geometry for the Configuration dock action bar.

``configuration_panel.py`` supports a 220 px minimum. Add…, Design
Table…, and the ⋯ overflow must keep their full captions (and a
usable inline name field) at that width. This file is the compact
layout slice: QStyle content rectangles, resize across the compact
threshold, and existing Add / Design Table / overflow routes. It
does not author a second transaction.
"""

from __future__ import annotations

import os
from unittest.mock import patch

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt                                  # noqa: E402

require_qt()

from PyQt6.QtCore import QRect, Qt, QTimer                   # noqa: E402
from PyQt6.QtGui import QFont                                # noqa: E402
from PyQt6.QtTest import QSignalSpy, QTest                   # noqa: E402
from PyQt6.QtWidgets import (                                # noqa: E402
    QApplication, QStyle, QStyleOptionButton, QStyleOptionToolButton,
    QToolButton,
)

from kenforma.assembly import Assembly                       # noqa: E402
from kenforma.part import Material, Part                     # noqa: E402
from kenforma.part.configuration import (                    # noqa: E402
    DEFAULT_CONFIGURATION_NAME,
)
from kenforma.ui.configuration_emit import (                 # noqa: E402
    suggested_copy_name,
)
from kenforma.ui.configuration_panel import (                # noqa: E402
    DESIGN_TABLE_ASSEMBLY_TIP,
    DESIGN_TABLE_TIP,
    ConfigurationPanel,
)
from kenforma.ui.design_table_dialog import DesignTableDialog  # noqa: E402
from kenforma.ui.product_properties import (                 # noqa: E402
    NOT_A_PART,
    UNBOUND,
)
from kenforma.ui.product_properties_dialog import (          # noqa: E402
    ProductPropertiesDialog,
)
from kenforma.ui.theme import (                              # noqa: E402
    PALETTE_A,
    PALETTE_B,
    current_theme,
    set_current_theme,
)
from kenforma.units import UnitSystem, degree, mm            # noqa: E402

pytestmark = pytest.mark.display


COMPACT_WIDTH = 220
WIDE_WIDTH = 400
PANEL_HEIGHT = 360
SHOT_PREFIX = '/tmp/batch-i-config-compact'


_CUBE_SOURCE = """\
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

@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
"""


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _app_sheet_unchanged(qapp):
    """No test here may leave an app stylesheet for the next one.

    A leak fails the leaking test and is undone before the next test.
    """
    before = qapp.styleSheet()
    yield
    after = qapp.styleSheet()
    if after != before:
        # Put it back first, so a leak caught here fails only the test
        # that leaked it, not the next file on the worker.
        qapp.setStyleSheet(before)
        qapp.processEvents()
    assert after == before, 'test leaked an app stylesheet'


@pytest.fixture
def panel(qapp):
    # Start from no app sheet: one leaked by an earlier test on the worker
    # makes the 220 px panel lay out wide (main hw 44026484388).
    sheet = qapp.styleSheet()
    qapp.setStyleSheet('')
    p = ConfigurationPanel()
    try:
        yield p
    finally:
        p.deleteLater()
        qapp.setStyleSheet(sheet)
        qapp.processEvents()


@pytest.fixture
def inherited_sheet(qapp):
    """An app sheet left behind, as set_current_theme() installs one."""
    from kenforma.ui.app import application_stylesheet
    sheet = qapp.styleSheet()
    qapp.setStyleSheet(application_stylesheet(PALETTE_A))
    try:
        yield
    finally:
        qapp.setStyleSheet(sheet)
        qapp.processEvents()


def _cube(*, thin=True):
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
    if thin:
        part.add_configuration('Thin')
        part.configure(
            'Thin',
            overrides={'Pad': {'depth': 4.0 * mm}},
        )
    return part


def _clear_undo(target) -> None:
    stack = getattr(target, '_undo_stack', None)
    labels = getattr(target, '_undo_labels', None)
    if stack is not None:
        stack.clear()
    if labels is not None:
        labels.clear()
    redo = getattr(target, '_redo_stack', None)
    if redo is not None:
        redo.clear()
    redo_labels = getattr(target, '_redo_labels', None)
    if redo_labels is not None:
        redo_labels.clear()


def _bind_source(panel, held):
    def apply_edit(edit):
        held['apply_calls'].append(edit)
        held['undo'].append(held['text'])
        held['text'] = edit.text
        return True

    panel.bind_source(lambda: held['text'])
    panel.bind_apply(apply_edit)
    return apply_edit


def _show(panel, width=COMPACT_WIDTH, height=PANEL_HEIGHT):
    panel.setFixedWidth(width)
    panel.resize(width, height)
    panel.show()
    QApplication.processEvents()
    panel._sync_action_layout(force=True)
    QApplication.processEvents()


def _mapped(widget, ancestor) -> QRect:
    return QRect(widget.mapTo(ancestor, widget.rect().topLeft()), widget.size())


def _assert_inside(widget, panel):
    assert widget.isVisible()
    mapped = _mapped(widget, panel)
    content = panel.contentsRect()
    assert content.contains(mapped), (
        widget.objectName(), mapped, content, panel.size())
    return mapped


def _push_contents_rect(btn) -> QRect:
    opt = QStyleOptionButton()
    opt.initFrom(btn)
    opt.text = btn.text()
    opt.rect = btn.rect()
    cr = btn.style().subElementRect(
        QStyle.SubElement.SE_PushButtonContents, opt, btn)
    if cr.isNull() or cr.width() <= 0:
        cr = btn.contentsRect()
    return cr


def _tool_contents_rect(btn) -> QRect:
    opt = QStyleOptionToolButton()
    opt.initFrom(btn)
    opt.text = btn.text()
    opt.rect = btn.rect()
    opt.toolButtonStyle = Qt.ToolButtonStyle.ToolButtonTextOnly
    cr = btn.contentsRect()
    sub = getattr(QStyle.SubElement, 'SE_ToolButtonContents', None)
    if sub is not None:
        styled = btn.style().subElementRect(sub, opt, btn)
        if not styled.isNull() and styled.width() > 0:
            cr = styled
    return cr


def _assert_caption_fits(btn, *, tool=False) -> dict:
    text = btn.text()
    assert text, btn.objectName()
    advance = btn.fontMetrics().horizontalAdvance(text)
    bounds = btn.fontMetrics().boundingRect(text)
    cr = _tool_contents_rect(btn) if tool else _push_contents_rect(btn)
    assert cr.width() >= advance, (
        btn.objectName(), text, cr, advance, btn.rect())
    assert cr.height() >= bounds.height() or cr.height() >= btn.fontMetrics().height(), (
        btn.objectName(), cr, bounds, btn.fontMetrics().height())
    assert btn.width() >= advance, (btn.objectName(), btn.width(), advance)
    return {
        'name': btn.objectName(),
        'text': text,
        'advance': advance,
        'contents': (cr.x(), cr.y(), cr.width(), cr.height()),
        'widget': (btn.x(), btn.y(), btn.width(), btn.height()),
    }


def _idle_extents(panel) -> dict:
    add = _assert_inside(panel._add_btn, panel)
    table = _assert_inside(panel._table_btn, panel)
    overflow = _assert_inside(panel._overflow_btn, panel)
    evidence = {
        'add': _assert_caption_fits(panel._add_btn),
        'table': _assert_caption_fits(panel._table_btn),
        'overflow': _assert_caption_fits(panel._overflow_btn, tool=True),
        'mapped': {
            'add': (add.x(), add.y(), add.width(), add.height()),
            'table': (table.x(), table.y(), table.width(), table.height()),
            'overflow': (
                overflow.x(), overflow.y(), overflow.width(), overflow.height()),
        },
        'panel': (panel.width(), panel.height()),
        'compact': bool(panel._action_layout_state == ('idle', True)),
    }
    assert panel._add_btn.text() == 'Add\u2026'
    assert panel._table_btn.text() == 'Design Table\u2026'
    assert panel._overflow_btn.text() == '\u22ef'
    return evidence


def _shot(panel, name: str) -> str:
    panel.show()
    panel.raise_()
    QApplication.processEvents()
    path = f'{SHOT_PREFIX}-{name}.png'
    grabbed = panel.grab()
    assert not grabbed.isNull(), name
    assert grabbed.save(path), path
    assert os.path.isfile(path)
    return path


def _cross_threshold(panel):
    for width in (
        COMPACT_WIDTH, WIDE_WIDTH, COMPACT_WIDTH, 320, COMPACT_WIDTH,
        WIDE_WIDTH, COMPACT_WIDTH,
    ):
        panel.setFixedWidth(width)
        panel.resize(width, PANEL_HEIGHT)
        QApplication.processEvents()
        panel._sync_action_layout()
        QApplication.processEvents()


def test_visible_action_captions_are_literal_ellipsis(panel):
    """Independent pins — not the module constants.

    Add… and Design Table… use U+2026. Overflow is U+22EF, not U+2026.
    Mutating to 'Add...', 'Design table…', or '…' on overflow fails here.
    """
    part = _cube()
    panel.load(part)
    _show(panel, COMPACT_WIDTH)
    assert panel._add_btn.text() == 'Add\u2026'
    assert panel._table_btn.text() == 'Design Table\u2026'
    assert panel._overflow_btn.text() == '\u22ef'
    _show(panel, WIDE_WIDTH)
    assert panel._add_btn.text() == 'Add\u2026'
    assert panel._table_btn.text() == 'Design Table\u2026'
    assert panel._overflow_btn.text() == '\u22ef'


def test_captions_fit_at_220_and_wide(panel):
    """Full Add… / Design Table… / ⋯ captions stay inside 220 px."""
    part = _cube()
    panel.load(part)
    _show(panel, COMPACT_WIDTH)
    compact = _idle_extents(panel)
    assert compact['compact'] is True
    add_y = compact['mapped']['add'][1]
    table_y = compact['mapped']['table'][1]
    assert table_y > add_y
    assert panel._overflow_btn.isVisible() is True
    assert panel._overflow_btn.width() <= 48
    _show(panel, WIDE_WIDTH)
    wide = _idle_extents(panel)
    assert wide['compact'] is False
    add_y = wide['mapped']['add'][1]
    table_y = wide['mapped']['table'][1]
    assert abs(table_y - add_y) <= 2
    print('compact_extents', compact)
    print('wide_extents', wide)


def test_an_inherited_app_sheet_does_not_widen_the_220_layout(
        inherited_sheet, panel):
    part = _cube()
    panel.load(part)
    _show(panel, COMPACT_WIDTH)
    compact = _idle_extents(panel)
    assert compact['compact'] is True
    assert panel._overflow_btn.isVisible() is True


def test_resize_preserves_add_text_selection_and_widgets(panel):
    part = _cube()
    held = {'text': _CUBE_SOURCE, 'apply_calls': [], 'undo': []}
    _bind_source(panel, held)
    panel.load(part)
    _show(panel, WIDE_WIDTH)
    ids = (id(panel._add_btn), id(panel._table_btn), id(panel._overflow_btn),
           id(panel._name_edit))
    assert panel.select_row('Thin') is True
    panel.begin_add()
    typed = 'WideCopy'
    panel._name_edit.setText(typed)
    panel._name_edit.setFocus()
    QApplication.processEvents()
    assert panel._name_edit.hasFocus()
    before_source = panel.source_text()
    undo_n = len(getattr(part, '_undo_stack', []) or [])
    activated, added, status = [], [], []
    panel.activated.connect(activated.append)
    panel.added.connect(added.append)
    panel.status_message.connect(status.append)

    _cross_threshold(panel)
    QApplication.processEvents()

    assert panel._name_edit.text() == typed
    assert panel._adding is True
    assert panel._name_edit.isVisible() is True
    assert panel._add_btn.isHidden()
    assert panel._table_btn.isHidden()
    assert panel.selected_name() == 'Thin'
    assert panel._name_edit.hasFocus()
    assert panel.source_text() == before_source == _CUBE_SOURCE
    assert held['apply_calls'] == []
    assert held['undo'] == []
    assert len(getattr(part, '_undo_stack', []) or []) == undo_n
    assert activated == added == status == []
    assert (
        id(panel._add_btn), id(panel._table_btn),
        id(panel._overflow_btn), id(panel._name_edit),
    ) == ids
    name_rect = _assert_inside(panel._name_edit, panel)
    advance = panel._name_edit.fontMetrics().horizontalAdvance(typed)
    assert panel._name_edit.contentsRect().width() >= advance
    assert name_rect.width() >= 80


@pytest.mark.xdist_group('real_display_focus')
def test_escape_and_enter_keep_source_semantics_at_220(panel):
    part = _cube()
    _clear_undo(part)
    held = {'text': _CUBE_SOURCE, 'apply_calls': [], 'undo': []}
    _bind_source(panel, held)
    panel.load(part)
    _show(panel, COMPACT_WIDTH)
    panel.begin_add()
    panel._name_edit.setText('Wide')
    QTest.keyClick(panel._name_edit, Qt.Key.Key_Escape)
    QApplication.processEvents()
    assert panel.source_text() == _CUBE_SOURCE
    assert panel._name_edit.isHidden()
    assert not panel._add_btn.isHidden()
    assert held['apply_calls'] == []
    assert part.configurations == (DEFAULT_CONFIGURATION_NAME, 'Thin')

    panel.begin_add()
    assert panel._name_edit.text() == suggested_copy_name(
        DEFAULT_CONFIGURATION_NAME, part.configurations)
    panel._name_edit.setText('Wide')
    panel._name_edit.setFocus()
    QTest.keyClick(panel._name_edit, Qt.Key.Key_Return)
    QApplication.processEvents()
    assert held['apply_calls'], 'Enter should commit through bind_apply'
    assert held['apply_calls'][-1].text != _CUBE_SOURCE
    assert 'Wide' in held['text']


def test_stale_unbound_and_assembly_survive_compact_resize(panel):
    part = _cube()
    panel.load(part)
    _show(panel, WIDE_WIDTH)
    panel.mark_last_good()
    add_tip = panel._add_btn.isEnabled()
    table_tip = panel._table_btn.toolTip()
    overflow_tip = panel._overflow_btn.toolTip()
    assert panel._add_btn.isEnabled() is False
    assert panel._table_btn.isEnabled() is False
    assert panel._overflow_btn.isEnabled() is False
    _cross_threshold(panel)
    _show(panel, COMPACT_WIDTH)
    _idle_extents(panel)
    assert panel._add_btn.isEnabled() is add_tip is False
    assert panel._table_btn.isEnabled() is False
    assert panel._table_btn.toolTip() == table_tip
    assert panel._overflow_btn.toolTip() == overflow_tip
    assert panel._adding is False

    panel.bind_source(None)
    panel.bind_apply(None)
    panel.load(part)
    _show(panel, COMPACT_WIDTH)
    _idle_extents(panel)
    assert panel._overflow_btn.isEnabled() is False
    assert panel._overflow_btn.toolTip() == UNBOUND
    assert panel._table_btn.isEnabled() is True
    assert panel._table_btn.toolTip() == DESIGN_TABLE_TIP

    asm = Assembly(
        name='stack',
        units=UnitSystem(length=mm, angle=degree),
    )
    asm.add_configuration('Collapsed')
    panel.load(asm)
    _show(panel, COMPACT_WIDTH)
    _idle_extents(panel)
    assert panel._table_btn.isEnabled() is True
    assert panel._table_btn.toolTip() == DESIGN_TABLE_ASSEMBLY_TIP
    assert panel._overflow_btn.isEnabled() is False
    assert panel._overflow_btn.toolTip() == NOT_A_PART
    assert panel._add_btn.isEnabled() is True
    _cross_threshold(panel)
    assert panel._table_btn.toolTip() == DESIGN_TABLE_ASSEMBLY_TIP
    assert panel.row_names()[-1] == 'Collapsed'


@pytest.mark.xdist_group('real_display_focus')
def test_mouse_and_keyboard_dispatch_once_at_220(panel):
    part = _cube()
    held = {'text': _CUBE_SOURCE, 'apply_calls': [], 'undo': []}
    _bind_source(panel, held)
    panel.load(part)
    _show(panel, COMPACT_WIDTH)
    _idle_extents(panel)

    add_spy = QSignalSpy(panel._add_btn.clicked)
    table_spy = QSignalSpy(panel._table_btn.clicked)
    props_spy = QSignalSpy(panel._props_act.triggered)
    execs = []

    def _table_exec(self):
        execs.append('table')
        return 0

    def _props_exec(self):
        execs.append('props')
        return 0

    overflow_menu = panel.overflow_menu()
    assert overflow_menu is not None
    assert panel._overflow_btn.menu() is overflow_menu
    assert panel._overflow_btn.popupMode() == (
        QToolButton.ToolButtonPopupMode.InstantPopup)
    assert [act.text() for act in overflow_menu.actions()] == [
        'Part Properties\u2026',
    ]

    QTest.mouseClick(panel._add_btn, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert len(add_spy) == 1
    assert panel._adding is True
    assert panel._name_edit.isVisible()
    QTest.keyClick(panel._name_edit, Qt.Key.Key_Escape)
    QApplication.processEvents()
    assert panel._adding is False

    with patch.object(DesignTableDialog, 'exec', _table_exec):
        QTest.mouseClick(panel._table_btn, Qt.MouseButton.LeftButton)
        QApplication.processEvents()
        panel._table_btn.setFocus()
        QTest.keyClick(panel._table_btn, Qt.Key.Key_Space)
        QApplication.processEvents()
    assert len(table_spy) == 2
    assert execs == ['table', 'table']

    opened = []

    def _close_overflow_popup():
        popup = QApplication.activePopupWidget()
        opened.append(popup)
        if popup is not None:
            popup.close()

    QTimer.singleShot(0, _close_overflow_popup)
    QTest.mouseClick(panel._overflow_btn, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    leftover = QApplication.activePopupWidget()
    if leftover is not None:
        leftover.close()
        if leftover not in opened:
            opened.append(leftover)
    assert opened, 'InstantPopup must open the overflow menu'
    assert opened[0] is overflow_menu
    assert opened[0] is panel.overflow_menu()

    with patch.object(ProductPropertiesDialog, 'exec', _props_exec):
        overflow_menu.actions()[0].trigger()
        QApplication.processEvents()
    assert len(props_spy) == 1
    assert execs == ['table', 'table', 'props']
    assert held['apply_calls'] == []


def test_resize_does_not_open_dialogs_or_write(panel):
    part = _cube()
    held = {'text': _CUBE_SOURCE, 'apply_calls': [], 'undo': []}
    _bind_source(panel, held)
    panel.load(part)
    _show(panel, COMPACT_WIDTH)
    opened = []

    def _no_table(*_args, **_kwargs):
        opened.append('table')
        raise AssertionError('resize must not open Design Table')

    def _no_props(*_args, **_kwargs):
        opened.append('props')
        raise AssertionError('resize must not open Part Properties')

    with patch.object(DesignTableDialog, 'exec', _no_table), patch.object(
            ProductPropertiesDialog, 'exec', _no_props):
        _cross_threshold(panel)
    assert opened == []
    assert held['apply_calls'] == []
    assert panel.source_text() == _CUBE_SOURCE
    assert part.configurations == (DEFAULT_CONFIGURATION_NAME, 'Thin')
    assert part.active_configuration == DEFAULT_CONFIGURATION_NAME
    _idle_extents(panel)


@pytest.mark.parametrize('theme', [PALETTE_A, PALETTE_B])
def test_themes_and_shots_idle_and_name(qapp, theme):
    previous = current_theme()
    # set_current_theme() installs the app sheet, even when restoring.
    sheet = qapp.styleSheet()
    extra = None
    try:
        set_current_theme(theme, settings=None)
        extra = ConfigurationPanel()
        extra.load(_cube())
        tag = 'a' if theme is PALETTE_A else 'b'
        _show(extra, COMPACT_WIDTH)
        compact = _idle_extents(extra)
        extra._add_btn.setFocus()
        QApplication.processEvents()
        _shot(extra, f'220-idle-{tag}')
        _shot(extra, f'220-focus-{tag}')
        extra.begin_add()
        extra._name_edit.setText('Copy of Default')
        extra._name_edit.setFocus()
        QApplication.processEvents()
        _assert_inside(extra._name_edit, extra)
        _shot(extra, f'220-name-{tag}')
        extra.cancel_add()
        _show(extra, WIDE_WIDTH)
        wide = _idle_extents(extra)
        extra._table_btn.setFocus()
        QApplication.processEvents()
        _shot(extra, f'400-idle-{tag}')
        _shot(extra, f'400-focus-{tag}')
        extra.begin_add()
        extra._name_edit.setFocus()
        QApplication.processEvents()
        _shot(extra, f'400-name-{tag}')
        print(f'theme_{tag}_compact', compact)
        print(f'theme_{tag}_wide', wide)
    finally:
        if extra is not None:
            extra.close()
            extra.deleteLater()
        set_current_theme(previous, settings=None)
        qapp.setStyleSheet(sheet)
        QApplication.processEvents()


def test_font_scaling_still_fits_captions_at_220(panel):
    part = _cube()
    panel.load(part)
    scaled = QFont(panel.font())
    if scaled.pointSize() <= 0:
        scaled.setPointSize(14)
    else:
        scaled.setPointSize(max(14, scaled.pointSize() + 3))
    for widget in (
        panel, panel._add_btn, panel._table_btn, panel._overflow_btn,
        panel._name_edit, panel._action_bar,
    ):
        css = widget.styleSheet()
        if 'font-size: 11px' in css:
            widget.setStyleSheet(css.replace('font-size: 11px', 'font-size: 14px'))
        widget.setFont(scaled)
    panel._action_layout_state = None
    _show(panel, COMPACT_WIDTH)
    evidence = _idle_extents(panel)
    assert evidence['compact'] is True
    assert evidence['table']['advance'] >= panel._table_btn.fontMetrics().horizontalAdvance(
        'Design Table\u2026')
    panel.begin_add()
    panel._name_edit.setText('ScaledName')
    QApplication.processEvents()
    _assert_inside(panel._name_edit, panel)
    assert panel._name_edit.contentsRect().width() >= panel._name_edit.fontMetrics().horizontalAdvance(
        'ScaledName')


def _action_focus_names(start) -> list[str]:
    names = []
    node = start
    for _ in range(12):
        names.append(node.objectName())
        node = node.nextInFocusChain()
        if node is start:
            break
    return names


def test_compact_tab_order_matches_visual_stack(panel):
    """Compact Tab order is Add…, ⋯, Design Table… — the visual stack."""
    part = _cube()
    held = {'text': _CUBE_SOURCE, 'apply_calls': [], 'undo': []}
    _bind_source(panel, held)
    panel.load(part)
    _show(panel, COMPACT_WIDTH)
    names = _action_focus_names(panel._add_btn)
    assert 'configurationAdd' in names
    assert 'configurationDesignTable' in names
    assert 'configurationOverflow' in names
    assert names.index('configurationAdd') < names.index('configurationOverflow')
    assert names.index('configurationOverflow') < names.index(
        'configurationDesignTable')
    _show(panel, WIDE_WIDTH)
    names_wide = _action_focus_names(panel._add_btn)
    assert names_wide.index('configurationAdd') < names_wide.index(
        'configurationDesignTable')
    assert names_wide.index('configurationDesignTable') < names_wide.index(
        'configurationOverflow')
