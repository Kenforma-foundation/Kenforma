"""
tests/test_ui_configuration_name_recovery.py
============================================
Naming refusals on the Configuration dock: visible remedy plus
explicit Cancel / successful-Add focus. Display tier.

The compact 220 px action-bar layout and row-major Tab order are
``tests/test_ui_configuration_compact_actions.py``. This file does
not reflow that bar. Screenshots are ``widget.grab()`` under
``/tmp/batch-k-config-recovery-*.png``. Native window activation is
unverified when ``QApplication.focusWidget()`` is None.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt                                  # noqa: E402

require_qt()

from PyQt6.QtCore import Qt                                  # noqa: E402
from PyQt6.QtTest import QTest                               # noqa: E402
from PyQt6.QtWidgets import QApplication, QLineEdit          # noqa: E402

from kenforma.assembly import Assembly                       # noqa: E402
from kenforma.part import Material, Part                     # noqa: E402
from kenforma.part.configuration import (                    # noqa: E402
    CONFIGURATION_EMPTY_NAME,
    CONFIGURATION_EXISTS,
    DEFAULT_CONFIGURATION_NAME,
)
from kenforma.ui.configuration_panel import (                # noqa: E402
    DUPLICATE_NAME_REMEDY,
    EMPTY_NAME_REMEDY,
    WRITE_REFUSED,
    ConfigurationPanel,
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
SHOT_PREFIX = '/tmp/batch-k-config-recovery'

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


@pytest.fixture
def panel(qapp):
    p = ConfigurationPanel()
    yield p
    p.close()
    p.deleteLater()
    QApplication.processEvents()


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


def _undo_n(target) -> int:
    return len(getattr(target, '_undo_stack', []) or [])


def _bind_source(panel, held):
    def apply_edit(edit):
        held['apply_calls'].append(edit)
        held['undo'].append(held['text'])
        held['text'] = edit.text
        callback = held.get('on_apply')
        if callable(callback):
            callback(edit)
        return held.get('apply_result', True)

    panel.bind_source(lambda: held['text'])
    panel.bind_apply(apply_edit)
    return apply_edit


def _show(panel, width=COMPACT_WIDTH, height=PANEL_HEIGHT):
    panel.setFixedWidth(width)
    panel.resize(width, height)
    panel.show()
    panel.raise_()
    QApplication.processEvents()
    panel._sync_action_layout(force=True)
    QApplication.processEvents()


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


def _focus_on(widget) -> dict:
    widget.setFocus(Qt.FocusReason.OtherFocusReason)
    QApplication.processEvents()
    focused = QApplication.focusWidget()
    native = focused is not None
    return {
        'widget': widget.objectName() or type(widget).__name__,
        'has_focus': bool(widget.hasFocus()),
        'focus_widget': None if focused is None else (
            focused.objectName() or type(focused).__name__),
        'native_focus_verified': native,
        'focus_is_widget': focused is widget,
    }


def _assert_name_refusal(panel, *, diagnostic: str, remedy: str, typed: str):
    assert panel._adding is True
    assert panel._name_edit.isVisible() is True
    assert panel._name_edit.isHidden() is False
    assert panel._name_edit.text() == typed
    assert panel._caption.text() == diagnostic
    assert panel._caption.isHidden() is False
    assert panel._guidance.isHidden() is False
    assert panel._guidance.text() == remedy
    assert panel._guidance.accessibleName() == remedy
    assert panel._name_edit.accessibleDescription() == remedy
    mapped_edit = panel._name_edit.mapTo(panel, panel._name_edit.rect().topLeft())
    mapped_guide = panel._guidance.mapTo(panel, panel._guidance.rect().topLeft())
    assert mapped_guide.y() >= mapped_edit.y()
    assert panel.contentsRect().contains(
        panel._guidance.mapTo(panel, panel._guidance.rect().topLeft()),
    ) or panel._guidance.isVisible()


def _action_focus_names(start) -> list[str]:
    names = []
    node = start
    for _ in range(12):
        names.append(node.objectName())
        node = node.nextInFocusChain()
        if node is start:
            break
    return names


def test_blank_name_keeps_diagnostic_and_shows_type_a_name(panel):
    part = _cube()
    _clear_undo(part)
    held = {'text': _CUBE_SOURCE, 'apply_calls': [], 'undo': []}
    _bind_source(panel, held)
    panel.load(part)
    _show(panel)
    panel.begin_add()
    panel._name_edit.setText('   ')
    evidence = _focus_on(panel._name_edit)
    assert panel.commit_add() is False
    _assert_name_refusal(
        panel,
        diagnostic=CONFIGURATION_EMPTY_NAME,
        remedy=EMPTY_NAME_REMEDY,
        typed='   ',
    )
    assert EMPTY_NAME_REMEDY == 'Type a name.'
    assert part.configurations == (DEFAULT_CONFIGURATION_NAME, 'Thin')
    assert held['apply_calls'] == []
    assert held['undo'] == []
    assert held['text'] == _CUBE_SOURCE
    assert _undo_n(part) == 0
    assert panel._name_edit.isVisible()
    if evidence['native_focus_verified'] or panel._name_edit.hasFocus():
        assert panel._name_edit.hasFocus()
        assert QApplication.focusWidget() is panel._name_edit
    _shot(panel, '220-blank-refusal')


def test_case_insensitive_duplicate_keeps_text_and_choose_different_name(panel):
    part = _cube()
    _clear_undo(part)
    held = {'text': _CUBE_SOURCE, 'apply_calls': [], 'undo': []}
    _bind_source(panel, held)
    panel.load(part)
    _show(panel, WIDE_WIDTH)
    panel.begin_add()
    panel._name_edit.setText('thin')
    _focus_on(panel._name_edit)
    assert panel.commit_add() is False
    _assert_name_refusal(
        panel,
        diagnostic=CONFIGURATION_EXISTS.format(name='Thin'),
        remedy=DUPLICATE_NAME_REMEDY,
        typed='thin',
    )
    assert DUPLICATE_NAME_REMEDY == 'Choose a different name.'
    assert part.configurations == (DEFAULT_CONFIGURATION_NAME, 'Thin')
    assert held['apply_calls'] == []
    assert held['text'] == _CUBE_SOURCE
    assert _undo_n(part) == 0
    if panel._name_edit.hasFocus() or QApplication.focusWidget() is not None:
        assert panel._name_edit.hasFocus()
        assert QApplication.focusWidget() is panel._name_edit
    _shot(panel, '400-duplicate-refusal')


def test_edit_clears_stale_guidance_and_one_target_commit(panel):
    part = _cube()
    _clear_undo(part)
    panel.load(part)
    _show(panel)
    added = []
    panel.added.connect(added.append)
    panel.begin_add()
    panel._name_edit.setText('Thin')
    _focus_on(panel._name_edit)
    assert panel.commit_add() is False
    assert panel._guidance.text() == DUPLICATE_NAME_REMEDY
    panel._name_edit.setText('Wide')
    panel._name_edit.textEdited.emit('Wide')
    QApplication.processEvents()
    assert panel._caption.isHidden()
    assert panel._guidance.isHidden()
    assert panel._name_edit.accessibleDescription() == ''
    assert panel._adding is True
    assert panel.commit_add() is True
    assert added == ['Wide']
    assert part.configurations == (DEFAULT_CONFIGURATION_NAME, 'Thin', 'Wide')
    assert _undo_n(part) == 1
    assert panel.selected_name() == 'Wide'
    assert panel._name_edit.isHidden()
    assert panel._guidance.isHidden()
    if panel._tree.hasFocus() or QApplication.focusWidget() is not None:
        focused = QApplication.focusWidget()
        assert panel._tree.hasFocus() or focused is panel._tree
        assert focused is not panel._name_edit


def test_source_backed_commit_applies_once_after_named_refusal(panel):
    part = _cube()
    _clear_undo(part)
    held = {'text': _CUBE_SOURCE, 'apply_calls': [], 'undo': []}
    _bind_source(panel, held)
    panel.load(part)
    _show(panel)
    panel.begin_add()
    panel._name_edit.setText('')
    assert panel.commit_add() is False
    assert held['apply_calls'] == []
    assert panel._guidance.text() == EMPTY_NAME_REMEDY
    panel._name_edit.setText('Wide')
    panel._name_edit.textEdited.emit('Wide')
    assert panel._guidance.isHidden()
    assert panel.commit_add() is True
    assert len(held['apply_calls']) == 1
    assert 'Wide' in held['text']
    assert held['text'] != _CUBE_SOURCE
    assert part.configurations == (DEFAULT_CONFIGURATION_NAME, 'Thin')
    assert _undo_n(part) == 0


def test_unrelated_source_refusal_has_no_name_remedy(panel):
    part = _cube()
    held = {'text': 'this is not python {', 'apply_calls': [], 'undo': []}
    _bind_source(panel, held)
    panel.load(part)
    _show(panel)
    panel.begin_add()
    panel._name_edit.setText('Wide')
    assert panel.commit_add() is False
    assert held['apply_calls'] == []
    assert panel._adding is True
    assert panel._name_edit.text() == 'Wide'
    assert panel._caption.isHidden() is False
    assert panel._caption.text() != CONFIGURATION_EMPTY_NAME
    assert EMPTY_NAME_REMEDY not in panel._caption.text()
    assert DUPLICATE_NAME_REMEDY not in panel._caption.text()
    assert panel._guidance.isHidden()
    assert panel._guidance.text() == ''
    assert panel._name_edit.accessibleDescription() == ''


def test_apply_false_does_not_offer_name_remedy(panel):
    part = _cube()
    held = {
        'text': _CUBE_SOURCE, 'apply_calls': [], 'undo': [],
        'apply_result': False,
    }
    _bind_source(panel, held)
    panel.load(part)
    _show(panel)
    panel.begin_add()
    panel._name_edit.setText('Wide')
    assert panel.commit_add() is False
    assert len(held['apply_calls']) == 1
    assert panel._caption.text() == WRITE_REFUSED
    assert panel._guidance.isHidden()
    assert panel._adding is True
    assert panel._name_edit.text() == 'Wide'


@pytest.mark.xdist_group('real_display_focus')
@pytest.mark.parametrize('width', [COMPACT_WIDTH, WIDE_WIDTH])
def test_escape_cancels_and_focuses_add(panel, width):
    part = _cube()
    held = {'text': _CUBE_SOURCE, 'apply_calls': [], 'undo': []}
    _bind_source(panel, held)
    panel.load(part)
    _show(panel, width)
    panel.begin_add()
    panel._name_edit.setText('Wide')
    panel._name_edit.setFocus(Qt.FocusReason.OtherFocusReason)
    QApplication.processEvents()
    QTest.keyClick(panel._name_edit, Qt.Key.Key_Escape)
    QApplication.processEvents()
    assert panel._adding is False
    assert panel._name_edit.isHidden()
    assert panel._guidance.isHidden()
    assert panel._caption.isHidden()
    assert not panel._add_btn.isHidden()
    assert panel._add_btn.isEnabled()
    assert held['apply_calls'] == []
    assert held['text'] == _CUBE_SOURCE
    assert part.configurations == (DEFAULT_CONFIGURATION_NAME, 'Thin')
    focused = QApplication.focusWidget()
    if focused is not None or panel._add_btn.hasFocus():
        assert panel._add_btn.hasFocus()
        assert focused is panel._add_btn
    tag = '220' if width == COMPACT_WIDTH else '400'
    _shot(panel, f'{tag}-cancel-add-focus')


@pytest.mark.xdist_group('real_display_focus')
@pytest.mark.parametrize('width', [COMPACT_WIDTH, WIDE_WIDTH])
def test_target_add_selects_and_focuses_new_row(panel, width):
    part = _cube()
    _clear_undo(part)
    panel.load(part)
    _show(panel, width)
    panel.begin_add()
    panel._name_edit.setText('Wide')
    panel._name_edit.setFocus(Qt.FocusReason.OtherFocusReason)
    QApplication.processEvents()
    QTest.keyClick(panel._name_edit, Qt.Key.Key_Return)
    QApplication.processEvents()
    assert part.configurations[-1] == 'Wide'
    assert panel.selected_name() == 'Wide'
    assert panel._name_edit.isHidden()
    focused = QApplication.focusWidget()
    if focused is not None or panel._tree.hasFocus():
        assert panel._tree.hasFocus() or focused is panel._tree
        assert focused is not panel._name_edit
    tag = '220' if width == COMPACT_WIDTH else '400'
    _shot(panel, f'{tag}-success-row-focus')


@pytest.mark.xdist_group('real_display_focus')
def test_source_callback_refresh_selects_new_row_once(panel):
    part = _cube()
    held = {'text': _CUBE_SOURCE, 'apply_calls': [], 'undo': []}

    def on_apply(_edit):
        refreshed = _cube()
        refreshed.add_configuration('Wide')
        held['part'] = refreshed
        panel.load(refreshed)

    held['on_apply'] = on_apply
    _bind_source(panel, held)
    panel.load(part)
    _show(panel)
    panel.begin_add()
    panel._name_edit.setText('Wide')
    _focus_on(panel._name_edit)
    assert panel.commit_add() is True
    assert len(held['apply_calls']) == 1
    assert held['part'].configurations[-1] == 'Wide'
    assert panel.selected_name() == 'Wide'
    assert panel._name_edit.isHidden()
    focused = QApplication.focusWidget()
    if focused is not None or panel._tree.hasFocus():
        assert panel._tree.hasFocus() or focused is panel._tree
        assert focused is not panel._name_edit


@pytest.mark.xdist_group('real_display_focus')
def test_source_callback_document_switch_does_not_steal(panel):
    part = _cube()
    held = {'text': _CUBE_SOURCE, 'apply_calls': [], 'undo': []}
    other = Assembly(
        name='stack',
        units=UnitSystem(length=mm, angle=degree),
    )
    other.add_configuration('Collapsed')

    def on_apply(_edit):
        panel.load(other)

    held['on_apply'] = on_apply
    _bind_source(panel, held)
    panel.load(part)
    _show(panel)
    panel.begin_add()
    panel._name_edit.setText('Wide')
    _focus_on(panel._name_edit)
    assert panel.commit_add() is True
    assert len(held['apply_calls']) == 1
    assert panel.target is other
    assert 'Wide' not in panel.row_names()
    assert panel.selected_name() != 'Wide'
    assert panel._name_edit.isHidden()
    focused = QApplication.focusWidget()
    assert focused is not panel._name_edit
    assert not panel._name_edit.hasFocus()


@pytest.mark.xdist_group('real_display_focus')
def test_outside_focus_survives_stale_and_reload(panel):
    part = _cube()
    panel.load(part)
    _show(panel)
    panel.begin_add()
    panel._name_edit.setText('Thin')
    assert panel.commit_add() is False
    assert panel._guidance.isHidden() is False
    decoy = QLineEdit()
    decoy.setObjectName('outsideEditor')
    decoy.show()
    decoy.setFocus(Qt.FocusReason.OtherFocusReason)
    QApplication.processEvents()
    outside = QApplication.focusWidget() is decoy or decoy.hasFocus()
    panel.mark_last_good()
    QApplication.processEvents()
    assert panel._adding is False
    assert panel._name_edit.isHidden()
    assert panel._guidance.isHidden()
    assert panel._caption.isHidden()
    assert not panel._add_btn.isEnabled()
    assert not panel._name_edit.hasFocus()
    if outside:
        assert QApplication.focusWidget() is decoy or decoy.hasFocus()
    decoy.setFocus(Qt.FocusReason.OtherFocusReason)
    QApplication.processEvents()
    other = _cube(thin=False)
    panel.load(other)
    QApplication.processEvents()
    assert panel._guidance.isHidden()
    assert not panel._name_edit.hasFocus()
    if decoy.hasFocus() or QApplication.focusWidget() is decoy:
        assert QApplication.focusWidget() is decoy
    decoy.close()
    decoy.deleteLater()


def test_compact_tab_order_unchanged(panel):
    part = _cube()
    held = {'text': _CUBE_SOURCE, 'apply_calls': [], 'undo': []}
    _bind_source(panel, held)
    panel.load(part)
    _show(panel, COMPACT_WIDTH)
    names = _action_focus_names(panel._add_btn)
    assert names.index('configurationAdd') < names.index('configurationOverflow')
    assert names.index('configurationOverflow') < names.index(
        'configurationDesignTable')
    _show(panel, WIDE_WIDTH)
    names_wide = _action_focus_names(panel._add_btn)
    assert names_wide.index('configurationAdd') < names_wide.index(
        'configurationDesignTable')
    assert names_wide.index('configurationDesignTable') < names_wide.index(
        'configurationOverflow')


@pytest.mark.xdist_group('real_display_focus')
@pytest.mark.parametrize('theme', [PALETTE_A, PALETTE_B])
def test_palette_shots_refusal_cancel_and_success(qapp, theme):
    previous = current_theme()
    previous_ss = qapp.styleSheet()
    extra = None
    try:
        set_current_theme(theme, settings=None)
        extra = ConfigurationPanel()
        extra.load(_cube())
        tag = 'a' if theme is PALETTE_A else 'b'
        _show(extra, COMPACT_WIDTH)
        extra.begin_add()
        extra._name_edit.setText('thin')
        extra.commit_add()
        QApplication.processEvents()
        assert extra._guidance.text() == DUPLICATE_NAME_REMEDY
        _shot(extra, f'220-refusal-{tag}')
        extra._name_edit.setFocus(Qt.FocusReason.OtherFocusReason)
        QApplication.processEvents()
        QTest.keyClick(extra._name_edit, Qt.Key.Key_Escape)
        QApplication.processEvents()
        _shot(extra, f'220-cancel-{tag}')
        extra.begin_add()
        extra._name_edit.setText('Wide')
        extra._name_edit.setFocus(Qt.FocusReason.OtherFocusReason)
        QApplication.processEvents()
        QTest.keyClick(extra._name_edit, Qt.Key.Key_Return)
        QApplication.processEvents()
        assert extra.selected_name() == 'Wide'
        _shot(extra, f'220-success-{tag}')
        extra.load(_cube())
        _show(extra, WIDE_WIDTH)
        extra.begin_add()
        extra._name_edit.setText('   ')
        extra.commit_add()
        QApplication.processEvents()
        assert extra._guidance.text() == EMPTY_NAME_REMEDY
        _shot(extra, f'400-refusal-{tag}')
        extra.cancel_add()
        extra.begin_add()
        extra._name_edit.setText('Wide')
        extra.commit_add()
        QApplication.processEvents()
        _shot(extra, f'400-success-{tag}')
        extra.begin_add()
        extra._name_edit.setText('Skip')
        extra.cancel_add()
        _shot(extra, f'400-cancel-{tag}')
    finally:
        if extra is not None:
            extra.close()
            extra.deleteLater()
        set_current_theme(previous, settings=None)
        qapp.setStyleSheet(previous_ss)
        QApplication.processEvents()
