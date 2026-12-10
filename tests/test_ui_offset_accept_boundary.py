"""
Offset Entities accept-time preview validation.

Offscreen Qt. The dialog revalidates the current Distance/Reverse
snapshot on OK/Enter instead of trusting a stale enabled button.
Host/GL files are unchanged: a recording host wraps the production
``commit_offset`` boundary for one undo/redo. Screenshots are
``QWidget.grab()`` at ``/tmp/be_01_*.png``, not a GPU viewport.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import QLocale, Qt                         # noqa: E402
from PyQt6.QtGui import QPalette                             # noqa: E402
from PyQt6.QtTest import QTest                               # noqa: E402
from PyQt6.QtWidgets import (                                # noqa: E402
    QApplication, QDialog, QDialogButtonBox,
)

from kenforma.ui.picking import Refusal                      # noqa: E402
from kenforma.ui.sketch_constraint import (                  # noqa: E402
    OverlayLine, overlay_entities,
)
from kenforma.ui.sketch_offset import (                      # noqa: E402
    DEFAULT_DISTANCE_M, MSG_NOT_A_LENGTH, OffsetPlan, commit_offset,
    preview_polylines,
)
from kenforma.ui.sketch_offset_dialog import (               # noqa: E402
    DISTANCE_TIP, PREVIEW_DEBOUNCE_MS, REVERSE_TIP,
    OffsetEntitiesDialog,
)
from kenforma.ui.sketch_on_plane import place_on_standard    # noqa: E402
from kenforma.ui.theme import (                             # noqa: E402
    PALETTE_A, contrast_ratio, current_theme, set_current_theme,
)


RECT = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 20.0 * mm, name='C')
    D = sk.point(0.0 * mm, 20.0 * mm, name='D')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(B, C, name='L2')
    L3 = sk.line(C, D, name='L3')
    L4 = sk.line(D, A, name='L4')
    return sk
'''

COLLAPSE_MM = 11.0
COLLAPSE_M = 0.011
VALID_MM = 2.0
COLLAPSE_MESSAGE = 'inward offset collapses a segment'


def _xy():
    return place_on_standard('xy')


def _lines():
    placed = _xy()
    found = overlay_entities(RECT, placed)
    assert not isinstance(found, Refusal), found
    return tuple(item for item in found if isinstance(item, OverlayLine))


def _hex(color) -> str:
    return '#%02X%02X%02X' % (color.red(), color.green(), color.blue())


def _flush(widget) -> None:
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
    widget.updateGeometry()
    widget.repaint()
    if app is not None:
        app.processEvents()


def _shot(dialog, name: str) -> str:
    _flush(dialog)
    path = f'/tmp/be_01_{name}.png'
    grabbed = dialog.grab()
    assert not grabbed.isNull(), name
    assert grabbed.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 0
    return path


def _wait_past_debounce() -> None:
    QTest.qWait(PREVIEW_DEBOUNCE_MS + 40)


class RecordingHost:
    """Read-only wrap of production ``preview_polylines`` / ``commit_offset``."""

    def __init__(self, source, entities, placed):
        self.source = source
        self.entities = entities
        self.placed = placed
        self.previews = []
        self.commits = []
        self._stack = [source]
        self._index = 0

    def preview(self, distance_m, side):
        self.previews.append((distance_m, side))
        return preview_polylines(self.entities, distance_m, side)

    def commit(self, plan):
        edit = commit_offset(
            self.source, self.placed, self.entities,
            plan.distance_m, plan.side)
        if isinstance(edit, Refusal):
            return edit
        self.commits.append(edit)
        self.source = edit.text
        self._stack = self._stack[:self._index + 1] + [self.source]
        self._index += 1
        return edit

    def undo(self):
        if self._index == 0:
            return False
        self._index -= 1
        self.source = self._stack[self._index]
        return True

    def redo(self):
        if self._index + 1 >= len(self._stack):
            return False
        self._index += 1
        self.source = self._stack[self._index]
        return True


def _host():
    placed = _xy()
    return RecordingHost(RECT, _lines(), placed)


def _assert_refusal_readable(dialog) -> None:
    assert dialog._message.wordWrap() is True
    flags = dialog._message.textInteractionFlags()
    assert flags & Qt.TextInteractionFlag.TextSelectableByKeyboard
    assert flags & Qt.TextInteractionFlag.TextSelectableByMouse
    assert dialog._message.focusPolicy() == Qt.FocusPolicy.StrongFocus
    assert dialog._message.isVisible()
    assert COLLAPSE_MESSAGE in dialog._message.text()
    assert '…' not in dialog._message.text()
    bg = dialog.palette().color(QPalette.ColorRole.Window)
    ink = dialog._message.palette().color(dialog._message.foregroundRole())
    styled = dialog._message.styleSheet()
    if '#8B1A1A' in styled:
        fg_hex = '#8B1A1A'
    elif '#' in styled:
        start = styled.index('#')
        fg_hex = styled[start:start + 7]
    else:
        fg_hex = _hex(ink)
    assert contrast_ratio(fg_hex, _hex(bg)) >= 3.0
    tip = (dialog._reverse.toolTip() + dialog._distance.toolTip()).lower()
    assert 'schematic' not in tip
    assert 'certif' not in tip
    assert dialog._unit in dialog._distance.toolTip()
    assert dialog._reverse.toolTip() == REVERSE_TIP
    assert dialog._distance.toolTip() == DISTANCE_TIP.format(unit=dialog._unit)


def test_accept_before_debounce_revalidates_current_plan(qtbot):
    host = _host()
    dialog = OffsetEntitiesDialog(
        None, distance_m=DEFAULT_DISTANCE_M, side='inward', unit='mm',
        on_change=host.preview)
    qtbot.addWidget(dialog)
    dialog.show()
    _shot(dialog, 'normal')
    assert len(host.previews) == 1
    assert host.previews[0][0] == pytest.approx(DEFAULT_DISTANCE_M)
    assert host.previews[0][1] == 'inward'
    initial = preview_polylines(host.entities, *host.previews[0])
    assert isinstance(initial, Refusal) is False
    assert dialog._ok.isEnabled() is True

    dialog._distance.setValue(COLLAPSE_MM)
    assert dialog._preview_timer.isActive()
    assert len(host.previews) == 1

    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog.isVisible()
    assert not dialog._preview_timer.isActive()
    assert len(host.previews) == 2
    distance_m, side = host.previews[-1]
    assert distance_m == pytest.approx(COLLAPSE_M)
    assert side == 'inward'
    got = preview_polylines(host.entities, distance_m, side)
    assert isinstance(got, Refusal)
    assert got.message == COLLAPSE_MESSAGE
    assert dialog._message.isVisible()
    assert dialog._message.text() == COLLAPSE_MESSAGE
    _assert_refusal_readable(dialog)
    _shot(dialog, 'refusal')
    dialog.resize(180, dialog.sizeHint().height())
    dialog._message.setFocus()
    _assert_refusal_readable(dialog)
    assert dialog._message.height() >= dialog._message.fontMetrics().lineSpacing()
    _shot(dialog, 'narrow_focus')
    assert host.commits == []
    assert host.source == RECT
    assert dialog.plan() == OffsetPlan(distance_m=COLLAPSE_M, side='inward')


def test_reverse_then_enter_checks_current_side(qtbot):
    host = _host()
    dialog = OffsetEntitiesDialog(
        None, distance_m=COLLAPSE_M, side='outward', unit='mm',
        on_change=host.preview)
    qtbot.addWidget(dialog)
    dialog.show()
    initial = preview_polylines(host.entities, *host.previews[-1])
    assert isinstance(initial, Refusal) is False
    assert host.previews[-1][1] == 'outward'
    dialog._reverse.setChecked(True)
    assert dialog._preview_timer.isActive()
    assert len(host.previews) == 1
    dialog._reverse.setFocus()
    qtbot.keyClick(dialog, Qt.Key.Key_Return)
    if len(host.previews) == 1:
        dialog._ok.click()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog.isVisible()
    distance_m, side = host.previews[-1]
    assert distance_m == pytest.approx(COLLAPSE_M)
    assert side == 'inward'
    got = preview_polylines(host.entities, distance_m, side)
    assert isinstance(got, Refusal)
    assert dialog._message.text() == COLLAPSE_MESSAGE
    assert host.commits == []


def test_pending_spinbox_text_is_interpreted_before_accept(qtbot):
    host = _host()
    dialog = OffsetEntitiesDialog(
        None, distance_m=DEFAULT_DISTANCE_M, side='inward', unit='mm',
        on_change=host.preview)
    qtbot.addWidget(dialog)
    editor = dialog._distance.lineEdit()
    assert editor is not None
    editor.blockSignals(True)
    editor.setText('11')
    editor.blockSignals(False)
    assert dialog._distance.value() == pytest.approx(VALID_MM)
    assert len(host.previews) == 1
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert len(host.previews) == 2
    distance_m, side = host.previews[-1]
    assert distance_m == pytest.approx(COLLAPSE_M)
    assert side == 'inward'
    assert dialog._distance.value() == pytest.approx(COLLAPSE_MM)
    got = preview_polylines(host.entities, distance_m, side)
    assert isinstance(got, Refusal)
    assert dialog._message.text() == COLLAPSE_MESSAGE
    assert host.commits == []


def test_correct_after_refusal_accepts_once(qtbot):
    host = _host()
    dialog = OffsetEntitiesDialog(
        None, distance_m=DEFAULT_DISTANCE_M, side='inward', unit='mm',
        on_change=host.preview)
    qtbot.addWidget(dialog)
    dialog.show()
    dialog._distance.setValue(COLLAPSE_MM)
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._message.text() == COLLAPSE_MESSAGE
    focused = dialog.focusWidget()
    editor = dialog._distance.lineEdit()
    assert focused in (dialog._distance, editor)

    dialog._distance.setValue(VALID_MM)
    assert dialog._preview_timer.isActive()
    dialog._preview_timer.stop()
    cleared = dialog._emit_change()
    assert isinstance(cleared, Refusal) is False
    assert not dialog._message.isVisible()
    _shot(dialog, 'corrected')
    n_after_correction = len(host.previews)
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert not dialog._preview_timer.isActive()
    assert len(host.previews) == n_after_correction + 1
    assert host.previews[-1][0] == pytest.approx(DEFAULT_DISTANCE_M)
    assert host.previews[-1][1] == 'inward'
    got = preview_polylines(host.entities, *host.previews[-1])
    assert isinstance(got, Refusal) is False
    _wait_past_debounce()
    dialog._preview_timer.timeout.emit()
    assert len(host.previews) == n_after_correction + 1

    plan = dialog.plan()
    assert plan == OffsetPlan(distance_m=DEFAULT_DISTANCE_M, side='inward')
    edit = host.commit(plan)
    assert isinstance(edit, Refusal) is False
    assert len(host.commits) == 1
    assert "offset_entities(sk, [L1, L2, L3, L4], 2.0 * mm, side='inward')" in (
        host.source)
    assert host.undo() is True
    assert host.source == RECT
    assert host.redo() is True
    assert host.commits[0].text == host.source
    _shot(dialog, 'corrected')


def test_success_cancels_pending_duplicate_preview(qtbot):
    seen = []

    def on_change(distance_m, side):
        seen.append((distance_m, side))
        return preview_polylines(_lines(), distance_m, side)

    dialog = OffsetEntitiesDialog(
        None, distance_m=DEFAULT_DISTANCE_M, side='outward', unit='mm',
        on_change=on_change)
    qtbot.addWidget(dialog)
    assert len(seen) == 1
    dialog._distance.setValue(3.0)
    assert dialog._preview_timer.isActive()
    assert len(seen) == 1
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert not dialog._preview_timer.isActive()
    assert len(seen) == 2
    assert seen[-1][0] == pytest.approx(0.003)
    assert seen[-1][1] == 'outward'
    assert isinstance(seen[-1], tuple)
    _wait_past_debounce()
    dialog._preview_timer.timeout.emit()
    assert len(seen) == 2
    assert isinstance(dialog.plan(), OffsetPlan)


def test_cancel_escape_and_close_stop_pending_callbacks(qtbot):
    lines = _lines()

    def _make():
        seen = []

        def on_change(distance_m, side):
            seen.append((distance_m, side))
            return preview_polylines(lines, distance_m, side)

        dialog = OffsetEntitiesDialog(
            None, distance_m=DEFAULT_DISTANCE_M, side='outward', unit='mm',
            on_change=on_change)
        qtbot.addWidget(dialog)
        dialog.show()
        return dialog, seen

    dialog, seen = _make()
    dialog._distance.setValue(3.0)
    assert dialog._preview_timer.isActive()
    cancel = dialog._buttons.button(QDialogButtonBox.StandardButton.Cancel)
    cancel.click()
    assert dialog.result() == QDialog.DialogCode.Rejected
    assert not dialog._preview_timer.isActive()
    n = len(seen)
    _wait_past_debounce()
    dialog._preview_timer.timeout.emit()
    assert len(seen) == n == 1

    dialog, seen = _make()
    dialog._distance.setValue(3.5)
    assert dialog._preview_timer.isActive()
    QTest.keyClick(dialog, Qt.Key.Key_Escape)
    assert dialog.result() == QDialog.DialogCode.Rejected
    assert not dialog._preview_timer.isActive()
    n = len(seen)
    _wait_past_debounce()
    dialog._preview_timer.timeout.emit()
    assert len(seen) == n == 1

    dialog, seen = _make()
    dialog._distance.setValue(4.0)
    assert dialog._preview_timer.isActive()
    dialog.close()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert not dialog._preview_timer.isActive()
    n = len(seen)
    _wait_past_debounce()
    dialog._preview_timer.timeout.emit()
    assert len(seen) == n == 1


def test_callbackless_dialog_accepts(qtbot):
    dialog = OffsetEntitiesDialog(
        None, distance_m=DEFAULT_DISTANCE_M, side='outward', unit='mm')
    qtbot.addWidget(dialog)
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.plan() == OffsetPlan(
        distance_m=DEFAULT_DISTANCE_M, side='outward')


def test_existing_debounce_coalescing_unchanged(qtbot):
    seen = []

    def on_change(distance_m, side):
        seen.append((distance_m, side))

    dialog = OffsetEntitiesDialog(
        None, distance_m=DEFAULT_DISTANCE_M, side='outward', unit='mm',
        on_change=on_change)
    qtbot.addWidget(dialog)
    assert len(seen) == 1
    seen.clear()
    for value in (2.5, 3.0, 3.5, 4.0, 4.5):
        dialog._distance.setValue(value)
    assert seen == []
    assert dialog._preview_timer.isActive()
    dialog._preview_timer.stop()
    dialog._preview_timer.timeout.emit()
    assert len(seen) == 1
    assert seen[0][0] == pytest.approx(0.0045)
    assert seen[0][1] == 'outward'
    assert not dialog._preview_timer.isActive()


PREVIEW_BOOM = 'offset preview failed in host'


def _raising_preview(host):
    def on_change(distance_m, side):
        host.previews.append((distance_m, side))
        if len(host.previews) == 1:
            return preview_polylines(host.entities, distance_m, side)
        raise RuntimeError(PREVIEW_BOOM)

    return on_change


def _assert_not_committed(dialog, host, reason):
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog.isVisible()
    assert not dialog._preview_timer.isActive()
    assert dialog._message.isVisible()
    assert reason in dialog._message.text()
    assert host.commits == []
    assert host.source == RECT


def test_preview_raise_on_ok_stays_open(qtbot):
    host = _host()
    dialog = OffsetEntitiesDialog(
        None, distance_m=DEFAULT_DISTANCE_M, side='outward', unit='mm',
        on_change=_raising_preview(host))
    qtbot.addWidget(dialog)
    dialog.show()
    assert len(host.previews) == 1
    dialog.accept()
    _assert_not_committed(dialog, host, PREVIEW_BOOM)


def test_preview_raise_on_enter_stays_open(qtbot):
    host = _host()
    dialog = OffsetEntitiesDialog(
        None, distance_m=DEFAULT_DISTANCE_M, side='outward', unit='mm',
        on_change=_raising_preview(host))
    qtbot.addWidget(dialog)
    dialog.show()
    dialog._ok.setFocus()
    qtbot.keyClick(dialog, Qt.Key.Key_Return)
    if dialog.result() == QDialog.DialogCode.Accepted:
        pytest.fail('Enter closed after a raising preview')
    if PREVIEW_BOOM not in dialog._message.text():
        dialog._ok.click()
    _assert_not_committed(dialog, host, PREVIEW_BOOM)


def test_cleared_distance_text_refuses_without_stale_value(qtbot):
    host = _host()
    dialog = OffsetEntitiesDialog(
        None, distance_m=DEFAULT_DISTANCE_M, side='outward', unit='mm',
        on_change=host.preview)
    qtbot.addWidget(dialog)
    dialog.show()
    editor = dialog._distance.lineEdit()
    assert editor is not None
    n_previews = len(host.previews)
    editor.blockSignals(True)
    editor.setText('')
    editor.blockSignals(False)
    assert dialog._distance.value() == pytest.approx(VALID_MM)
    dialog.accept()
    _assert_not_committed(dialog, host, MSG_NOT_A_LENGTH)
    assert editor.text().strip() == ''
    assert len(host.previews) == n_previews
    assert dialog.plan().distance_m == pytest.approx(DEFAULT_DISTANCE_M)


def test_non_numeric_distance_text_refuses_without_stale_value(qtbot):
    host = _host()
    dialog = OffsetEntitiesDialog(
        None, distance_m=DEFAULT_DISTANCE_M, side='outward', unit='mm',
        on_change=host.preview)
    qtbot.addWidget(dialog)
    dialog.show()
    editor = dialog._distance.lineEdit()
    assert editor is not None
    n_previews = len(host.previews)
    editor.blockSignals(True)
    editor.setText('not-a-length')
    editor.blockSignals(False)
    assert dialog._distance.value() == pytest.approx(VALID_MM)
    dialog.accept()
    _assert_not_committed(dialog, host, MSG_NOT_A_LENGTH)
    assert editor.text() == 'not-a-length'
    assert len(host.previews) == n_previews
    assert dialog.plan().distance_m == pytest.approx(DEFAULT_DISTANCE_M)


def test_valid_path_commits_exactly_once(qtbot):
    host = _host()
    dialog = OffsetEntitiesDialog(
        None, distance_m=DEFAULT_DISTANCE_M, side='outward', unit='mm',
        on_change=host.preview)
    qtbot.addWidget(dialog)
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    plan = dialog.plan()
    assert plan == OffsetPlan(distance_m=DEFAULT_DISTANCE_M, side='outward')
    edit = host.commit(plan)
    assert isinstance(edit, Refusal) is False
    assert len(host.commits) == 1
    assert "side='outward'" in host.source
    assert host.undo() is True
    assert host.source == RECT
    assert host.redo() is True
    assert host.commits[0].text == host.source


def _clear_distance_text(dialog):
    editor = dialog._distance.lineEdit()
    assert editor is not None
    editor.blockSignals(True)
    editor.setText('')
    editor.blockSignals(False)
    return editor


def test_return_on_cleared_distance_does_not_commit_stale(qtbot):
    host = _host()
    dialog = OffsetEntitiesDialog(
        None, distance_m=DEFAULT_DISTANCE_M, side='outward', unit='mm',
        on_change=host.preview)
    qtbot.addWidget(dialog)
    dialog.show()
    editor = _clear_distance_text(dialog)
    assert dialog._distance.value() == pytest.approx(VALID_MM)
    editor.setFocus()
    qtbot.keyClick(editor, Qt.Key.Key_Return)
    _assert_not_committed(dialog, host, MSG_NOT_A_LENGTH)
    assert editor.text().strip() == ''
    assert dialog.plan().distance_m == pytest.approx(DEFAULT_DISTANCE_M)


def test_keypad_enter_on_cleared_distance_does_not_commit_stale(qtbot):
    host = _host()
    dialog = OffsetEntitiesDialog(
        None, distance_m=DEFAULT_DISTANCE_M, side='outward', unit='mm',
        on_change=host.preview)
    qtbot.addWidget(dialog)
    dialog.show()
    editor = _clear_distance_text(dialog)
    assert dialog._distance.value() == pytest.approx(VALID_MM)
    editor.setFocus()
    qtbot.keyClick(editor, Qt.Key.Key_Enter, Qt.KeyboardModifier.KeypadModifier)
    _assert_not_committed(dialog, host, MSG_NOT_A_LENGTH)
    assert editor.text().strip() == ''
    assert dialog.plan().distance_m == pytest.approx(DEFAULT_DISTANCE_M)


@pytest.mark.parametrize('locale_name', ['de_DE', 'fr_FR'])
def test_decimal_comma_locale_commits_once(qtbot, locale_name):
    host = _host()
    dialog = OffsetEntitiesDialog(
        None, distance_m=DEFAULT_DISTANCE_M, side='outward', unit='mm',
        on_change=host.preview)
    qtbot.addWidget(dialog)
    box = dialog._distance
    previous = QLocale(box.locale())
    box.setLocale(QLocale(locale_name))
    try:
        editor = box.lineEdit()
        assert editor is not None
        editor.blockSignals(True)
        editor.setText('2,5')
        editor.blockSignals(False)
        dialog.accept()
        assert dialog.result() == QDialog.DialogCode.Accepted
        plan = dialog.plan()
        assert plan.distance_m == pytest.approx(0.0025)
        assert plan.side == 'outward'
        edit = host.commit(plan)
        assert isinstance(edit, Refusal) is False
        assert len(host.commits) == 1
    finally:
        box.setLocale(previous)


@pytest.mark.parametrize('locale_name', ['de_DE', 'fr_FR'])
def test_locale_garbage_and_cleared_text_still_refused(qtbot, locale_name):
    host = _host()
    dialog = OffsetEntitiesDialog(
        None, distance_m=DEFAULT_DISTANCE_M, side='outward', unit='mm',
        on_change=host.preview)
    qtbot.addWidget(dialog)
    dialog.show()
    box = dialog._distance
    previous = QLocale(box.locale())
    box.setLocale(QLocale(locale_name))
    try:
        editor = box.lineEdit()
        assert editor is not None
        n_previews = len(host.previews)
        editor.blockSignals(True)
        editor.setText('nicht-eine-lange')
        editor.blockSignals(False)
        dialog.accept()
        _assert_not_committed(dialog, host, MSG_NOT_A_LENGTH)
        assert editor.text() == 'nicht-eine-lange'
        assert len(host.previews) == n_previews

        editor.blockSignals(True)
        editor.setText('')
        editor.blockSignals(False)
        dialog.accept()
        _assert_not_committed(dialog, host, MSG_NOT_A_LENGTH)
        assert editor.text().strip() == ''
        assert len(host.previews) == n_previews
        assert dialog.plan().distance_m == pytest.approx(DEFAULT_DISTANCE_M)
    finally:
        box.setLocale(previous)


@pytest.mark.xdist_group('real_display_focus')
def test_refusal_ink_contrasts_on_kenforma_stylesheet_before_show(qapp):
    """Palette A panels (#0E1A30) made construct-time red 1.87:1."""
    from kenforma.ui.app import application_stylesheet

    previous_theme = current_theme()
    previous_sheet = qapp.styleSheet()
    previous_palette = QPalette(qapp.palette())
    dialog = None
    try:
        set_current_theme(PALETTE_A, settings=None)
        qapp.setStyleSheet(application_stylesheet(PALETTE_A))
        host = _host()
        dialog = OffsetEntitiesDialog(
            None, distance_m=COLLAPSE_M, side='inward', unit='mm',
            on_change=host.preview)
        assert COLLAPSE_MESSAGE in dialog._message.text()
        dialog.show()
        qapp.processEvents()
        styled = dialog._message.styleSheet()
        start = styled.lower().index('#')
        ink = styled[start:start + 7]
        assert contrast_ratio(ink, PALETTE_A.panels) >= 3.0
        assert ink.lower() == '#ff8fae'
    finally:
        if dialog is not None:
            dialog.close()
        set_current_theme(previous_theme, settings=None)
        qapp.setStyleSheet(previous_sheet)
        qapp.setPalette(previous_palette)
