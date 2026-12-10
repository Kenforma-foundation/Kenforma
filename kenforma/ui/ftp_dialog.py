"""
kenforma.ui.ftp_dialog
======================
The small Mark-as-FCF-tangent-plane form — the
face the menu just picked (chrome; it stays put). Not
a SolidWorks annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.ftp_place.FcfTangentPlanePlacement`;
this widget only confirms the face. Tests that do not
need a dialog stub ``KenformaMainWindow._ask_ftp_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.ftp_place import FcfTangentPlanePlacement


class FcfTangentPlaneDialog(QDialog):
    """Face plus the FCF/tolerance tangent-plane flag."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '',
                 title: str = 'Mark as FCF tangent plane'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('ftpFaceNote')

        self._note = QLabel(
            'Adds tangent_plane=True to the last tolerance on '
            'this face so FCF/tolerance tangent plane can be '
            'authored. The face must already carry a '
            'tolerance — Declare tolerance authors the frame; '
            'this row authors the flag. Mark as tangent '
            'plane still writes the size-or-angle form '
            '(#1069). Drawings D7 FCF tangent-plane furniture '
            'is the sibling seat; this chrome does not claim '
            'that glyph. Other furniture stays put: the flag '
            'composes with datums=, composite=, translation=, '
            'unequally_disposed=, and present_at. Not a redo '
            'of #1069 Mark as tangent plane or #1166 FCF '
            'unequally disposed offset. DualBrep / CADFS '
            'parked; Decision 9 held.')
        self._note.setWordWrap(True)
        self._note.setObjectName('ftpNote')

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

    def placement(self) -> Optional[FcfTangentPlanePlacement]:
        try:
            return FcfTangentPlanePlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as FCF tangent plane needs a named face.')
            return
        super().accept()


def ask_ftp_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-FCF-tangent-plane form. None if cancelled.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.ftp_place.FcfTangentPlanePlacement`.
    """
    dialog = FcfTangentPlaneDialog(
        parent, face=face, title='Mark as FCF tangent plane')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return FcfTangentPlanePlacement(face=face)
