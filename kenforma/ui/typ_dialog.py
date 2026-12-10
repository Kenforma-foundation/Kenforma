"""
kenforma.ui.typ_dialog
======================
The small Mark-as-TYP form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.typ_place.TypicalPlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_typ_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.typ_place import TypicalPlacement


class TypicalDialog(QDialog):
    """Face plus the Y14.5 §1.8.13 TYP note."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as TYP'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('typFaceNote')

        self._note = QLabel(
            'Adds typical=True to the last dimension on '
            'this face. The 3D overlay paints TYP '
            '(Y14.5 §1.8.13). An ordinate, baseline, chain, '
            'origin, or hole dimension is refused — those '
            'are not a typical-feature note. Other furniture '
            'stays put: TYP composes with nX, THRU, × 45°, '
            'and the rest of the size / angle letters.')
        self._note.setWordWrap(True)
        self._note.setObjectName('typNote')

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

    def placement(self) -> Optional[TypicalPlacement]:
        try:
            return TypicalPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as TYP needs a named face.')
            return
        super().accept()


def ask_typ_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-TYP form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.typ_place.TypicalPlacement`.
    """
    dialog = TypicalDialog(parent, face=face, title='Mark as TYP')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return TypicalPlacement(face=face)
