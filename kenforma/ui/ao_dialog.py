"""
kenforma.ui.ao_dialog
=====================
The small Mark-as-all-over form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.ao_place.AllOverPlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_ao_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.ao_place import AllOverPlacement


class AllOverDialog(QDialog):
    """Face plus the Y14.5 §3.3.18 ◎ note."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as all over'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('aoFaceNote')

        self._note = QLabel(
            'Adds all_over=True to the last dimension on '
            'this face. The 3D overlay paints ◎ '
            '(Y14.5 §3.3.18). An ordinate, baseline, chain, '
            'origin, or hole dimension is refused — those '
            'are not an all-over note. Other furniture '
            'stays put: ◎ composes with nX, TYP, THRU, '
            'EQ SP, CF, ↔, ↻, × 45°, and the rest of the size / '
            'angle letters. The 3D overlay also paints the '
            'double circle on the leader elbow.')
        self._note.setWordWrap(True)
        self._note.setObjectName('aoNote')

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

    def placement(self) -> Optional[AllOverPlacement]:
        try:
            return AllOverPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as all over needs a named face.')
            return
        super().accept()


def ask_ao_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-all-over form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.ao_place.AllOverPlacement`.
    """
    dialog = AllOverDialog(parent, face=face, title='Mark as all over')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return AllOverPlacement(face=face)
