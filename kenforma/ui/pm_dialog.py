"""
kenforma.ui.pm_dialog
=====================
The small Mark-as-plus-minus form — the face the
menu just picked (chrome; it stays put) and the
bilateral band. Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.pm_place.PlusMinusPlacement`;
this widget only confirms the face and the band.
Tests that do not need a dialog stub
``KenformaMainWindow._ask_pm_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QVBoxLayout, QWidget,
)

from kenforma.ui.pm_place import DEFAULT_BAND, PlusMinusPlacement


class PlusMinusDialog(QDialog):
    """Face plus the bilateral PlusMinus band."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', plus_minus: float = DEFAULT_BAND,
                 title: str = 'Mark as plus-minus'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('pmFaceNote')

        self._plus_minus = QLineEdit()
        self._plus_minus.setPlaceholderText('Plus-minus (mm, ≥ 0)')
        self._plus_minus.setText(f'{float(plus_minus):g}')
        self._plus_minus.setObjectName('pmPlusMinus')

        self._note = QLabel(
            'Adds plus_minus=N * mm to the last DeclaredDimension '
            'on this face so the drawings stack inherits a '
            'PlusMinus band (#745 sheet / #751 OCC consume). '
            'The face must already carry a dimension — Declare '
            'dimension authors the size; this row authors the '
            'band. Magnitude ≥ 0; the ± sign is added at render '
            'time. basic, reference, or MAX / MIN on that call '
            'is refused — those forms do not stack with a band. '
            'limit= and ST compose: they need the band. Not a '
            'redo of #1217 hand toggle or #1203 FCF basic. '
            'DualBrep / CADFS parked; Decision 9 held.')
        self._note.setWordWrap(True)
        self._note.setObjectName('pmNote')

        form = QFormLayout()
        form.addRow('Face', self._face_note)
        form.addRow('Plus-minus (mm)', self._plus_minus)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _parsed_plus_minus(self):
        text = self._plus_minus.text().strip()
        if not text:
            return None
        try:
            value = float(text)
        except ValueError:
            return None
        if value < 0.0:
            return None
        return value

    def placement(self) -> Optional[PlusMinusPlacement]:
        plus_minus = self._parsed_plus_minus()
        if plus_minus is None:
            return None
        try:
            return PlusMinusPlacement(
                face=self._face or 'x', plus_minus=plus_minus)
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as plus-minus needs a named face and a '
                'magnitude ≥ 0.')
            return
        super().accept()


def ask_pm_place(parent: Optional[QWidget], face: str, *,
                 plus_minus: float = DEFAULT_BAND):
    """Modal Mark-as-plus-minus form. None if cancelled.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.pm_place.PlusMinusPlacement`.
    """
    dialog = PlusMinusDialog(
        parent, face=face, plus_minus=plus_minus,
        title='Mark as plus-minus')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return PlusMinusPlacement(face=face, plus_minus=got.plus_minus)
