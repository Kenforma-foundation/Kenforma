"""
kenforma.ui.ub_dialog
=====================
The small Mark-as-unit-basis form — the face the
menu just picked (chrome; it stays put). Not a SolidWorks
annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.ub_place.UnitBasisPlacement`;
this widget only confirms the face. Tests that do not
need a dialog stub ``KenformaMainWindow._ask_ub_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.ub_place import UnitBasisPlacement


class UnitBasisDialog(QDialog):
    """Face plus the Y14.5 unit-basis flag."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as unit-basis'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('ubFaceNote')

        self._note = QLabel(
            'Adds unit_basis=True to the last size or location '
            'dimension on this face so a Y14.5 unit-basis (UB) '
            'size or location can be authored. '
            'The face must already carry a dimension — Declare '
            'dimension authors the size; this row authors the flag. '
            'An angle is refused — unit basis comes from a '
            'size or location. A reference dimension is refused — '
            'informational parentheses are not a size to put on a '
            'unit basis. The Drawings unit-basis furniture stays on '
            'Drawings Wave 176; this chrome does not claim that '
            'glyph.')
        self._note.setWordWrap(True)
        self._note.setObjectName('ubNote')

        form = QFormLayout()
        form.addRow('Face', self._face_note)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def placement(self) -> Optional[UnitBasisPlacement]:
        try:
            return UnitBasisPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as unit-basis needs a named face.')
            return
        super().accept()


def ask_ub_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-unit-basis form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.ub_place.UnitBasisPlacement`.
    """
    dialog = UnitBasisDialog(
        parent, face=face, title='Mark as unit-basis')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return UnitBasisPlacement(face=face)
