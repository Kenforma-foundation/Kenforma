"""
kenforma.ui.dia_dialog
======================
The small Mark-as-diametral form — the face the
menu just picked (chrome; it stays put). Not a
SolidWorks annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.dia_place.DiametralPlacement`;
this widget only confirms the face. Tests that do
not need a dialog stub
``KenformaMainWindow._ask_dia_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.dia_place import DiametralPlacement


class DiametralDialog(QDialog):
    """Face plus the Y14.5 diametral-zone flag."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as diametral'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('diaFaceNote')

        self._note = QLabel(
            'Adds diametral=True to the last FCF zone on this '
            'face so a Y14.5 diametral (⌀) tolerance zone can '
            'be authored. The face must already carry a '
            'tolerance — Declare tolerance authors the frame; '
            'this row authors the zone prefix. Position, '
            'concentricity, and axis straightness take a '
            'diametral zone; other characteristics are refused. '
            'The Drawings ⌀ furniture stays on Drawings; this '
            'chrome does not claim that glyph. Not a redo of '
            'Mark as MMC / LMC or Mark as average.')
        self._note.setWordWrap(True)
        self._note.setObjectName('diaNote')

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

    def placement(self) -> Optional[DiametralPlacement]:
        try:
            return DiametralPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as diametral needs a named face.')
            return
        super().accept()


def ask_dia_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-diametral form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.dia_place.DiametralPlacement`.
    """
    dialog = DiametralDialog(
        parent, face=face, title='Mark as diametral')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return DiametralPlacement(face=face)
