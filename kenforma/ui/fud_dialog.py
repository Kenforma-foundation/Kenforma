"""
kenforma.ui.fud_dialog
======================
The small Mark-as-FCF-unequally-disposed form — the
face the menu just picked (chrome; it stays put). Not
a SolidWorks annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.fud_place.FcfUnequallyDisposedPlacement`;
this widget only confirms the face. Tests that do not
need a dialog stub ``KenformaMainWindow._ask_fud_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.fud_place import FcfUnequallyDisposedPlacement


class FcfUnequallyDisposedDialog(QDialog):
    """Face plus the FCF/tolerance unequally-disposed flag."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '',
                 title: str = 'Mark as FCF unequally disposed'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('fudFaceNote')

        self._note = QLabel(
            'Adds unequally_disposed=True to the last tolerance on '
            'this face so FCF/tolerance unequally disposed can be '
            'authored. The face must already carry a '
            'tolerance — Declare tolerance authors the frame; '
            'this row authors the flag. Mark as unequally '
            'disposed still writes the size-or-angle form '
            '(#1074). Mark as unequally disposed offset still '
            'writes the amount after U (#1154). D7 FCF-cell U '
            'already ships (#1156); this chrome does not claim '
            'that glyph. Other furniture stays put: the flag '
            'composes with datums=, composite=, tangent_plane=, '
            'translation=, and present_at. Not a redo of #1085 '
            'FCF translation. DualBrep / CADFS parked; '
            'Decision 9 held.')
        self._note.setWordWrap(True)
        self._note.setObjectName('fudNote')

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

    def placement(self) -> Optional[FcfUnequallyDisposedPlacement]:
        try:
            return FcfUnequallyDisposedPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as FCF unequally disposed needs a named face.')
            return
        super().accept()


def ask_fud_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-FCF-unequally-disposed form. None if cancelled.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.fud_place.FcfUnequallyDisposedPlacement`.
    """
    dialog = FcfUnequallyDisposedDialog(
        parent, face=face, title='Mark as FCF unequally disposed')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return FcfUnequallyDisposedPlacement(face=face)
