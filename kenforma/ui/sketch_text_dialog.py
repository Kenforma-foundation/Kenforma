"""
kenforma.ui.sketch_text_dialog
==============================
Sketch Text form: content, height, font, angle, along-curve, construction.

Qt. Tests stub ``KenformaMainWindow._ask_sketch_text``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QEvent, QTimer
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
    QLineEdit, QVBoxLayout, QWidget,
)

from kenforma.sketch._entities_text import MSG_EMPTY, MSG_HEIGHT
from kenforma.ui._trimmed_spin import TrimmedDoubleSpinBox
from kenforma.ui.dialog_row_fit import clamp_frame_to_available, fit_to_font
from kenforma.ui.form_gap import follow_chrome_gap
from kenforma.ui.sketch_emit import (
    DEFAULT_FONT, DEFAULT_TEXT_HEIGHT_M, TEXT_FONTS, _M_PER_UNIT,
    refuse_text_params,
)

WINDOW_TITLE = 'Sketch Text'
_FONT_PICKER_NOTE = (
    'This picker uses bundled DejaVu Sans fonts for consistent results '
    'across machines.')
_LENGTH_MAX = 1e6
_ANGLE_MIN = -360.0
_ANGLE_MAX = 360.0


class SketchTextDialog(QDialog):
    """Content, height in the file's unit, font, angle, along, construction."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 text: str = '', height_m: float = DEFAULT_TEXT_HEIGHT_M,
                 unit: str = 'mm', font: str = DEFAULT_FONT,
                 angle: float = 0.0, along: str = '',
                 construction: bool = False):
        super().__init__(parent)
        self.setWindowTitle(WINDOW_TITLE)
        self._unit = unit if unit in _M_PER_UNIT else 'mm'
        self._scale = _M_PER_UNIT[self._unit]
        # Copy reads micrometres as µm (U+00B5); source keeps ``um``.
        self._shown = ('\u00b5m' if self._unit == 'um' else
                       'm' if self._unit == 'meter' else self._unit)
        # ``meter`` or its alias ``m``: both are metres.
        meter = self._scale == 1.0

        self._content = QLineEdit()
        self._content.setObjectName('textContent')
        self._content.setText(str(text or ''))

        self._height = TrimmedDoubleSpinBox()
        self._height.setObjectName('textHeight')
        # A metre file: 7 decimals keep 0.1 µm, so a millimetre seed
        # round-trips instead of rounding to 0.1 mm.
        self._height.setDecimals(7 if meter else 4)
        self._height.setMinimum(0.0)
        self._height.setMaximum(_LENGTH_MAX)
        self._height.setSingleStep(0.001 if meter else 0.5)
        self._height.setValue(max(0.0, float(height_m) / self._scale))

        self._font = QComboBox()
        self._font.setObjectName('textFont')
        for name in TEXT_FONTS:
            self._font.addItem(name)
        chosen = font if font in TEXT_FONTS else DEFAULT_FONT
        self._font.setCurrentText(chosen)

        self._font_note = QLabel(_FONT_PICKER_NOTE)
        self._font_note.setObjectName('textFontNote')
        self._font_note.setWordWrap(True)
        self._font_note.setAccessibleName(_FONT_PICKER_NOTE)
        font_field = QWidget()
        font_col = QVBoxLayout(font_field)
        font_col.setContentsMargins(0, 0, 0, 0)
        font_col.addWidget(self._font)
        font_col.addWidget(self._font_note)

        self._angle = TrimmedDoubleSpinBox()
        self._angle.setObjectName('textAngle')
        self._angle.setDecimals(4)
        self._angle.setMinimum(_ANGLE_MIN)
        self._angle.setMaximum(_ANGLE_MAX)
        self._angle.setSingleStep(5.0)
        self._angle.setValue(float(angle or 0.0))

        self._along = QLineEdit()
        self._along.setObjectName('textAlong')
        self._along.setPlaceholderText('Along curve')
        self._along.setText(str(along or ''))

        self._construction = QCheckBox('Construction')
        self._construction.setObjectName('textConstruction')
        self._construction.setChecked(bool(construction))

        self._message = QLabel()
        self._message.setObjectName('textMessage')
        self._message.setWordWrap(True)
        self._message.hide()

        form = QFormLayout()
        follow_chrome_gap(form, self)
        form.setObjectName('sketchTextForm')
        form.addRow('Text', self._content)
        form.addRow(f'Height ({self._shown})', self._height)
        form.addRow('Font', font_field)
        font_label = form.labelForField(font_field)
        if font_label is not None:
            font_label.setBuddy(self._font)
        form.addRow('Angle (°)', self._angle)
        form.addRow('Along curve', self._along)
        form.addRow(self._construction)

        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        self._ok = self._buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self._message)
        layout.addWidget(self._buttons)

        self._content.textChanged.connect(self._sync_ok)
        self._height.valueChanged.connect(self._sync_ok)
        self._along.textChanged.connect(self._sync_ok)
        self._sync_ok()

    def params(self) -> dict:
        along = self._along.text().strip()
        return {
            'text': self._content.text(),
            'at': getattr(self, '_at', (0.0, 0.0)),
            'height': float(self._height.value()) * self._scale,
            'font': self._font.currentText() or DEFAULT_FONT,
            'angle': float(self._angle.value()),
            'along': along or None,
            'construction': bool(self._construction.isChecked()),
            'unit': self._unit,
            'name': getattr(self, '_name', None),
        }

    def _sync_ok(self, *_args) -> None:
        if self._ok is None:
            return
        payload = self.params()
        refused = refuse_text_params(payload)
        empty = not str(payload.get('text') or '')
        zero = float(payload.get('height') or 0.0) <= 0.0
        # Along-curve needs the live sketch; the window refuses on OK.
        if empty:
            refused_msg = MSG_EMPTY
        elif zero:
            refused_msg = MSG_HEIGHT
        else:
            refused_msg = refused.message if refused is not None else ''
        self._message.setText(refused_msg)
        self._message.setVisible(bool(refused_msg))
        self._ok.setEnabled(not empty and not zero)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            # Once every row has the new chrome font (Qt sends the change
            # to the dialog and its rows in no fixed order), as Fillet.
            QTimer.singleShot(0, self._fit_to_font)

    def _fit_to_font(self) -> None:
        # A shown dialog takes the size a fresh open at this font gets,
        # moved / clamped onto the screen (both axes).
        fit_to_font(
            self, reset_minimum=True, clamp_width=True, activate=True)

    def _clamp_frame_to_available(self) -> None:
        clamp_frame_to_available(
            self, reset_minimum=True, clamp_width=True, activate=True)


def ask_text(parent: Optional[QWidget] = None, **kwargs):
    """Modal Sketch Text form. None if cancelled."""
    at = kwargs.pop('at', (0.0, 0.0))
    name = kwargs.pop('name', None)
    dialog = SketchTextDialog(parent, **kwargs)
    dialog._at = at
    dialog._name = name
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.params()
