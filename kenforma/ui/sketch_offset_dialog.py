"""
kenforma.ui.sketch_offset_dialog
================================
Distance plus Reverse for Offset Entities. Qt. Tests stub
``KenformaMainWindow._ask_sketch_offset``.
"""

from __future__ import annotations

import math
from typing import Callable, Optional

from PyQt6.QtCore import QEvent, Qt, QTimer
from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFormLayout,
    QLabel, QSizePolicy, QVBoxLayout, QWidget,
)

from kenforma.ui._trimmed_spin import TrimmedDoubleSpinBox
from kenforma.ui.dialog_row_fit import clamp_frame_to_available, fit_to_font
from kenforma.ui.form_gap import follow_chrome_gap
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import _M_PER_UNIT
from kenforma.ui.sketch_offset import (
    HINT_NOT_A_LENGTH, HINT_PREVIEW_REFUSAL, HINT_ZERO_DISTANCE,
    MSG_NOT_A_LENGTH, MSG_ZERO_DISTANCE, REVERSE_LABEL, WINDOW_TITLE,
    OffsetPlan, distance_label, flip_side,
)
from kenforma.ui.theme import current_theme

PREVIEW_DEBOUNCE_MS = 50
REVERSE_TIP = (
    'Flip the offset to the other side of the selected chain.')
DISTANCE_TIP = (
    'Offset distance in the current file unit ({unit}).')


def _refusal_ink(widget: QWidget) -> QColor:
    """Ink that stays ≥ 3:1 on the live Window, not the construct palette.

    A lightness cutoff sampled at construct time picks ``#8B1A1A``
    against Fusion's light palette; xdist/hardware then polish the
    same dialog onto Kenforma panels ``#0E1A30``. That pair is 1.87:1.
    Score each ink by its worst contrast on this widget and its
    parents, and keep the more readable one.
    """
    from kenforma.ui.theme import contrast_ratio

    surfaces = []
    node = widget
    while node is not None:
        pal = node.palette()
        surfaces.append(pal.color(QPalette.ColorRole.Window).name())
        node = node.parentWidget()
    dark = '#8B1A1A'
    light = current_theme().error
    dark_min = min(contrast_ratio(dark, bg) for bg in surfaces)
    light_min = min(contrast_ratio(light, bg) for bg in surfaces)
    if light_min > dark_min:
        return QColor(light)
    return QColor(dark)


