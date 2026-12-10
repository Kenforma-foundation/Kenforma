"""
kenforma.ui.sf_dialog
=====================
The small Mark-as-spotface form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.sf_place.SpotfacePlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_sf_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.sf_place import SpotfacePlacement


class SpotfaceDialog(QDialog):
    """Face plus the Y14.5 hole-callout spotface note."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as spotface'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('sfFaceNote')

        self._note = QLabel(
            'Adds spotface=True to the last dimension on '
            'this face. The 3D overlay paints SF '
            '(Y14.5 hole-callout). A linear, radial, angular, '
            'ordinate, baseline, chain, origin, or hole '
            'dimension is refused — those are not a '
            'spotface. A spherical size, a square size, '
            'a depth, a controlled radius, a counterbore '
            'and a countersink are refused too: S⌀ / SR, □, '
            '↧, CR, ⌴ and ⌵ are different letters from SF.')
        self._note.setWordWrap(True)
        self._note.setObjectName('sfNote')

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

    def placement(self) -> Optional[SpotfacePlacement]:
        try:
            return SpotfacePlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as spotface needs a named face.')
            return
        super().accept()


def ask_sf_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-spotface form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.sf_place.SpotfacePlacement`.
    """
    dialog = SpotfaceDialog(parent, face=face, title='Mark as spotface')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return SpotfacePlacement(face=face)
