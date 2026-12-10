"""
kenforma.ui.chn_dialog
======================
The small Mark-as-chain-form form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.chn_place.ChainFormPlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_chn_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.chn_place import ChainFormPlacement


class ChainFormDialog(QDialog):
    """Face plus the Y14.5 §1.8.14 chain form."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as chain form'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('chnFaceNote')

        self._note = QLabel(
            'Rewrites the last LINEAR DeclaredDimension '
            'on this face to DimensionKind.CHAIN so the '
            '3D overlay paints the Y14.5 §1.8.14 chain '
            'form (end-to-end siblings at one offset, '
            'incremental value; same two-face location '
            'as LINEAR). The kind is still '
            'CHAIN — #834 added no new author switch. '
            'A to= other face is required. A size, an '
            'angle, a location stack, or a hole callout '
            'is refused. Other furniture stays put: the '
            'chain form replaces the offset span. '
            'Declare dimension already offers CHAIN as a '
            'new dimension; this row authors the '
            'adjacent-feature line on an existing LINEAR. '
            'Not a redo of #1289 origin circle, #1285 ST '
            'hexagon, #846 origin overlay, or #834 chain '
            'overlay.')
        self._note.setWordWrap(True)
        self._note.setObjectName('chnNote')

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

    def placement(self) -> Optional[ChainFormPlacement]:
        try:
            return ChainFormPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as chain form needs a named face.')
            return
        super().accept()


def ask_chn_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-chain-form form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.chn_place.ChainFormPlacement`.
    """
    dialog = ChainFormDialog(
        parent, face=face, title='Mark as chain form')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return ChainFormPlacement(face=face)