class OffsetEntitiesDialog(QDialog):
    """Distance in the file's unit, and a Reverse checkbox."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 distance_m: float, side: str, unit: str = 'mm',
                 on_change: Optional[Callable] = None):
        super().__init__(parent)
        self.setWindowTitle(WINDOW_TITLE)
        self._unit = unit if unit in _M_PER_UNIT else 'mm'
        self._scale = _M_PER_UNIT[self._unit]
        # Copy reads micrometres as µm (U+00B5); source keeps ``um``.
        self._shown = ('\u00b5m' if self._unit == 'um' else
                       'm' if self._unit == 'meter' else self._unit)
        # A metre file: 7 decimals keep 0.1 µm, so a millimetre seed
        # round-trips instead of rounding or clamping to 0.1 mm.
        # ``meter`` or its alias ``m``: both are metres.
        meter = self._scale == 1.0
        lo = 1e-7 if meter else 0.0001
        self._base_side = side
        self._on_change = on_change
        self._busy = False
        self._closed = False

        self._distance = TrimmedDoubleSpinBox()
        self._distance.setObjectName('offsetDistance')
        self._distance.setDecimals(7 if meter else 4)
        self._distance.setMinimum(lo)
        self._distance.setMaximum(1e6)
        self._distance.setSingleStep(0.001 if meter else 0.5)
        self._distance.setValue(max(lo, float(distance_m) / self._scale))
        self._distance.setToolTip(DISTANCE_TIP.format(unit=self._shown))
        self._distance.installEventFilter(self)
        editor = self._distance.lineEdit()
        if editor is not None:
            editor.installEventFilter(self)

        self._distance_label = QLabel(distance_label(self._shown))
        self._distance_label.setObjectName('offsetDistanceLabel')
        self._distance_label.setToolTip(DISTANCE_TIP.format(unit=self._shown))

        self._reverse = QCheckBox(REVERSE_LABEL)
        self._reverse.setObjectName('offsetReverse')
        self._reverse.setChecked(False)
        self._reverse.setToolTip(REVERSE_TIP)

        self._message = QLabel()
        self._message.setObjectName('offsetMessage')
        self._message.setWordWrap(True)
        self._message.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self._message.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._message.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self._message.setMinimumWidth(120)
        self._paint_refusal_ink()
        self._message.hide()

        self._remedy = QLabel()
        self._remedy.setObjectName('offsetRemedy')
        self._remedy.setWordWrap(True)
        self._remedy.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        self._remedy.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._remedy.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self._remedy.hide()

        form = QFormLayout()
        follow_chrome_gap(form, self)
        form.addRow(self._distance_label, self._distance)
        form.addRow(self._reverse)

        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        self._ok = self._buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self._message)
        layout.addWidget(self._remedy)
        layout.addStretch(1)
        layout.addWidget(self._buttons)

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(PREVIEW_DEBOUNCE_MS)
        self._preview_timer.timeout.connect(self._emit_change)
        self._distance.valueChanged.connect(self._schedule_preview)
        self._reverse.toggled.connect(self._schedule_preview)
        self._emit_change()

    def _schedule_preview(self, *_args) -> None:
        if self._busy or self._closed:
            return
        self._preview_timer.start()

    def _current_side(self) -> str:
        if self._reverse.isChecked():
            return flip_side(self._base_side)
        return self._base_side

    def _current_distance_text(self) -> str:
        editor = self._distance.lineEdit()
        if editor is None:
            return ''
        return editor.text()

    def _parse_distance_text(self, text: str):
        """Display-unit magnitude from live text, or a Refusal. Never the last value."""
        stripped = text.strip()
        if not stripped:
            return Refusal(MSG_NOT_A_LENGTH, HINT_NOT_A_LENGTH)
        value, ok = self._distance.locale().toDouble(stripped)
        if not ok:
            return Refusal(MSG_NOT_A_LENGTH, HINT_NOT_A_LENGTH)
        if not math.isfinite(value):
            return Refusal(MSG_ZERO_DISTANCE, HINT_ZERO_DISTANCE)
        if value <= 0.0:
            return Refusal(MSG_ZERO_DISTANCE, HINT_ZERO_DISTANCE)
        return value

    def _sync_distance_from_text(self):
        """Apply the live editor text, or a Refusal if it is not a length."""
        parsed = self._parse_distance_text(self._current_distance_text())
        if isinstance(parsed, Refusal):
            return parsed
        self._distance.blockSignals(True)
        try:
            self._distance.setValue(parsed)
        finally:
            self._distance.blockSignals(False)
        return None

    def _preview_exception_refusal(self, exc: BaseException) -> Refusal:
        message = str(exc).strip() or type(exc).__name__
        return Refusal(message, HINT_PREVIEW_REFUSAL)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._message.isVisible() and self._message.text():
            self._paint_refusal_ink()

    def _paint_refusal_ink(self) -> None:
        ink = _refusal_ink(self)
        self._message.setStyleSheet(
            f'color: {ink.name()}; font-weight: 600;')

    def _apply_preview_result(self, result) -> bool:
        refused = isinstance(result, Refusal)
        if refused:
            self._paint_refusal_ink()
            self._message.setText(result.message)
            self._message.setToolTip(result.fix)
            self._message.setAccessibleName(result.message)
            self._message.setAccessibleDescription(result.fix)
            self._message.setVisible(True)
            self._message.updateGeometry()
            fix = result.fix
            self._remedy.setText(fix)
            self._remedy.setVisible(bool(fix))
            self._remedy.updateGeometry()
        else:
            self._message.setText('')
            self._message.setToolTip('')
            self._message.setAccessibleName('')
            self._message.setAccessibleDescription('')
            self._message.setVisible(False)
            self._remedy.setText('')
            self._remedy.setVisible(False)
        if self._ok is not None:
            self._ok.setEnabled(not refused)
        return refused

    def _emit_change(self, *_args):
        if self._closed:
            return None
        synced = self._sync_distance_from_text()
        if isinstance(synced, Refusal):
            self._apply_preview_result(synced)
            return synced
        result = None
        try:
            if self._on_change is not None:
                result = self._on_change(
                    self.plan().distance_m, self._current_side())
        except Exception as exc:
            result = self._preview_exception_refusal(exc)
        self._apply_preview_result(result)
        return result

    def _keep_correction_focus(self, focused) -> None:
        if focused is self._reverse or focused is self._distance:
            focused.setFocus(Qt.FocusReason.OtherFocusReason)
            return
        editor = self._distance.lineEdit()
        if focused is editor and editor is not None:
            editor.setFocus(Qt.FocusReason.OtherFocusReason)
            return
        self._distance.setFocus(Qt.FocusReason.OtherFocusReason)

    def _is_accept_key(self, event) -> bool:
        return event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)

    def eventFilter(self, watched, event):
        if (event.type() == QEvent.Type.KeyPress
                and self._is_accept_key(event)
                and not self._closed):
            editor = self._distance.lineEdit()
            if watched is self._distance or watched is editor:
                self.accept()
                return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event):
        if self._is_accept_key(event):
            self.accept()
            event.accept()
            return
        super().keyPressEvent(event)

    def accept(self) -> None:
        if self._busy or self._closed:
            return
        self._busy = True
        focused = self.focusWidget()
        try:
            self._preview_timer.stop()
            try:
                result = self._emit_change()
            except Exception as exc:
                result = self._preview_exception_refusal(exc)
                self._apply_preview_result(result)
            if isinstance(result, Refusal):
                self._keep_correction_focus(focused)
                return
            super().accept()
        finally:
            self._busy = False

    def done(self, result: int) -> None:
        self._closed = True
        self._preview_timer.stop()
        super().done(result)

    def plan(self) -> OffsetPlan:
        return OffsetPlan(
            distance_m=float(self._distance.value()) * self._scale,
            side=self._current_side(),
        )

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            # Once every row has the new chrome font (Qt sends the change
            # to the dialog and its rows in no fixed order), as Fillet.
            QTimer.singleShot(0, self._fit_to_font)

    def _fit_to_font(self) -> None:
        # A shown dialog takes the size a fresh open at this font gets,
        # moved / clamped onto the screen (height only).
        fit_to_font(self)

    def _clamp_frame_to_available(self) -> None:
        clamp_frame_to_available(self)


def ask_offset(parent: Optional[QWidget], *, distance_m: float, side: str,
               unit: str = 'mm', on_change: Optional[Callable] = None):
    """Modal Offset Entities form. None if cancelled."""
    dialog = OffsetEntitiesDialog(
        parent, distance_m=distance_m, side=side, unit=unit,
        on_change=on_change)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.plan()
