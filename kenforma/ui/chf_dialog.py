"""
kenforma.ui.chf_dialog
======================
The small Mark-as-chamfer form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.chf_place.ChamferPlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_chf_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.chf_place import ChamferPlacement


class ChamferNoteDialog(QDialog):
    """Face plus the Y14.5 §4.5.16.1 45° chamfer note."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as chamfer'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('chfFaceNote')

        self._note = QLabel(
            'Adds chamfer=True to the last dimension on '
            'this face. The 3D overlay paints × 45° '
            '(Y14.5 §4.5.16.1). A diametral, diameter, radial, '
            'angular, ordinate, baseline, chain, origin, or hole '
            'dimension is refused — those are not a '
            '45° chamfer note. A spherical size, a square size, '
            'a depth, a controlled radius, a counterbore, '
            'a countersink, a spotface, a taper and a slope '
            'are refused too: '
            'S⌀ / SR, □, ↧, CR, ⌴, ⌵, SF, ⌲ and ⌓ are '
            'different letters from × 45°.')
        self._note.setWordWrap(True)
        self._note.setObjectName('chfNote')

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

    def placement(self) -> Optional[ChamferPlacement]:
        try:
            return ChamferPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as chamfer needs a named face.')
            return
        super().accept()


def ask_chf_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-chamfer form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.chf_place.ChamferPlacement`.
    """
    dialog = ChamferNoteDialog(parent, face=face, title='Mark as chamfer')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return ChamferPlacement(face=face)
