"""
kenforma.ui.eqsp_dialog
=======================
The small Mark-as-EQ-SP form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.eqsp_place.EquallySpacedPlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_eqsp_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.eqsp_place import EquallySpacedPlacement


class EquallySpacedDialog(QDialog):
    """Face plus the Y14.5 §1.8.13 EQ SP note."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as EQ SP'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('eqspFaceNote')

        self._note = QLabel(
            'Adds equally_spaced=True to the last dimension on '
            'this face. The 3D overlay paints EQ SP '
            '(Y14.5 §1.8.13). An ordinate, baseline, chain, '
            'origin, or hole dimension is refused — those '
            'are not an equally-spaced note. Other furniture '
            'stays put: EQ SP composes with nX, TYP, THRU, '
            '× 45°, and the rest of the size / angle letters.')
        self._note.setWordWrap(True)
        self._note.setObjectName('eqspNote')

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

    def placement(self) -> Optional[EquallySpacedPlacement]:
        try:
            return EquallySpacedPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as EQ SP needs a named face.')
            return
        super().accept()


def ask_eqsp_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-EQ-SP form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.eqsp_place.EquallySpacedPlacement`.
    """
    dialog = EquallySpacedDialog(parent, face=face, title='Mark as EQ SP')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return EquallySpacedPlacement(face=face)
