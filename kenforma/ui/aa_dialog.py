"""
kenforma.ui.aa_dialog
=====================
The small Mark-as-all-around form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.aa_place.AllAroundPlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_aa_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.aa_place import AllAroundPlacement


class AllAroundDialog(QDialog):
    """Face plus the Y14.5 §3.3.17 ↻ note."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as all around'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('aaFaceNote')

        self._note = QLabel(
            'Adds all_around=True to the last dimension on '
            'this face. The 3D overlay paints ↻ and the '
            'circle on the leader elbow (Y14.5 §3.3.17). An '
            'ordinate, baseline, chain, origin, or hole '
            'dimension is refused — those are not an '
            'all-around note. Other furniture stays put: ↻ '
            'composes with nX, TYP, THRU, EQ SP, CF, ↔, '
            '× 45°, and the rest of the size / angle '
            'letters. The all-over double circle '
            '(Y14.5 §3.3.18) sits beside this '
            'single circle when all_over=True.')
        self._note.setWordWrap(True)
        self._note.setObjectName('aaNote')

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

    def placement(self) -> Optional[AllAroundPlacement]:
        try:
            return AllAroundPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as all around needs a named face.')
            return
        super().accept()


def ask_aa_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-all-around form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.aa_place.AllAroundPlacement`.
    """
    dialog = AllAroundDialog(parent, face=face, title='Mark as all around')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return AllAroundPlacement(face=face)
