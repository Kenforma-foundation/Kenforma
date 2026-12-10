"""
kenforma.ui.ref_dialog
======================
The small Mark-as-reference form — the face the
menu just picked (chrome; it stays put). Not a SolidWorks
annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.ref_place.ReferencePlacement`;
this widget only confirms the face. Tests that do not
need a dialog stub ``KenformaMainWindow._ask_ref_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.ref_place import ReferencePlacement


class ReferenceDialog(QDialog):
    """Face plus the Y14.5 §1.7.6 informational flag."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as reference'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('refFaceNote')

        self._note = QLabel(
            'Adds reference=True to the last dimension on '
            'this face so Y14.5 §1.7.6 informational '
            'parentheses can be authored. The face must '
            'already carry a dimension — Declare dimension '
            'authors the size; this row authors the flag. '
            'A plus-minus band, basic, limit, not-to-scale, '
            'MAX / MIN, or ST on that call is refused — '
            'those forms do not stack with reference. '
            'D7 sheet parentheses stay on Drawings Wave 173; '
            'this chrome does not claim that glyph.')
        self._note.setWordWrap(True)
        self._note.setObjectName('refNote')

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

    def placement(self) -> Optional[ReferencePlacement]:
        try:
            return ReferencePlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as reference needs a named face.')
            return
        super().accept()


def ask_ref_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-reference form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.ref_place.ReferencePlacement`.
    """
    dialog = ReferenceDialog(
        parent, face=face, title='Mark as reference')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return ReferencePlacement(face=face)
