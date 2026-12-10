"""
kenforma.ui.revolve_dialog
==========================
The small Edit-revolve form — angle, optional Direction 2, optional
Thin feature, plus the sketch / axis the call already names (chrome;
they stay put). Not a SolidWorks Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.feature_edit.RevolveEdit`; this widget collects
the angle and the two optional kwargs. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_revolve_edit``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QVBoxLayout, QWidget,
)

from kenforma.ui._numeric_text import decimal_comma_hint
from kenforma.ui.fillet_dialog import (
    _apply_wrapping_note_policy, _fit_wrapping_note,
)
from kenforma.ui.form_gap import follow_chrome_gap
from kenforma.ui.product_revolve import _parse_user_number


class RevolveDialog(QDialog):
    """Angle, Direction 2, and Thin feature, pre-filled from the file."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 unit: str = 'degree', angle: Optional[float] = None,
                 sketch: str = '', axis: str = '',
                 angle2: Optional[float] = None,
                 thin: Optional[float] = None,
                 thin_unit: str = 'mm',
                 title: str = 'Edit revolve'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._unit = unit
        self._thin_unit = thin_unit or 'mm'

        from kenforma.ui.feature_edit import (
            format_revolve_axis, format_revolve_sketch,
        )
        self._sketch = QLabel(format_revolve_sketch(sketch))
        self._sketch.setWordWrap(True)
        self._sketch.setObjectName('revolveSketchNote')
        self._sketch.setTextFormat(Qt.TextFormat.PlainText)

        self._axis = QLabel(format_revolve_axis(axis))
        self._axis.setWordWrap(True)
        self._axis.setObjectName('revolveAxisNote')
        self._axis.setTextFormat(Qt.TextFormat.PlainText)

        self._angle = QLineEdit()
        self._angle.setPlaceholderText(f'Angle ({unit})')
        if angle is not None:
            self._angle.setText(f'{angle:g}')

        self._dir2 = QCheckBox('Direction 2')
        self._dir2.setObjectName('revolveDirection2')
        self._angle2 = QLineEdit()
        self._angle2.setObjectName('revolveAngle2')
        self._angle2.setPlaceholderText(f'Angle ({unit})')
        if angle2 is not None:
            self._angle2.setText(f'{angle2:g}')
            self._dir2.setChecked(True)
        self._angle2.setEnabled(self._dir2.isChecked())
        self._dir2.toggled.connect(self._angle2.setEnabled)

        self._thin_box = QCheckBox('Thin feature')
        self._thin_box.setObjectName('revolveThinFeature')
        self._thin = QLineEdit()
        self._thin.setObjectName('revolveThin')
        self._thin.setPlaceholderText(f'Thickness ({self._thin_unit})')
        if thin is not None:
            self._thin.setText(f'{thin:g}')
            self._thin_box.setChecked(True)
        self._thin.setEnabled(self._thin_box.isChecked())
        self._thin_box.toggled.connect(self._thin.setEnabled)

        self._note = QLabel('')
        self._note.setWordWrap(True)
        self._note.setObjectName('revolveAngleNote')
        _apply_wrapping_note_policy(self._note)
        self._fitting_note = False

        form = QFormLayout()
        follow_chrome_gap(form, self)
        form.addRow('Sketch', self._sketch)
        form.addRow('Axis', self._axis)
        form.addRow(f'Angle ({unit})', self._angle)
        form.addRow(self._dir2, self._angle2)
        form.addRow(self._thin_box, self._thin)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._ensure_note_height()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._ensure_note_height()

    def _set_note(self, text: str) -> None:
        self._note.setText(text)
        self._ensure_note_height()

    def _ensure_note_height(self) -> None:
        _fit_wrapping_note(self, self._note)

    def direction2_on(self) -> bool:
        return bool(self._dir2.isChecked())

    def thin_on(self) -> bool:
        return bool(self._thin_box.isChecked())

    def angle_magnitude(self) -> Optional[float]:
        return self._positive_magnitude(self._angle)

    def angle2_magnitude(self) -> Optional[float]:
        if not self.direction2_on():
            return None
        return self._positive_magnitude(self._angle2)

    def thin_magnitude(self) -> Optional[float]:
        if not self.thin_on():
            return None
        return self._positive_magnitude(self._thin)

    def _positive_magnitude(self, field: QLineEdit) -> Optional[float]:
        return _parse_user_number(field.text(), positive=True)

    def accept(self) -> None:
        from kenforma.ui.feature_edit import (
            REVOLVE_ANGLE2_NOT_POSITIVE,
            REVOLVE_THIN_NOT_POSITIVE,
            revolve_edit_refusal,
            RevolveEdit,
        )

        if self.angle_magnitude() is None:
            hint = decimal_comma_hint(self._angle.text())
            self._set_note(
                hint or f'Revolve needs an angle in {self._unit}.')
            return
        if self.direction2_on() and self.angle2_magnitude() is None:
            hint = decimal_comma_hint(self._angle2.text())
            self._set_note(hint or REVOLVE_ANGLE2_NOT_POSITIVE)
            return
        if self.thin_on() and self.thin_magnitude() is None:
            hint = decimal_comma_hint(self._thin.text())
            self._set_note(hint or REVOLVE_THIN_NOT_POSITIVE)
            return
        probe = RevolveEdit(
            name='revolve',
            angle=self.angle_magnitude(),
            angle_unit=self._unit,
            angle2=self.angle2_magnitude(),
            thin=self.thin_magnitude(),
            thin_unit=self._thin_unit,
        )
        refused = revolve_edit_refusal(probe)
        if refused:
            self._set_note(refused)
            return
        super().accept()


def ask_revolve_edit(parent: Optional[QWidget], edit, *, unit: str = 'degree'):
    """Modal form, pre-filled. None if the user cancels.

    ``edit`` is a :class:`~kenforma.ui.feature_edit.RevolveEdit`. The
    returned record keeps the feature's name, call kind, sketch, and
    axis; the form collects angle, optional ``angle2``, and optional
    ``thin``.
    """
    from kenforma.ui.feature_edit import RevolveEdit

    dialog = RevolveDialog(
        parent,
        unit=unit or getattr(edit, 'angle_unit', 'degree') or 'degree',
        angle=getattr(edit, 'angle', None),
        sketch=getattr(edit, 'sketch', '') or '',
        axis=getattr(edit, 'axis', '') or '',
        angle2=getattr(edit, 'angle2', None),
        thin=getattr(edit, 'thin', None),
        thin_unit=getattr(edit, 'thin_unit', None) or 'mm',
        title=f"Edit {getattr(edit, 'name', 'revolve')}",
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return RevolveEdit(
        name=edit.name,
        angle=dialog.angle_magnitude(),
        call_kind=getattr(edit, 'call_kind', 'revolve'),
        angle_unit=getattr(edit, 'angle_unit', 'degree'),
        sketch=getattr(edit, 'sketch', '') or '',
        axis=getattr(edit, 'axis', '') or '',
        angle2=dialog.angle2_magnitude(),
        thin=dialog.thin_magnitude(),
        thin_unit=dialog._thin_unit,
    )
