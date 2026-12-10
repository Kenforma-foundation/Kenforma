"""
kenforma.ui.al_dialog
=====================
The small Mark-as-arc-length form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.al_place.ArcLengthPlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_al_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.al_place import ArcLengthPlacement


class ArcLengthDialog(QDialog):
    """Face plus the Y14.5 §1.8.11 arc-length note."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as arc length'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('alFaceNote')

        self._note = QLabel(
            'Adds arc_length=True to the last dimension on '
            'this face. The 3D overlay paints a circular-'
            'segment mark above the printed value (Y14.5 '
            '§1.8.11). An angular dimension is refused — '
            'that letters the included angle, not the '
            'length of an arc.')
        self._note.setWordWrap(True)
        self._note.setObjectName('alNote')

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

    def placement(self) -> Optional[ArcLengthPlacement]:
        try:
            return ArcLengthPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as arc length needs a named face.')
            return
        super().accept()


def ask_al_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-arc-length form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.al_place.ArcLengthPlacement`.
    """
    dialog = ArcLengthDialog(parent, face=face, title='Mark as arc length')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return ArcLengthPlacement(face=face)
