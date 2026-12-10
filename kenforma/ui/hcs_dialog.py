"""
kenforma.ui.hcs_dialog
======================
The small Mark-as-hole-callout form — the face the
menu just picked (chrome; it stays put). Not a SolidWorks
annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.hcs_place.HoleCalloutPlacement`;
this widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_hcs_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.hcs_place import HoleCalloutPlacement


class HoleCalloutDialog(QDialog):
    """Face plus the Y14.5 hole-callout stack."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as hole callout'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('hcsFaceNote')

        self._note = QLabel(
            'Rewrites the last DIAMETRAL DeclaredDimension '
            'on this face to DimensionKind.HOLE so the '
            '3D overlay paints the Y14.5 hole-callout '
            'stack (rim arrow + format_hole_callout on '
            'Part.hole walls; same single-face circular '
            'size as DIAMETRAL). The kind is still '
            'HOLE — #808 added no new author switch. '
            'A to= other face is refused. A linear location, '
            'an angle, a location stack, a radial size, or a '
            'through-line diameter is refused. Other furniture stays '
            'put: the stack replaces the rim leader. '
            'A bare cylinder without Part.hole wizard '
            'metadata stays the axis leader — the overlay '
            'does not invent a stack. '
            'Declare dimension already offers HOLE as a '
            'new dimension; this row authors the '
            'stack on an existing DIAMETRAL. '
            'Not a redo of #1319 through-line diameter, #1309 '
            'ordinate form, #1300 baseline form, #1295 chain '
            'form, #1289 origin circle, #1252 diametral size, '
            '#1128 FCF diametral, Place hole, Mark as thru / '
            'counterbore / countersink / spotface, or #808 '
            'hole-callout overlay.')
        self._note.setWordWrap(True)
        self._note.setObjectName('hcsNote')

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

    def placement(self) -> Optional[HoleCalloutPlacement]:
        try:
            return HoleCalloutPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as hole callout needs a named face.')
            return
        super().accept()


def ask_hcs_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-hole-callout form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.hcs_place.HoleCalloutPlacement`.
    """
    dialog = HoleCalloutDialog(
        parent, face=face, title='Mark as hole callout')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return HoleCalloutPlacement(face=face)
