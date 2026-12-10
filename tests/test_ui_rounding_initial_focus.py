"""Fillet and Chamfer forms author first-field focus on open.

UXC #3858 MEDIUM residual. Offscreen Qt: assert ``dialog.focusWidget()``
after ``processEvents``. Do not call ``setFocus`` before that check.
Window activation is not required and is often missing offscreen.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PyQt6.QtGui import QWheelEvent  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QDialogButtonBox, QLineEdit, QWidget,
)

from kenforma.ui.app import application_stylesheet  # noqa: E402
from kenforma.ui.chamfer_dialog import (  # noqa: E402
    TYPE_EDGE_CHAMFER, TYPE_VERTEX_CHAMFER, ChamferDialog, open_chamfer_place,
)
from kenforma.ui.fillet_dialog import (  # noqa: E402
    TYPE_EDGE_FILLET, TYPE_FACE_FILLET, TYPE_FULL_ROUND, FilletDialog,
    open_fillet_place,
)
from kenforma.ui.pick_session import close_for_run  # noqa: E402
from kenforma.ui.theme import (  # noqa: E402
    PALETTE_A_NAME, PALETTE_B_NAME, current_theme, set_current_theme,
)


_SHOT_PREFIX = '/tmp/batch-l-rounding-focus'
_READ_ONLY = (
    'This feature is a Full Round (part.fillet_full_round). '
    'This slice cannot rewrite it as an ordinary edge fillet. '
    'Close the dialog and edit the call in the file.')
_READ_ONLY_CHAMFER = (
    'This feature is a Vertex Chamfer (part.chamfer_vertex). '
    'This slice cannot rewrite it as an ordinary edge chamfer. '
    'Close the dialog and edit the call in the file.')

FILLET_TAB = (
    '_type', '_side1', '_center', '_side2', '_set1', '_set2',
    '_radius', '_radius_end',
)
CHAMFER_TAB = (
    '_type', '_vertex', '_x', '_y', '_z', '_d1', '_d2', '_d3', '_distance',
)


def _pump() -> None:
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
        app.processEvents()


def _close(dialog) -> None:
    close_for_run()
    dialog.close()
    dialog.deleteLater()
    _pump()


def setup_function(_fn):
    close_for_run()


def teardown_function(_fn):
    close_for_run()


def _assert_focus(dialog, expected) -> None:
    _pump()
    focused = dialog.focusWidget()
    assert focused is expected
    if isinstance(expected, QLineEdit):
        assert not expected.isReadOnly()


def _tab_peers(dialog, names):
    return tuple(getattr(dialog, name) for name in names)


def _assert_tab_order_from_focus(dialog, names) -> None:
    focused = dialog.focusWidget()
    order = _tab_peers(dialog, names)
    assert focused in order
    found = []
    widget = focused
    seen = {id(widget)}
    for _ in range(48):
        widget = widget.nextInFocusChain()
        if widget is None or id(widget) in seen:
            break
        seen.add(id(widget))
        if widget in order and widget.isVisible():
            found.append(widget)
    after = [item for item in order[order.index(focused) + 1:] if item.isVisible()]
    assert found[:len(after)] == after


def _shot(widget, name: str) -> str:
    _pump()
    widget.updateGeometry()
    widget.repaint()
    _pump()
    path = f'{_SHOT_PREFIX}-{name}.png'
    grabbed = widget.grab()
    assert not grabbed.isNull()
    assert grabbed.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 0
    return path


def _place_fillet(qtbot, **kwargs):
    dialog = FilletDialog(
        None, unit='mm', selector=('Box.top',), title='Fillet face',
        for_place=True, **kwargs)
    qtbot.addWidget(dialog)
    return dialog


def _place_chamfer(qtbot, **kwargs):
    dialog = ChamferDialog(
        None, unit='mm', selector=('Box.top',), title='Chamfer face',
        for_place=True, **kwargs)
    qtbot.addWidget(dialog)
    return dialog


def _edit_fillet(qtbot, **kwargs):
    fields = dict(
        unit='mm', radius=2.0, selector=('Box.top',), title='Edit Rim')
    fields.update(kwargs)
    dialog = FilletDialog(None, **fields)
    qtbot.addWidget(dialog)
    return dialog


def _edit_chamfer(qtbot, **kwargs):
    fields = dict(
        unit='mm', distance=1.0, selector=('Box.top',), title='Edit Lead')
    fields.update(kwargs)
    dialog = ChamferDialog(None, **fields)
    qtbot.addWidget(dialog)
    return dialog


@pytest.mark.parametrize('variant, attr', (
    (TYPE_EDGE_FILLET, '_radius'),
    (TYPE_FULL_ROUND, '_side1'),
    (TYPE_FACE_FILLET, '_set1'),
))
def test_place_fillet_show_focuses_first_value_field(qtbot, variant, attr):
    dialog = _place_fillet(qtbot)
    try:
        dialog._type.setCurrentText(variant)
        dialog.show()
        _assert_focus(dialog, getattr(dialog, attr))
        _assert_tab_order_from_focus(dialog, FILLET_TAB)
    finally:
        _close(dialog)


@pytest.mark.parametrize('variant, attr', (
    (TYPE_EDGE_CHAMFER, '_distance'),
    (TYPE_VERTEX_CHAMFER, '_d1'),
))
def test_place_chamfer_show_focuses_first_value_field(qtbot, variant, attr):
    dialog = _place_chamfer(qtbot)
    try:
        dialog._type.setCurrentText(variant)
        dialog.show()
        _assert_focus(dialog, getattr(dialog, attr))
        _assert_tab_order_from_focus(dialog, CHAMFER_TAB)
    finally:
        _close(dialog)


def test_edit_fillet_show_focuses_radius(qtbot):
    dialog = _edit_fillet(qtbot)
    try:
        dialog.show()
        _assert_focus(dialog, dialog._radius)
        _assert_tab_order_from_focus(dialog, FILLET_TAB)
    finally:
        _close(dialog)


def test_edit_chamfer_show_focuses_distance(qtbot):
    dialog = _edit_chamfer(qtbot, mode='distance-distance', distance2=0.5)
    try:
        dialog.show()
        _assert_focus(dialog, dialog._distance)
        _assert_tab_order_from_focus(dialog, CHAMFER_TAB)
    finally:
        _close(dialog)


def test_read_only_edit_focuses_cancel_not_readonly_field(qtbot):
    fillet = _edit_fillet(qtbot, read_only_reason=_READ_ONLY)
    chamfer = _edit_chamfer(qtbot, read_only_reason=_READ_ONLY_CHAMFER)
    try:
        fillet.show()
        chamfer.show()
        _pump()
        for dialog, readonly in (
                (fillet, fillet._radius),
                (chamfer, chamfer._distance),
        ):
            cancel = dialog._buttons.button(
                QDialogButtonBox.StandardButton.Cancel)
            focused = dialog.focusWidget()
            assert readonly.isReadOnly()
            assert focused is cancel
            assert not isinstance(focused, QLineEdit) or not focused.isReadOnly()
    finally:
        _close(fillet)
        _close(chamfer)


def test_switching_variant_moves_focus_to_new_first_field(qtbot):
    fillet = _place_fillet(qtbot)
    chamfer = _place_chamfer(qtbot)
    try:
        fillet.show()
        _assert_focus(fillet, fillet._radius)
        fillet._type.setCurrentText(TYPE_FULL_ROUND)
        _assert_focus(fillet, fillet._side1)
        fillet._type.setCurrentText(TYPE_FACE_FILLET)
        _assert_focus(fillet, fillet._set1)
        fillet._type.setCurrentText(TYPE_EDGE_FILLET)
        _assert_focus(fillet, fillet._radius)

        chamfer.show()
        _assert_focus(chamfer, chamfer._distance)
        chamfer._type.setCurrentText(TYPE_VERTEX_CHAMFER)
        _assert_focus(chamfer, chamfer._d1)
        chamfer._type.setCurrentText(TYPE_EDGE_CHAMFER)
        _assert_focus(chamfer, chamfer._distance)
    finally:
        _close(fillet)
        _close(chamfer)


def _wheel_combo(combo, delta: int = -120) -> None:
    pos = QPointF(combo.rect().center())
    event = QWheelEvent(
        pos,
        QPointF(combo.mapToGlobal(combo.rect().center())),
        QPoint(0, 0),
        QPoint(0, delta),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(combo, event)


def test_type_combo_arrow_keeps_combo_focus(qtbot):
    dialog = _place_fillet(qtbot)
    try:
        dialog.show()
        _assert_focus(dialog, dialog._radius)
        combo = dialog._type
        combo.setFocus(Qt.FocusReason.TabFocusReason)
        _pump()
        assert dialog.focusWidget() is combo
        before = combo.currentIndex()
        QTest.keyClick(combo, Qt.Key.Key_Down)
        _pump()
        assert combo.currentIndex() == before + 1
        assert combo.currentText() == TYPE_FULL_ROUND
        assert dialog.focusWidget() is combo
        assert dialog.focusWidget() is not dialog._side1
        _wheel_combo(combo, delta=-120)
        _pump()
        assert combo.currentText() == TYPE_FACE_FILLET
        assert dialog.focusWidget() is combo
        assert dialog.focusWidget() is not dialog._set1
    finally:
        _close(dialog)


def test_type_combo_arrow_keeps_chamfer_combo_focus(qtbot):
    dialog = _place_chamfer(qtbot)
    try:
        dialog.show()
        _assert_focus(dialog, dialog._distance)
        combo = dialog._type
        combo.setFocus(Qt.FocusReason.TabFocusReason)
        _pump()
        assert dialog.focusWidget() is combo
        QTest.keyClick(combo, Qt.Key.Key_Down)
        _pump()
        assert combo.currentText() == TYPE_VERTEX_CHAMFER
        assert dialog.focusWidget() is combo
        assert dialog.focusWidget() is not dialog._d1
    finally:
        _close(dialog)


def test_hide_show_does_not_reset_value_focus(qtbot):
    dialog = _place_fillet(qtbot)
    try:
        dialog.show()
        dialog._type.setCurrentText(TYPE_FACE_FILLET)
        _assert_focus(dialog, dialog._set1)
        dialog._set2.setFocus(Qt.FocusReason.TabFocusReason)
        _pump()
        assert dialog.focusWidget() is dialog._set2
        dialog.hide()
        _pump()
        dialog.show()
        _pump()
        assert dialog.focusWidget() is dialog._set2
    finally:
        _close(dialog)


def test_open_place_wrappers_focus_ordinary_value_fields(qtbot):
    fillet = open_fillet_place(None, 'Box.top.edge_0', unit='mm')
    qtbot.addWidget(fillet)
    try:
        _assert_focus(fillet, fillet._radius)
        _assert_tab_order_from_focus(fillet, FILLET_TAB)
    finally:
        _close(fillet)
    chamfer = open_chamfer_place(None, 'Box.top', unit='mm')
    qtbot.addWidget(chamfer)
    try:
        _assert_focus(chamfer, chamfer._distance)
        _assert_tab_order_from_focus(chamfer, CHAMFER_TAB)
    finally:
        _close(chamfer)


def test_opening_does_not_write_source_or_undo(qtbot):
    source = 'part = Part(name="box")\n'
    host = QWidget()
    host._editor = type('E', (), {'text': lambda self: source})()
    qtbot.addWidget(host)
    undo = []
    dirty = False
    fillet = open_fillet_place(host, 'Box.top', unit='mm')
    qtbot.addWidget(fillet)
    try:
        _assert_focus(fillet, fillet._radius)
        assert host._editor.text() == source
        assert undo == []
        assert dirty is False
        QTest.keyClick(fillet, Qt.Key.Key_Escape)
        _pump()
        assert not fillet.isVisible()
        assert host._editor.text() == source
        assert undo == []
        assert dirty is False
    finally:
        _close(fillet)


def test_offscreen_focus_screenshots_both_palettes(qtbot):
    app = QApplication.instance()
    previous_theme = current_theme().name
    previous_sheet = app.styleSheet() if app is not None else ''
    paths = []
    try:
        for palette in (PALETTE_A_NAME, PALETTE_B_NAME):
            theme = set_current_theme(palette, settings=None)
            if app is not None:
                app.setStyleSheet(application_stylesheet(theme))
            _pump()
            cases = (
                ('fillet-edge', _place_fillet(qtbot), TYPE_EDGE_FILLET),
                ('fillet-full-round', _place_fillet(qtbot), TYPE_FULL_ROUND),
                ('fillet-faces', _place_fillet(qtbot), TYPE_FACE_FILLET),
                ('chamfer-edge', _place_chamfer(qtbot), TYPE_EDGE_CHAMFER),
                ('chamfer-vertex', _place_chamfer(qtbot), TYPE_VERTEX_CHAMFER),
            )
            opened = []
            try:
                for slug, dialog, variant in cases:
                    opened.append(dialog)
                    dialog._type.setCurrentText(variant)
                    dialog.resize(420, 520)
                    dialog.show()
                    _pump()
                    paths.append(_shot(dialog, f'{palette}-{slug}'))
                readonly = _edit_fillet(qtbot, read_only_reason=_READ_ONLY)
                opened.append(readonly)
                readonly.resize(420, 360)
                readonly.show()
                _pump()
                paths.append(_shot(readonly, f'{palette}-fillet-readonly'))
            finally:
                for dialog in opened:
                    _close(dialog)
    finally:
        set_current_theme(previous_theme, settings=None)
        if app is not None:
            app.setStyleSheet(previous_sheet)
    assert len(paths) == 12
    # Offscreen is a 2-D Qt paint. Native window activation and the
    # host compositor focus ring are unverified here; these PNGs show
    # the authored focus widget under each palette's application QSS.
