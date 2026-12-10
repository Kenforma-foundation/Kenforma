"""
kenforma.ui.apm_dialog
======================
The small Mark-as-asymmetric-plus/minus form — the
face the menu just picked (chrome; it stays put)
and the plus / minus bands. Not a SolidWorks
annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.apm_place.AsymPlusMinusPlacement`;
this widget only confirms the face and the two
magnitudes. Tests that do not need a dialog stub
``KenformaMainWindow._ask_apm_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QVBoxLayout, QWidget,
)

from kenforma.ui.apm_place import (
    DEFAULT_MINUS, DEFAULT_PLUS, AsymPlusMinusPlacement,
)


class AsymPlusMinusDialog(QDialog):
    """Face plus the asymmetric PlusMinus bands."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', plus: float = DEFAULT_PLUS,
                 minus: float = DEFAULT_MINUS,
                 title: str = 'Mark as asymmetric plus/minus'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('apmFaceNote')

        self._plus = QLineEdit()
        self._plus.setPlaceholderText('Plus (mm, ≥ 0)')
        self._plus.setText(f'{float(plus):g}')
        self._plus.setObjectName('apmPlus')

        self._minus = QLineEdit()
        self._minus.setPlaceholderText('Minus (mm, ≥ 0)')
        self._minus.setText(f'{float(minus):g}')
        self._minus.setObjectName('apmMinus')

        self._note = QLabel(
            'Adds plus=N * mm, minus=M * mm to the last '
            'DeclaredDimension on this face so the drawings '
            'stack inherits an asymmetric PlusMinus band '
            '(#745 sheet / #751 OCC consume). The face must '
            'already carry a dimension — Declare dimension '
            'authors the size; this row authors the band. '
            'Magnitudes ≥ 0; the sign is added at render '
            'time. basic, reference, or MAX / MIN on that '
            'call is refused — those forms do not stack '
            'with a band. A call that already carries '
            'plus_minus= / plus= / minus= is refused — '
            'the kernel holds one band. limit= and ST '
            'compose: they need the band. Not a redo of '
            '#1225 plus-minus, #1217 hand toggle, or '
            '#1203 FCF basic. DualBrep / CADFS parked; '
            'Decision 9 held.')
        self._note.setWordWrap(True)
        self._note.setObjectName('apmNote')

        form = QFormLayout()
        form.addRow('Face', self._face_note)
        form.addRow('Plus (mm)', self._plus)
        form.addRow('Minus (mm)', self._minus)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _parsed_band(self, field):
        text = field.text().strip()
        if not text:
            return None
        try:
            value = float(text)
        except ValueError:
            return None
        if value < 0.0:
            return None
        return value

    def placement(self) -> Optional[AsymPlusMinusPlacement]:
        plus = self._parsed_band(self._plus)
        minus = self._parsed_band(self._minus)
        if plus is None or minus is None:
            return None
        try:
            return AsymPlusMinusPlacement(
                face=self._face or 'x', plus=plus, minus=minus)
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as asymmetric plus/minus needs a named '
                'face and plus= / minus= magnitudes ≥ 0.')
            return
        super().accept()


def ask_apm_place(parent: Optional[QWidget], face: str, *,
                  plus: float = DEFAULT_PLUS,
                  minus: float = DEFAULT_MINUS):
    """Modal Mark-as-asymmetric-plus/minus form. None if cancelled.

    The face stays put. The returned record is an
    :class:`~kenforma.ui.apm_place.AsymPlusMinusPlacement`.
    """
    dialog = AsymPlusMinusDialog(
        parent, face=face, plus=plus, minus=minus,
        title='Mark as asymmetric plus/minus')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return AsymPlusMinusPlacement(
        face=face, plus=got.plus, minus=got.minus)
