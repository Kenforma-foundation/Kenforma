"""Fillet/Chamfer first-show focus guard and done() reset.

UXC #3869 MEDIUM residual. Hide/show must keep the current field
(chamfer). Close then re-show of the same instance must author the
first value field again. Offscreen Qt: assert ``dialog.focusWidget()``
after ``show``, ``activateWindow``, and ``waitExposed``. Do not call
``setFocus`` on the expected target before that check.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtGui import QPalette  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.chamfer_dialog import open_chamfer_place  # noqa: E402
from kenforma.ui.fillet_dialog import open_fillet_place  # noqa: E402
from kenforma.ui.pick_session import active, close_for_run, release  # noqa: E402


pytestmark = pytest.mark.xdist_group('real_display_focus')

CLOSE_PATHS = ('reject', 'close', 'escape', 'done_accepted')


def _pump() -> None:
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
        app.processEvents()


def _snapshot_chrome():
    app = QApplication.instance()
    assert app is not None
    return app.styleSheet(), QPalette(app.palette())


def _assert_chrome(snapshot) -> None:
    app = QApplication.instance()
    sheet, palette = snapshot
    assert app.styleSheet() == sheet
    assert app.palette() == palette


def _close(dialog) -> None:
    session = active()
    if session is not None and session.owner is dialog:
        release(dialog)
    close_for_run()
    dialog.close()
    dialog.deleteLater()
    _pump()
    assert active() is None


def _present(qtbot, dialog) -> None:
    dialog.show()
    dialog.activateWindow()
    qtbot.waitExposed(dialog)
    _pump()


def _assert_app_focus(expected) -> None:
    app_focus = QApplication.focusWidget()
    if app_focus is not None:
        assert app_focus is expected


def _assert_named_focus(dialog, object_name: str) -> None:
    focused = dialog.focusWidget()
    assert focused is not None
    assert focused.objectName() == object_name
    _assert_app_focus(focused)


def _assert_first_field(dialog, expected) -> None:
    focused = dialog.focusWidget()
    assert focused is expected
    name = expected.objectName()
    if name:
        assert focused.objectName() == name
    _assert_app_focus(expected)


def _apply_close(dialog, close_path: str) -> None:
    if close_path == 'reject':
        dialog.reject()
    elif close_path == 'close':
        dialog.close()
    elif close_path == 'escape':
        QTest.keyClick(dialog, Qt.Key.Key_Escape)
    elif close_path == 'done_accepted':
        dialog.done(QDialog.DialogCode.Accepted)
    else:
        raise AssertionError(close_path)
    _pump()


def setup_function(_fn):
    close_for_run()


def teardown_function(_fn):
    close_for_run()
    assert active() is None


@pytest.mark.xdist_group('real_display_focus')
def test_chamfer_hide_show_keeps_second_field_focus(qtbot):
    chrome = _snapshot_chrome()
    dialog = open_chamfer_place(None, 'Box.top', unit='mm')
    qtbot.addWidget(dialog)
    try:
        _present(qtbot, dialog)
        dialog._mode.setCurrentText('Two distances')
        _pump()
        dialog._second.setFocus(Qt.FocusReason.TabFocusReason)
        _pump()
        _assert_named_focus(dialog, 'chamferSecond')
        dialog.hide()
        _pump()
        _present(qtbot, dialog)
        _assert_named_focus(dialog, 'chamferSecond')
    finally:
        _close(dialog)
        _assert_chrome(chrome)


@pytest.mark.xdist_group('real_display_focus')
def test_chamfer_hide_show_keeps_type_combo_focus(qtbot):
    chrome = _snapshot_chrome()
    dialog = open_chamfer_place(None, 'Box.top', unit='mm')
    qtbot.addWidget(dialog)
    try:
        _present(qtbot, dialog)
        dialog._type.setFocus(Qt.FocusReason.TabFocusReason)
        _pump()
        _assert_named_focus(dialog, 'chamferType')
        dialog.hide()
        _pump()
        _present(qtbot, dialog)
        _assert_named_focus(dialog, 'chamferType')
    finally:
        _close(dialog)
        _assert_chrome(chrome)


@pytest.mark.xdist_group('real_display_focus')
@pytest.mark.parametrize('close_path', CLOSE_PATHS)
def test_fillet_close_reopen_focuses_first_field(qtbot, close_path):
    chrome = _snapshot_chrome()
    commits = []
    dialog = open_fillet_place(
        None, 'Box.top.edge_0', unit='mm', on_commit=commits.append)
    qtbot.addWidget(dialog)
    try:
        _present(qtbot, dialog)
        dialog._type.setFocus(Qt.FocusReason.TabFocusReason)
        _pump()
        _assert_named_focus(dialog, 'filletType')
        if close_path == 'done_accepted':
            dialog._radius.setText('2')
        _apply_close(dialog, close_path)
        assert commits == []
        _present(qtbot, dialog)
        _assert_first_field(dialog, dialog._radius)
        assert commits == []
    finally:
        _close(dialog)
        assert commits == []
        _assert_chrome(chrome)


@pytest.mark.xdist_group('real_display_focus')
@pytest.mark.parametrize('close_path', CLOSE_PATHS)
def test_chamfer_close_reopen_focuses_first_field(qtbot, close_path):
    chrome = _snapshot_chrome()
    commits = []
    dialog = open_chamfer_place(
        None, 'Box.top', unit='mm', on_commit=commits.append)
    qtbot.addWidget(dialog)
    try:
        _present(qtbot, dialog)
        dialog._type.setFocus(Qt.FocusReason.TabFocusReason)
        _pump()
        _assert_named_focus(dialog, 'chamferType')
        if close_path == 'done_accepted':
            dialog._distance.setText('1')
        _apply_close(dialog, close_path)
        assert commits == []
        _present(qtbot, dialog)
        _assert_first_field(dialog, dialog._distance)
        assert commits == []
    finally:
        _close(dialog)
        assert commits == []
        _assert_chrome(chrome)


@pytest.mark.xdist_group('real_display_focus')
def test_fresh_place_instance_focuses_first_field(qtbot):
    chrome = _snapshot_chrome()
    first = open_fillet_place(None, 'Box.top.edge_0', unit='mm')
    qtbot.addWidget(first)
    try:
        _present(qtbot, first)
        _assert_first_field(first, first._radius)
    finally:
        _close(first)
    second = open_fillet_place(None, 'Box.top.edge_0', unit='mm')
    qtbot.addWidget(second)
    try:
        _present(qtbot, second)
        _assert_first_field(second, second._radius)
    finally:
        _close(second)
    chamfer = open_chamfer_place(None, 'Box.top', unit='mm')
    qtbot.addWidget(chamfer)
    try:
        _present(qtbot, chamfer)
        _assert_first_field(chamfer, chamfer._distance)
    finally:
        _close(chamfer)
        _assert_chrome(chrome)
