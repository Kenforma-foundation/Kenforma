"""
tests/test_ui_configuration_name_blur_commit.py
===============================================
#4527 follow-ups (UXC r1170_ MEDs + UI LOW), offscreen, no display mark.

* Focus-out from the inline Add…/Rename name field commits a valid
  name with one undo step. An invalid name runs the Enter refusal and
  keeps the field open with its correction, without pulling focus
  back. Esc and ✕ stay the only cancel; moving to ✓/✕, to a popup, or
  to another window does not commit.
* While naming, the panel minimum width holds the whole suggested
  name next to ✓/✕ (no suffix clipping), and is released afterwards.
* One real double-click (itemDoubleClicked then itemActivated from the
  same event) acts once: the already-active status is said once.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import Qt                                  # noqa: E402
from PyQt6.QtTest import QTest                               # noqa: E402
from PyQt6.QtWidgets import QApplication, QLineEdit          # noqa: E402

from kenforma.part import Material, Part                     # noqa: E402
from kenforma.part.configuration import (                    # noqa: E402
    CONFIGURATION_EMPTY_NAME,
    DEFAULT_CONFIGURATION_NAME,
)
from kenforma.ui.configuration_panel import (                # noqa: E402
    EMPTY_NAME_REMEDY,
    STATUS_ADD,
    STATUS_ALREADY_ACTIVE,
    ConfigurationPanel,
)
from kenforma.units import UnitSystem, degree, mm            # noqa: E402


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = ConfigurationPanel()
    p.resize(420, 360)
    other = QLineEdit(p)
    other.setObjectName('blurTarget')
    other.move(0, 330)
    other.show()
    p._blur_target = other
    p.show()
    p.activateWindow()
    qapp.processEvents()
    yield p
    p.hide()
    p.deleteLater()
    qapp.processEvents()


def _part():
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='dock_block',
        material=Material.aluminum(),
    )
    part.add_configuration('Thin')
    stack = getattr(part, '_undo_stack', None)
    if stack is not None:
        stack.clear()
    return part


def _undo_len(part) -> int:
    return len(getattr(part, '_undo_stack', ()) or ())


def _blur(panel, qapp, reason=Qt.FocusReason.MouseFocusReason):
    panel._blur_target.setFocus(reason)
    qapp.processEvents()


def _begin(panel, qapp, text=None):
    panel.begin_add()
    qapp.processEvents()
    assert QApplication.focusWidget() is panel._name_edit
    if text is not None:
        panel._name_edit.setText(text)


# ── focus-out commit ─────────────────────────────────────────────────


@pytest.mark.parametrize('reason', [
    Qt.FocusReason.MouseFocusReason,
    Qt.FocusReason.TabFocusReason,
    Qt.FocusReason.OtherFocusReason,
])
def test_blur_commits_valid_add_one_undo(panel, qapp, reason):
    part = _part()
    panel.load(part)
    seen = []
    panel.status_message.connect(seen.append)
    _begin(panel, qapp, 'Wide')
    before = _undo_len(part)
    _blur(panel, qapp, reason)
    assert 'Wide' in part.configurations
    assert _undo_len(part) == before + 1
    assert seen[-1] == STATUS_ADD.format(name='Wide')
    assert panel._name_edit.isHidden()
    assert panel._name_ok_btn.isHidden()
    # Focus stays where the user put it.
    assert QApplication.focusWidget() is panel._blur_target


def test_blur_commits_suggested_name(panel, qapp):
    part = _part()
    panel.load(part)
    _begin(panel, qapp)
    suggested = panel._name_edit.text()
    assert suggested
    _blur(panel, qapp)
    assert suggested in part.configurations


def test_blur_commits_rename(panel, qapp):
    part = _part()
    panel.load(part)
    panel.begin_rename('Thin')
    qapp.processEvents()
    panel._name_edit.setText('Slim')
    _blur(panel, qapp)
    assert 'Slim' in part.configurations
    assert 'Thin' not in part.configurations
    assert panel._name_edit.isHidden()


@pytest.mark.parametrize('text, diagnostic', [
    ('   ', CONFIGURATION_EMPTY_NAME),
    ('Thin', None),
])
def test_blur_invalid_keeps_field_and_refusal(panel, qapp, text,
                                              diagnostic):
    part = _part()
    panel.load(part)
    _begin(panel, qapp, text)
    before = _undo_len(part)
    _blur(panel, qapp)
    assert part.configurations == (DEFAULT_CONFIGURATION_NAME, 'Thin')
    assert _undo_len(part) == before
    assert panel._name_edit.isVisible()
    assert panel._name_edit.text() == text
    assert panel._name_ok_btn.isVisible()
    assert not panel._caption.isHidden()
    if diagnostic is not None:
        assert panel._caption.text() == diagnostic
        assert panel._guidance.text() == EMPTY_NAME_REMEDY
    # Never yanks focus back from where the user went.
    assert QApplication.focusWidget() is panel._blur_target
    # The field stays live: Enter after fixing still commits.
    panel._name_edit.setFocus(Qt.FocusReason.MouseFocusReason)
    panel._name_edit.setText('Fixed')
    QTest.keyClick(panel._name_edit, Qt.Key.Key_Return)
    qapp.processEvents()
    assert 'Fixed' in part.configurations


@pytest.mark.parametrize('button', ['_name_ok_btn', '_name_cancel_btn'])
def test_focus_to_buttons_is_not_a_commit(panel, qapp, button):
    part = _part()
    panel.load(part)
    _begin(panel, qapp, 'Wide')
    getattr(panel, button).setFocus(Qt.FocusReason.MouseFocusReason)
    qapp.processEvents()
    assert part.configurations == (DEFAULT_CONFIGURATION_NAME, 'Thin')
    assert panel._name_edit.isVisible()


def test_mouse_on_cancel_writes_nothing(panel, qapp):
    part = _part()
    held = {'text': 'x = 1\n'}
    applied = []
    panel.bind_source(lambda: held['text'])
    panel.bind_apply(lambda edit: applied.append(edit) or True)
    panel.load(part)
    _begin(panel, qapp, 'Wide')
    QTest.mouseClick(panel._name_cancel_btn, Qt.MouseButton.LeftButton)
    qapp.processEvents()
    assert applied == []
    assert held['text'] == 'x = 1\n'
    assert panel._name_edit.isHidden()


@pytest.mark.parametrize('reason', [
    Qt.FocusReason.ActiveWindowFocusReason,
    Qt.FocusReason.PopupFocusReason,
])
def test_window_or_popup_focus_is_not_a_commit(panel, qapp, reason):
    part = _part()
    panel.load(part)
    _begin(panel, qapp, 'Wide')
    # Move focus away unseen, then replay the FocusOut with the reason
    # Qt gives for another window or a popup (offscreen cannot raise
    # a second active window).
    panel._name_edit.removeEventFilter(panel)
    panel._blur_target.setFocus(Qt.FocusReason.MouseFocusReason)
    qapp.processEvents()
    panel._name_edit.installEventFilter(panel)
    assert QApplication.focusWidget() is panel._blur_target
    panel._commit_on_blur(reason)
    assert part.configurations == (DEFAULT_CONFIGURATION_NAME, 'Thin')
    assert panel._name_edit.isVisible()
    # The same replay with a mouse reason does commit.
    panel._commit_on_blur(Qt.FocusReason.MouseFocusReason)
    assert 'Wide' in part.configurations


def test_esc_still_cancels_without_write(panel, qapp):
    part = _part()
    panel.load(part)
    _begin(panel, qapp, 'Wide')
    before = _undo_len(part)
    QTest.keyClick(panel._name_edit, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert part.configurations == (DEFAULT_CONFIGURATION_NAME, 'Thin')
    assert _undo_len(part) == before
    assert panel._name_edit.isHidden()


def test_blur_when_idle_does_nothing(panel, qapp):
    part = _part()
    panel.load(part)
    panel._name_edit.setText('Ghost')
    panel._commit_on_blur(Qt.FocusReason.MouseFocusReason)
    assert part.configurations == (DEFAULT_CONFIGURATION_NAME, 'Thin')


# ── minimum width while naming ───────────────────────────────────────


@pytest.mark.parametrize('floor', [0, 140])
def test_name_row_never_clips_suggestion(panel, qapp, floor):
    # UXC measured a 140 px dock: model it by dropping the floor.
    panel.setMinimumWidth(floor)
    panel.load(_part())
    panel.resize(max(floor, 1), 360)
    qapp.processEvents()
    _begin(panel, qapp)
    panel.resize(max(floor, 1), 360)
    qapp.processEvents()
    edit = panel._name_edit
    text = edit.text()
    assert text == 'Copy of Default'
    room = edit.width() - (2 * 8 + 2 * 1)
    assert room >= edit.fontMetrics().horizontalAdvance(text)
    assert edit.geometry().right() < panel._name_ok_btn.geometry().left()
    assert (panel._name_cancel_btn.geometry().right()
            <= panel._action_bar.width())
    panel.cancel_add()
    qapp.processEvents()
    assert panel.minimumWidth() == floor


def test_default_floor_unchanged(panel, qapp):
    panel.load(_part())
    base = panel.minimumWidth()
    _begin(panel, qapp)
    assert panel.minimumWidth() == base == 220
    panel.cancel_add()
    assert panel.minimumWidth() == base


def test_long_rename_is_capped(panel, qapp):
    part = _part()
    part.add_configuration('W' * 80)
    panel.load(part)
    panel.begin_rename('W' * 80)
    qapp.processEvents()
    fm = panel._name_edit.fontMetrics()
    assert panel.minimumWidth() < 24 * fm.averageCharWidth() + 200


# ── one double-click, one status ─────────────────────────────────────


def _row(panel, name):
    item = panel.row_item(name)
    assert item is not None, name
    return item


def test_double_click_then_activated_says_once(panel, qapp):
    part = _part()
    panel.load(part)
    seen = []
    panel.status_message.connect(seen.append)
    item = _row(panel, DEFAULT_CONFIGURATION_NAME)
    # Same order and same event as QAbstractItemView.mouseDoubleClick.
    panel._tree.itemDoubleClicked.emit(item, 0)
    panel._tree.itemActivated.emit(item, 0)
    assert seen == [
        STATUS_ALREADY_ACTIVE.format(name=DEFAULT_CONFIGURATION_NAME)]
    qapp.processEvents()
    panel._tree.itemActivated.emit(_row(panel, DEFAULT_CONFIGURATION_NAME), 0)
    assert len(seen) == 2


def test_real_double_click_says_once(panel, qapp):
    part = _part()
    panel.load(part)
    seen = []
    panel.status_message.connect(seen.append)
    tree = panel._tree
    rect = tree.visualItemRect(_row(panel, DEFAULT_CONFIGURATION_NAME))
    QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton,
                     pos=rect.center())
    QTest.mouseDClick(tree.viewport(), Qt.MouseButton.LeftButton,
                      pos=rect.center())
    qapp.processEvents()
    assert seen.count(
        STATUS_ALREADY_ACTIVE.format(name=DEFAULT_CONFIGURATION_NAME)) == 1


def test_switch_then_other_row_still_switches(panel, qapp):
    part = _part()
    panel.load(part)
    panel._tree.itemDoubleClicked.emit(_row(panel, 'Thin'), 0)
    assert part.active_configuration == 'Thin'
    qapp.processEvents()
    panel._tree.itemDoubleClicked.emit(
        _row(panel, DEFAULT_CONFIGURATION_NAME), 0)
    assert part.active_configuration == DEFAULT_CONFIGURATION_NAME
