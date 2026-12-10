"""
kenforma.ui.frf_dialog
======================
The small Mark-as-FCF-reference form — the
face the menu just picked (chrome; it stays put). Not
a SolidWorks annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.frf_place.FcfReferencePlacement`;
this widget only confirms the face. Tests that do not
need a dialog stub ``KenformaMainWindow._ask_frf_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.frf_place import FcfReferencePlacement


class FcfReferenceDialog(QDialog):
    """Face plus the FCF/tolerance reference flag."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '',
                 title: str = 'Mark as FCF reference'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('frfFaceNote')

        self._note = QLabel(
            'Adds reference=True to the last tolerance on '
            'this face so FCF/tolerance reference can be '
            'authored. The face must already carry a '
            'tolerance — Declare tolerance authors the frame; '
            'this row authors the flag. Mark as reference '
            'still writes the size-or-location form '
            '(#1091). Drawings D7 FCF reference furniture '
            'is the sibling seat; this chrome does not claim '
            'that glyph. Other furniture stays put: the flag '
            'composes with datums=, composite=, translation=, '
            'unequally_disposed=, tangent_plane=, derived=, '
            'unit_basis=, average=, and present_at. Not a redo '
            'of #1091 Mark as reference or #1192 FCF '
            'average. DualBrep / CADFS parked; '
            'Decision 9 held.')
        self._note.setWordWrap(True)
        self._note.setObjectName('frfNote')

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

    def placement(self) -> Optional[FcfReferencePlacement]:
        try:
            return FcfReferencePlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as FCF reference needs a named face.')
            return
        super().accept()


def ask_frf_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-FCF-reference form. None if cancelled.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.frf_place.FcfReferencePlacement`.
    """
    dialog = FcfReferenceDialog(
        parent, face=face, title='Mark as FCF reference')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return FcfReferencePlacement(face=face)
