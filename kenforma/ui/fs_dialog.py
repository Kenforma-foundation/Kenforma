"""
kenforma.ui.fs_dialog
=====================
The small Mark-as-free-state form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.fs_place.FreeStatePlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_fs_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.fs_place import FreeStatePlacement


class FreeStateDialog(QDialog):
    """Face plus the Y14.5 Ⓕ note."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as free state'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('fsFaceNote')

        self._note = QLabel(
            'Adds free_state=True to the last size or angle '
            'dimension on this face so the 3D overlay paints '
            'Ⓕ (Y14.5 free-state). '
            'Declare dimension still writes the size without '
            'the note (#1046). An ordinate, baseline, '
            'chain, origin, or hole dimension is refused — '
            'those are not a free-state note. Other furniture '
            'stays put: Ⓕ composes with Ⓔ, nX, TYP, EQ SP, '
            '◎, THRU, ST, ±, and the rest of the size '
            'letters. An angle is allowed. Independency Ⓘ '
            'and an FCF-cell Ⓕ stay later.')
        self._note.setWordWrap(True)
        self._note.setObjectName('fsNote')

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

    def placement(self) -> Optional[FreeStatePlacement]:
        try:
            return FreeStatePlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as free state needs a named face.')
            return
        super().accept()


def ask_fs_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-free-state form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.fs_place.FreeStatePlacement`.
    """
    dialog = FreeStateDialog(parent, face=face, title='Mark as free state')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return FreeStatePlacement(face=face)
