"""
kenforma.ui.tld_dialog
======================
The small Mark-as-through-line-diameter form — the face the
menu just picked (chrome; it stays put). Not a SolidWorks
annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.tld_place.ThroughLineDiameterPlacement`;
this widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_tld_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.tld_place import ThroughLineDiameterPlacement


class ThroughLineDiameterDialog(QDialog):
    """Face plus the Y14.5 §1.8.2 through-line diameter."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as through-line diameter'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('tldFaceNote')

        self._note = QLabel(
            'Rewrites the last DIAMETRAL DeclaredDimension '
            'on this face to DimensionKind.DIAMETER so the '
            '3D overlay paints the Y14.5 §1.8.2 through-line '
            'diameter (opposite-rim arrows, dimension line '
            'through the axis; same single-face circular '
            'size as DIAMETRAL). The kind is still '
            'DIAMETER — #815 added no new author switch. '
            'A to= other face is refused. A linear location, '
            'an angle, a location stack, a radial size, or a '
            'hole callout is refused. Other furniture stays '
            'put: the through-line replaces the rim leader. '
            'Declare dimension already offers DIAMETER as a '
            'new dimension; this row authors the '
            'through-line on an existing DIAMETRAL. '
            'Not a redo of #1309 ordinate form, #1300 '
            'baseline form, #1295 chain form, #1289 origin '
            'circle, #1252 diametral size, #1128 FCF '
            'diametral, or #815 through-line overlay.')
        self._note.setWordWrap(True)
        self._note.setObjectName('tldNote')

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

    def placement(self) -> Optional[ThroughLineDiameterPlacement]:
        try:
            return ThroughLineDiameterPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as through-line diameter needs a named face.')
            return
        super().accept()


def ask_tld_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-through-line-diameter form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.tld_place.ThroughLineDiameterPlacement`.
    """
    dialog = ThroughLineDiameterDialog(
        parent, face=face, title='Mark as through-line diameter')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return ThroughLineDiameterPlacement(face=face)
