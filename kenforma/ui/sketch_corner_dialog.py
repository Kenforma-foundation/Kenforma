"""Radius (fillet) or distance / angle (chamfer). Qt."""

from __future__ import annotations

import math

from PyQt6.QtCore import QEvent, Qt, QTimer
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame,
    QLabel, QScrollArea, QSizePolicy, QVBoxLayout,
)

from kenforma.ui._trimmed_spin import TrimmedDoubleSpinBox
from kenforma.ui.dialog_row_fit import clamp_frame_to_available
from kenforma.ui.form_gap import follow_chrome_gap
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_corner import (
    DEFAULT_ANGLE_RAD, CornerPlan, preview_polylines,
)
from kenforma.ui.sketch_emit import _M_PER_UNIT, _RAD_PER_UNIT

_EQUAL = 'Equal distance'
_TWO = 'Two distances'
_ANGLE = 'Distance and angle'
_LENGTH_MIN = 0.0001
_LENGTH_MAX = 1e6
# A metre file shows lengths in metres: 7 decimals keep 0.1 µm, so a
# millimetre-sized seed round-trips instead of rounding to 0.1 mm.
_METER_DECIMALS = 7
_METER_STEP = 0.001
_METER_MIN = 1e-7
_ANGLE_MIN_DEG = 0.0001
_ANGLE_MAX_DEG = 179.9999
#: Qt's QWIDGETSIZE_MAX (no screen: never wrap, never cap the note).
_QWIDGETSIZE_MAX = 16777215
#: Window-frame size assumed before the first show (the real frame is
#: read once the dialog is shown).
_FRAME_ALLOWANCE = 8


