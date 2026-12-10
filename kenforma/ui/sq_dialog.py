"""
kenforma.ui.sq_dialog
=====================
The small Mark-as-square form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.sq_place.SquarePlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_sq_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.sq_place import SquarePlacement


class SquareDialog(QDialog):
    """Face plus the Y14.5 §6.3.16 square-size note."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as square'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('sqFaceNote')

        self._note = QLabel(
            'Adds square=True to the last dimension on '
            'this face. The 3D overlay paints □ '
            '(Y14.5 §6.3.16). A diameter, radial, angular, '
            'ordinate, baseline, chain, origin, or hole '
            'dimension is refused — those are not a '
            'square size. A spherical size and a '
            'controlled radius are refused too: S⌀ / SR '
            'and CR are different letters from □.')
        self._note.setWordWrap(True)
        self._note.setObjectName('sqNote')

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

    def placement(self) -> Optional[SquarePlacement]:
        try:
            return SquarePlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as square needs a named face.')
            return
        super().accept()


def ask_sq_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-square form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.sq_place.SquarePlacement`.
    """
    dialog = SquareDialog(parent, face=face, title='Mark as square')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return SquarePlacement(face=face)
