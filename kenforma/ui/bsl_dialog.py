"""
kenforma.ui.bsl_dialog
======================
The small Mark-as-baseline-form form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.bsl_place.BaselineFormPlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_bsl_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.bsl_place import BaselineFormPlacement


class BaselineFormDialog(QDialog):
    """Face plus the Y14.5 §1.8.15 baseline form."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as baseline form'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('bslFaceNote')

        self._note = QLabel(
            'Rewrites the last LINEAR DeclaredDimension '
            'on this face to DimensionKind.BASELINE so the '
            '3D overlay paints the Y14.5 §1.8.15 baseline '
            'form (shared-origin stack, inward arrows, '
            'absolute printed value; same two-face location '
            'as LINEAR). The kind is still '
            'BASELINE — #830 added no new author switch. '
            'A to= other face is required. A size, an '
            'angle, a location stack, or a hole callout '
            'is refused. Other furniture stays put: the '
            'baseline form replaces the offset span. '
            'Declare dimension already offers BASELINE as a '
            'new dimension; this row authors the '
            'shared-origin stack on an existing LINEAR. '
            'Not a redo of #1295 chain form, #1289 origin '
            'circle, #834 chain overlay, or #830 baseline '
            'overlay.')
        self._note.setWordWrap(True)
        self._note.setObjectName('bslNote')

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

    def placement(self) -> Optional[BaselineFormPlacement]:
        try:
            return BaselineFormPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as baseline form needs a named face.')
            return
        super().accept()


def ask_bsl_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-baseline-form form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.bsl_place.BaselineFormPlacement`.
    """
    dialog = BaselineFormDialog(
        parent, face=face, title='Mark as baseline form')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return BaselineFormPlacement(face=face)