class SketchCornerDialog(QDialog):
    """One size field for a fillet; chamfer adds a mode and a second."""

    def __init__(self, parent=None, *, kind, distance_m, unit='mm',
                 angle_unit='degree', distance2_m=None, angle_rad=None,
                 on_change=None, walls=None):
        super().__init__(parent)
        self._kind = 'chamfer' if kind == 'chamfer' else 'fillet'
        self.setWindowTitle(
            'Sketch Chamfer' if self._kind == 'chamfer' else 'Sketch Fillet')
        self._unit = unit if unit in _M_PER_UNIT else 'mm'
        self._scale = _M_PER_UNIT[self._unit]
        # Copy reads micrometres as µm (U+00B5); source keeps ``um``.
        self._shown = ('\u00b5m' if self._unit == 'um' else
                       'm' if self._unit == 'meter' else self._unit)
        # ``meter`` or its alias ``m`` (``meter as m`` / ``import m``):
        # both are metres, so both get the 0.1 µm metre spin.
        meter = self._scale == 1.0
        self._len_decimals = _METER_DECIMALS if meter else 4
        self._len_step = _METER_STEP if meter else 0.5
        self._len_min = _METER_MIN if meter else _LENGTH_MIN
        self._angle_unit = angle_unit if angle_unit in _RAD_PER_UNIT else 'degree'
        self._angle_scale = _RAD_PER_UNIT[self._angle_unit]
        self._angle_mark = '°' if self._angle_unit == 'degree' else self._angle_unit
        self._on_change = on_change
        self._walls = tuple(walls or ())
        self._mode_was = None
        self._stored_d2 = float(distance_m) / self._scale
        self._stored_angle = DEFAULT_ANGLE_RAD / self._angle_scale
        if distance2_m is not None:
            self._stored_d2 = max(self._len_min, float(distance2_m) / self._scale)
        if angle_rad is not None:
            self._stored_angle = max(
                _LENGTH_MIN, float(angle_rad) / self._angle_scale)

        self._distance = _spin(
            'chamferDistance' if self._kind == 'chamfer' else 'filletRadius',
            float(distance_m) / self._scale, self._emit_change,
            decimals=self._len_decimals, lo=self._len_min, step=self._len_step)

        form = QFormLayout()
        follow_chrome_gap(form, self)
        first = (
            f'Distance 1 ({self._shown})' if self._kind == 'chamfer'
            else f'Radius ({self._shown})')
        self._first_caption = QLabel(first)
        form.addRow(self._first_caption, self._distance)

        self._mode = self._second = self._second_caption = self._flip = None
        if self._kind == 'chamfer':
            self._mode = QComboBox()
            self._mode.setObjectName('chamferMode')
            self._mode.addItems((_EQUAL, _TWO, _ANGLE))
            self._mode.setCurrentText(
                _ANGLE if angle_rad is not None else
                _TWO if distance2_m is not None else _EQUAL)
            self._mode.currentTextChanged.connect(self._sync_mode)
            form.addRow('Mode', self._mode)
            self._second = _spin(
                'chamferSecond', self._len_min, self._emit_change,
                decimals=self._len_decimals, lo=self._len_min,
                step=self._len_step)
            self._second_caption = QLabel('Second')
            self._second_caption.setMinimumWidth(
                self._second_caption.fontMetrics().horizontalAdvance(
                    f'Distance 2 ({self._shown})'))
            _retain_hidden(self._second)
            _retain_hidden(self._second_caption)
            form.addRow(self._second_caption, self._second)
            self._flip = QCheckBox('Flip')
            self._flip.setObjectName('chamferFlip')
            self._flip.toggled.connect(self._emit_change)
            _retain_hidden(self._flip)
            form.addRow(self._flip)

        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        self._limit = QLabel('')
        self._limit.setWordWrap(True)
        # The refusal note scrolls instead of pushing OK / Cancel off a
        # short screen; it never widens the dialog.
        self._limit_scroll = QScrollArea()
        self._limit_scroll.setObjectName('cornerNoteScroll')
        self._limit_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._limit_scroll.setWidgetResizable(True)
        self._limit_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._limit_scroll.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._limit_scroll.setWidget(self._limit)
        self._limit_scroll.setFixedHeight(self._empty_note_height())
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self._limit_scroll)
        layout.addWidget(self._buttons)
        self._form = form
        self._fit_form_to_screen()
        if self._kind == 'chamfer' and self._second is not None:
            self._pin_chamfer_minimum()
            # Open at the all-rows size, as main's adjustSize() did: the
            # first layout activation (in _fit_note) resets an unshown
            # dialog's minimum, so the minimum alone does not hold it.
            self.resize(self.minimumSize())
            self._sync_mode()
        self._emit_change()
        self._fit_note()

    def _pin_chamfer_minimum(self) -> None:
        # Mode switches must not jump the frame: the minimum is the size
        # with every row shown, taken at the current font.
        rows = (self._second, self._second_caption, self._flip)
        hidden = [w for w in rows if w is not None and w.isHidden()]
        for widget in hidden:
            widget.setVisible(True)
        self.setMinimumSize(0, 0)
        self.layout().activate()
        self.setMinimumSize(self.layout().totalSizeHint())
        for widget in hidden:
            widget.setVisible(False)

    def _available(self):
        screen = self.screen()
        return None if screen is None else screen.availableGeometry()

    def _chrome(self):
        frame = self.frameGeometry()
        dw, dh = frame.width() - self.width(), frame.height() - self.height()
        if not self.isVisible() or dw <= 0:
            dw = dh = _FRAME_ALLOWANCE
        return dw, dh

    def _fit_form_to_screen(self) -> None:
        # Captions sit beside their fields; when that width does not fit
        # the screen (Chamfer at 26 px: caption plus the "Distance and
        # angle" combo), every caption goes above its field instead, as
        # ClearDialogBase does. One policy for the whole form.
        form = self._form
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
        form.invalidate()
        # The outer layout caches the last (maybe wrapped) hint.
        self.layout().invalidate()
        available = self._available()
        need = self.layout().totalSizeHint().width()
        if available is not None and need > available.width() - self._chrome()[0]:
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        form.invalidate()
        self.layout().invalidate()

    def _empty_note_height(self) -> int:
        # One text line, as main's empty note row. Not sizeHint(): a
        # word-wrapped label that held text reports one pixel more.
        label = self._limit
        margins = label.contentsMargins()
        return (label.fontMetrics().height() + 2 * label.margin()
                + margins.top() + margins.bottom())

    def _fit_note(self) -> None:
        # The note gets the height its lines need at the dialog's width,
        # capped so the frame (OK / Cancel included) fits the screen; past
        # the cap it scrolls. Then the dialog takes that height.
        scroll = self._limit_scroll
        layout = self.layout()
        width = (layout.contentsRect().width() if self.isVisible()
                 else layout.totalSizeHint().width()
                 - layout.contentsMargins().left()
                 - layout.contentsMargins().right())
        # No note keeps the one empty line main always had, so the
        # dialog's resting size does not move.
        full = self._empty_note_height()
        if self._limit.text():
            full = max(full, self._limit.heightForWidth(max(1, width)))
        need = full
        available = self._available()
        if self._limit.text() and available is not None:
            scroll.setFixedHeight(0)
            layout.activate()
            rest = max(self.minimumHeight(), layout.totalMinimumSize().height())
            room = available.height() - self._chrome()[1] - rest
            need = max(0, min(need, room))
        # A bar only when the cap cut lines: a stale bar would narrow the
        # note and leave its last line below the fold.
        scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded if need < full
            else Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFixedHeight(need)
        layout.activate()
        if self.isVisible():
            self.resize(self.width(), max(
                self.minimumHeight(), layout.totalSizeHint().height()))
            clamp_frame_to_available(self)

    def _angle_spin_range(self):
        if self._angle_unit == 'degree':
            return _ANGLE_MIN_DEG, _ANGLE_MAX_DEG
        hi = math.pi / self._angle_scale
        return _LENGTH_MIN, max(_LENGTH_MIN, hi - _LENGTH_MIN)

    def _remember_second(self) -> None:
        if self._second is None or self._mode_was is None:
            return
        value = float(self._second.value())
        if self._mode_was == _TWO:
            self._stored_d2 = value
        elif self._mode_was == _ANGLE:
            self._stored_angle = value

    def _sync_mode(self, *_args) -> None:
        if self._second is None or self._mode is None:
            return
        self._remember_second()
        mode = self._mode.currentText()
        show_second = mode != _EQUAL
        self._second.setVisible(show_second)
        self._second_caption.setVisible(show_second)
        if self._flip is not None:
            self._flip.setVisible(show_second)
        if mode == _EQUAL:
            self._second_caption.setText('Second')
            self._second.blockSignals(True)
            self._second.setDecimals(self._len_decimals)
            self._second.setSingleStep(self._len_step)
            self._second.setRange(self._len_min, _LENGTH_MAX)
            self._second.blockSignals(False)
        elif mode == _ANGLE:
            self._second.setEnabled(True)
            self._second_caption.setText(f'Angle ({self._angle_mark})')
            lo, hi = self._angle_spin_range()
            # Signals off before the decimals/range change: a rounded or
            # clamped length must not be remembered as the user's value.
            self._second.blockSignals(True)
            self._second.setDecimals(4)
            self._second.setSingleStep(0.5)
            self._second.setRange(lo, hi)
            self._second.setValue(max(lo, min(hi, self._stored_angle)))
            self._second.blockSignals(False)
        else:
            self._second.setEnabled(True)
            self._second_caption.setText(f'Distance 2 ({self._shown})')
            self._second.blockSignals(True)
            self._second.setDecimals(self._len_decimals)
            self._second.setSingleStep(self._len_step)
            self._second.setRange(self._len_min, _LENGTH_MAX)
            self._second.setValue(max(
                self._len_min, min(_LENGTH_MAX, self._stored_d2)))
            self._second.blockSignals(False)
        self._mode_was = mode
        self._emit_change()

    def _emit_change(self, *_args) -> None:
        self._remember_second()
        if self._on_change is not None:
            self._on_change(self.plan())
        self._sync_ok()

    def _sync_ok(self) -> None:
        if getattr(self, '_buttons', None) is None:
            return
        ok = self._buttons.button(QDialogButtonBox.StandardButton.Ok)
        preview = None
        if len(self._walls) >= 2:
            preview = preview_polylines(self._walls[0], self._walls[1], self.plan())
        refused = isinstance(preview, Refusal)
        ok.setEnabled(not refused)
        text = str(preview) if refused else ''
        if text != self._limit.text():
            self._limit.setText(text)
            if self.isVisible():
                QTimer.singleShot(0, self._fit_note)

    def _chamfer_flip(self) -> bool:
        if self._kind != 'chamfer' or self._mode is None or self._flip is None:
            return False
        if self._mode.currentText() not in (_TWO, _ANGLE):
            return False
        return bool(self._flip.isChecked())

    def plan(self) -> CornerPlan:
        distance_m = float(self._distance.value()) * self._scale
        if self._kind != 'chamfer' or self._mode is None or self._second is None:
            return CornerPlan(kind='fillet', distance_m=distance_m)
        mode, second = self._mode.currentText(), float(self._second.value())
        flip = self._chamfer_flip()
        if mode == _ANGLE:
            return CornerPlan(kind='chamfer', distance_m=distance_m,
                              angle_rad=second * self._angle_scale, flip=flip)
        if mode == _TWO:
            return CornerPlan(kind='chamfer', distance_m=distance_m,
                              distance2_m=second * self._scale, flip=flip)
        return CornerPlan(kind='chamfer', distance_m=distance_m)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            # Once every row has the new chrome font (Qt sends the change
            # to the dialog and its rows in no fixed order), as Fillet.
            QTimer.singleShot(0, self._fit_to_font)

    def _fit_to_font(self) -> None:
        # A shown dialog takes the size a fresh open at this font gets:
        # captions beside or above fields, Chamfer's all-rows minimum at
        # the new font, the note's lines; then it moves / clamps onto the
        # screen (height only).
        if not self.isVisible():
            return
        self._fit_form_to_screen()
        if self._second is not None:
            self._pin_chamfer_minimum()
        else:
            self.setMinimumSize(0, 0)
        self.adjustSize()
        self._fit_note()
        clamp_frame_to_available(self)

    def _clamp_frame_to_available(self) -> None:
        clamp_frame_to_available(self)


def _retain_hidden(widget) -> None:
    policy = widget.sizePolicy()
    policy.setRetainSizeWhenHidden(True)
    widget.setSizePolicy(policy)


def _spin(name, value, on_change, *, decimals=4, lo=_LENGTH_MIN, step=0.5):
    box = TrimmedDoubleSpinBox()
    box.setObjectName(name)
    box.setDecimals(decimals); box.setRange(lo, _LENGTH_MAX)
    box.setSingleStep(step)
    box.setValue(max(lo, float(value)))
    box.valueChanged.connect(on_change)
    return box


def ask_corner(parent=None, **kwargs):
    """Modal Sketch Fillet / Sketch Chamfer form. None if cancelled."""
    dialog = SketchCornerDialog(parent, **kwargs)
    return dialog.plan() if dialog.exec() == QDialog.DialogCode.Accepted else None
