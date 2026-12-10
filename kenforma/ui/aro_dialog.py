"""
kenforma.ui.aro_dialog
======================
The small Mark-as-arrows-outside form — the face
the menu just picked (chrome; it stays put). Not a
SolidWorks annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.aro_place.ArrowsOutsidePlacement`;
this widget only confirms the face. Tests that do
not need a dialog stub
``KenformaMainWindow._ask_aro_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.aro_place import ArrowsOutsidePlacement


class ArrowsOutsideDialog(QDialog):
    """Face plus the Y14.5 arrows-outside flag."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as arrows outside'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('aroFaceNote')

        self._note = QLabel(
            'Adds arrows_outside=True to the last '
            'DeclaredDimension on this face so a Y14.5 '
            '§1.7.6 arrows-outside form can be authored. '
            'The face must already carry a dimension — '
            'Declare dimension authors the size; this row '
            'authors the flag. The Drawings narrow-span '
            'furniture stays on Drawings; this chrome '
            'does not claim that glyph. Not a redo of '
            'Mark as datum MMC / LMC or Mark as diametral.')
        self._note.setWordWrap(True)
        self._note.setObjectName('aroNote')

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

    def placement(self) -> Optional[ArrowsOutsidePlacement]:
        try:
            return ArrowsOutsidePlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as arrows outside needs a named face.')
            return
        super().accept()


def ask_aro_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-arrows-outside form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.aro_place.ArrowsOutsidePlacement`.
    """
    dialog = ArrowsOutsideDialog(
        parent, face=face, title='Mark as arrows outside')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return ArrowsOutsidePlacement(face=face)
