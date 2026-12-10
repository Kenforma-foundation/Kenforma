"""
kenforma.ui.slo_dialog
======================
The small Mark-as-slope form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.slo_place.SlopePlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_slo_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.slo_place import SlopePlacement


class SlopeDialog(QDialog):
    """Face plus the Y14.5 §2.14 slope note."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as slope'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('sloFaceNote')

        self._note = QLabel(
            'Adds slope=True to the last dimension on '
            'this face. The 3D overlay paints ⌓ '
            '(Y14.5 §2.14). A diametral, diameter, radial, '
            'angular, ordinate, baseline, chain, origin, or hole '
            'dimension is refused — those are not a '
            'slope. A spherical size, a square size, '
            'a depth, a controlled radius, a counterbore, '
            'a countersink, a spotface and a taper are refused too: '
            'S⌀ / SR, □, ↧, CR, ⌴, ⌵, SF and ⌲ are '
            'different letters from ⌓.')
        self._note.setWordWrap(True)
        self._note.setObjectName('sloNote')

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

    def placement(self) -> Optional[SlopePlacement]:
        try:
            return SlopePlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as slope needs a named face.')
            return
        super().accept()


def ask_slo_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-slope form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.slo_place.SlopePlacement`.
    """
    dialog = SlopeDialog(parent, face=face, title='Mark as slope')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return SlopePlacement(face=face)
