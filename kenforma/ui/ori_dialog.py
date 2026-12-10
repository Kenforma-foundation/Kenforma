"""
kenforma.ui.ori_dialog
======================
The small Mark-as-origin-circle form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.ori_place.OriginCirclePlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_ori_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.ori_place import OriginCirclePlacement


class OriginCircleDialog(QDialog):
    """Face plus the Y14.5 §1.8.12 dimension-origin circle."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as origin circle'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('oriFaceNote')

        self._note = QLabel(
            'Rewrites the last LINEAR DeclaredDimension '
            'on this face to DimensionKind.ORIGIN so the '
            '3D overlay paints the Y14.5 §1.8.12 origin '
            'circle (open circle in place of the '
            'origin-end arrowhead; same offset-span '
            'furniture as LINEAR). The kind is still '
            'ORIGIN — #846 added no new author switch. '
            'A to= other face is required. A size, an '
            'angle, a location stack, or a hole callout '
            'is refused. Other furniture stays put: the '
            'circle replaces the origin-end arrowhead. '
            'Declare dimension still omits ORIGIN. Not a '
            'redo of #1285 ST hexagon, #1274 MMC / LMC '
            'size, #887 Mark as ST, or #1013 CF hexagon.')
        self._note.setWordWrap(True)
        self._note.setObjectName('oriNote')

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

    def placement(self) -> Optional[OriginCirclePlacement]:
        try:
            return OriginCirclePlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as origin circle needs a named face.')
            return
        super().accept()


def ask_ori_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-origin-circle form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.ori_place.OriginCirclePlacement`.
    """
    dialog = OriginCircleDialog(
        parent, face=face, title='Mark as origin circle')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return OriginCirclePlacement(face=face)
