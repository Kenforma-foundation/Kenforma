"""
kenforma.ui.odn_dialog
======================
The small Mark-as-ordinate-form form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.odn_place.OrdinateFormPlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_odn_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.odn_place import OrdinateFormPlacement


class OrdinateFormDialog(QDialog):
    """Face plus the Y14.5 §1.8.16 ordinate form."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as ordinate form'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('odnFaceNote')

        self._note = QLabel(
            'Rewrites the last LINEAR DeclaredDimension '
            'on this face to DimensionKind.ORDINATE so the '
            '3D overlay paints the Y14.5 §1.8.16 ordinate '
            'form (feature leader, no arrow, no dimension '
            'line, absolute printed value; same two-face '
            'location as LINEAR). The kind is still '
            'ORDINATE — #821 added no new author switch. '
            'A to= other face is required. A size, an '
            'angle, a location stack, or a hole callout '
            'is refused. Other furniture stays put: the '
            'ordinate form replaces the offset span. '
            'Declare dimension already offers ORDINATE as a '
            'new dimension; this row authors the '
            'ordinate stack on an existing LINEAR. '
            'Not a redo of #1300 baseline form, #1295 '
            'chain form, #1289 origin circle, or #821 '
            'ordinate overlay.')
        self._note.setWordWrap(True)
        self._note.setObjectName('odnNote')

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

    def placement(self) -> Optional[OrdinateFormPlacement]:
        try:
            return OrdinateFormPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as ordinate form needs a named face.')
            return
        super().accept()


def ask_odn_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-ordinate-form form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.odn_place.OrdinateFormPlacement`.
    """
    dialog = OrdinateFormDialog(
        parent, face=face, title='Mark as ordinate form')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return OrdinateFormPlacement(face=face)
